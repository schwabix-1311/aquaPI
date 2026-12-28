#!/usr/bin/env python3
""" Tests for DriverText (aquaPi/driver/DriverText.py): the sending host
    is folded into the 1st line only - the email *subject*, and the
    Telegram message's leading line - never as an extra line, and the
    email *body* stays untouched.
"""

import socket
import time

import pytest

import aquaPi.driver.DriverText as dt_mod
from aquaPi.driver.DriverText import DriverEmail, DriverTelegram
from aquaPi.driver.base import PortFunc


@pytest.fixture(autouse=True)
def fake_host(monkeypatch):
    # FQDN in -> short label out
    monkeypatch.setattr(dt_mod, 'gethostname', lambda: 'testhost.fritz.box')


# --- Email -------------------------------------------------------------


class _FakeSMTP:
    """ context-manager stand-in for smtplib.SMTP; records sent messages """
    sent = []

    def __init__(self, server, timeout=None):
        pass

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def starttls(self):
        pass

    def login(self, user, pwd):
        pass

    def send_message(self, msg):
        _FakeSMTP.sent.append(msg)


@pytest.fixture
def email_driver(monkeypatch):
    monkeypatch.setattr(dt_mod.smtplib, 'SMTP', _FakeSMTP)
    _FakeSMTP.sent = []
    cfg = {'server': 's', 'login': 'l', 'pwd': 'p',
           'from': 'a@x', 'to': 'b@x'}
    return DriverEmail(cfg, PortFunc.Tout)


def test_email_subject_gets_host_tag_body_unchanged(email_driver):
    email_driver.write('Warnung: AlertAbove(>=7)\nMesswert zu HOCH: 7.30')

    msg = _FakeSMTP.sent[-1]
    assert msg['Subject'] == '[testhost] Warnung: AlertAbove(>=7)'
    body = msg.get_content()
    assert body.strip() == 'Messwert zu HOCH: 7.30'
    assert 'testhost' not in body


def test_email_single_line_tags_subject_only(email_driver):
    email_driver.write('kurze Meldung')

    msg = _FakeSMTP.sent[-1]
    assert msg['Subject'] == '[testhost] kurze Meldung'
    assert msg.get_content().strip() == 'kurze Meldung'


# --- Telegram --------------------------------------------------------------


class _FakeResp:
    def json(self):
        return {'ok': True, 'result': 'sent'}


@pytest.fixture
def telegram_driver(monkeypatch):
    calls = []

    def fake_post(url, json=None, timeout=None):
        calls.append({'url': url, 'json': json})
        return _FakeResp()

    monkeypatch.setattr(dt_mod.requests, 'post', fake_post)
    cfg = {'url': 'https://api.telegram.org/botTOKEN/',
           'chat_name': 'aquaBroadcast', 'chat_id': -1}
    drv = DriverTelegram(cfg, PortFunc.Tout)
    drv._sent = calls
    return drv


def test_telegram_message_gets_host_prefix_no_extra_line(telegram_driver):
    telegram_driver.write('Warnung: AlertAbove(>=7)\nMesswert zu HOCH: 7.30')

    payload = telegram_driver._sent[-1]['json']
    assert payload['chat_id'] == -1
    assert payload['text'] == (
        '[testhost] Warnung: AlertAbove(>=7)\nMesswert zu HOCH: 7.30')
    # tag is folded into the existing 1st line, not prepended as its own
    assert payload['text'].count('\n') == 1


# --- Telegram chat detection ---------------------------------------------------

def _updates(monkeypatch, updates):
    class _Resp:
        def json(self):
            return {'ok': True, 'result': updates}
    monkeypatch.setattr(dt_mod.requests, 'post', lambda url, json=None, timeout=None: _Resp())


def test_find_telegram_chat_takes_the_latest_aquapi_message(monkeypatch):
    _updates(monkeypatch, [
        {'message': {'text': 'aquaPi', 'chat': {'id': 1, 'title': 'Old group'}}},
        {'message': {'text': 'hello', 'chat': {'id': 2, 'title': 'Other'}}},
        {'message': {'text': '/aquapi@aqua_bot', 'chat': {'id': 3, 'title': 'Aquarium'}}},
        {'my_chat_member': {'chat': {'id': 4}}},
    ])
    assert dt_mod.find_telegram_chat('t') == {'chat_id': 3, 'chat_name': 'Aquarium'}


def test_find_telegram_chat_direct_chat_and_channel(monkeypatch):
    # a direct chat has no title; a channel post comes as 'channel_post'
    _updates(monkeypatch, [{'message': {'text': 'AQUAPI', 'chat': {
        'id': 5, 'type': 'private', 'first_name': 'Markus'}}}])
    assert dt_mod.find_telegram_chat('t') == {'chat_id': 5, 'chat_name': 'Markus'}
    _updates(monkeypatch, [{'channel_post': {'text': 'aquaPi', 'chat': {
        'id': -7, 'type': 'channel', 'title': 'Tank news'}}}])
    assert dt_mod.find_telegram_chat('t') == {'chat_id': -7, 'chat_name': 'Tank news'}


def test_find_telegram_chat_nothing_found(monkeypatch):
    _updates(monkeypatch, [{'message': {'chat': {'id': 1}}}])    # e.g. a photo, no text
    assert dt_mod.find_telegram_chat('t') is None


# --- no connection ----------------------------------------------------------

TOKEN = '123:SECRET'


@pytest.fixture
def box(monkeypatch):
    box = dt_mod.Outbox()
    monkeypatch.setattr(box, 'FIRST_DELAY', .1)
    monkeypatch.setattr(dt_mod, 'outbox', box)
    return box


def _wait_for(cond):
    end = time.monotonic() + 3
    while not cond() and time.monotonic() < end:
        time.sleep(.02)
    assert cond()


def _offline(*args, **kwargs):
    raise socket.gaierror('no internet')


def test_unsent_email_is_retried(email_driver, box, monkeypatch):
    monkeypatch.setattr(dt_mod.smtplib, 'SMTP', _offline)
    email_driver.urgent = True
    email_driver.write('eins')
    email_driver.urgent = False
    email_driver.write('zwei')
    time.sleep(.25)
    assert len(box._queue) == 2

    monkeypatch.setattr(dt_mod.smtplib, 'SMTP', _FakeSMTP)
    _wait_for(lambda: not box._queue and not box._thread)
    assert [m['Subject'] for m in _FakeSMTP.sent] == ['[testhost] eins', '[testhost] zwei']
    assert [m['Importance'] for m in _FakeSMTP.sent] == ['high', None]
    assert 'verspätet' in _FakeSMTP.sent[0].get_content()

    monkeypatch.setattr(dt_mod.smtplib, 'SMTP', _offline)     # works more than once
    email_driver.write('drei')
    monkeypatch.setattr(dt_mod.smtplib, 'SMTP', _FakeSMTP)
    _wait_for(lambda: len(_FakeSMTP.sent) == 3)


def test_old_messages_are_dropped(email_driver, box, monkeypatch):
    monkeypatch.setattr(dt_mod.smtplib, 'SMTP', _offline)
    monkeypatch.setattr(box, 'MAX_AGE', 0)
    email_driver.write('alt')
    _wait_for(lambda: not box._queue)


def test_a_wrong_password_is_not_retried(email_driver, box, monkeypatch):
    def refuse(self, user, pwd):
        raise dt_mod.smtplib.SMTPAuthenticationError(535, b'no')
    monkeypatch.setattr(_FakeSMTP, 'login', refuse)
    email_driver.write('eins')
    assert not box._queue


def test_unsent_telegram_is_queued_without_leaking_the_token(box, monkeypatch, caplog):
    def post(url, json=None, timeout=None):
        raise dt_mod.requests.exceptions.ConnectionError(f'no route to {url}')
    monkeypatch.setattr(dt_mod.requests, 'post', post)
    monkeypatch.setattr(box, 'FIRST_DELAY', 60)
    drv = DriverTelegram({'url': dt_mod.telegram_url(TOKEN), 'chat_name': 'c',
                          'chat_id': 1}, PortFunc.Tout)
    drv.write('eins')
    assert len(box._queue) == 1
    assert 'will retry' in caplog.text and TOKEN not in caplog.text


@pytest.mark.parametrize('code,retry', [(429, True), (502, True), (403, False)])
def test_telegram_errors(box, monkeypatch, caplog, code, retry):
    class _Resp:
        def json(self):
            return {'ok': False, 'error_code': code, 'description': 'the reason'}
    monkeypatch.setattr(dt_mod.requests, 'post', lambda *args, **kwargs: _Resp())
    monkeypatch.setattr(box, 'FIRST_DELAY', 60)
    DriverTelegram({'url': 'u', 'chat_name': 'c', 'chat_id': 1}, PortFunc.Tout).write('x')
    assert bool(box._queue) == retry
    assert retry or 'the reason' in caplog.text


def test_ports_exist_without_connection(monkeypatch, caplog):
    def post(url, json=None, timeout=None):
        raise dt_mod.requests.exceptions.ConnectTimeout(url)
    monkeypatch.setattr(dt_mod.requests, 'post', post)
    monkeypatch.setattr(dt_mod.smtplib, 'SMTP', _offline)
    monkeypatch.setitem(dt_mod.driver_config, 'Email', [
        {'server': 's', 'login': 'l', 'pwd': 'p', 'from': 'a@x', 'to': 'b@x'}])
    monkeypatch.setitem(dt_mod.driver_config, 'Telegram', [
        {'bot_token': TOKEN, 'chat_name': 'c', 'chat_id': 1}])
    assert list(DriverEmail.find_ports()) == ['Email #1']
    assert list(DriverTelegram.find_ports()) == ['Telegram #1']
    assert TOKEN not in caplog.text


def test_no_email_port_with_a_wrong_password(monkeypatch):
    def refuse(*args, **kwargs):
        raise dt_mod.smtplib.SMTPAuthenticationError(535, b'no')
    monkeypatch.setattr(dt_mod.smtplib, 'SMTP', refuse)
    monkeypatch.setitem(dt_mod.driver_config, 'Email', [
        {'server': 's', 'login': 'l', 'pwd': 'p', 'from': 'a@x', 'to': 'b@x'}])
    with pytest.raises(dt_mod.DriverConfigError):
        DriverEmail.find_ports()
