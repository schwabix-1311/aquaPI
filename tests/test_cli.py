#!/usr/bin/env python3
""" Tests for aquaPi/cli.py (the './manage' CLI): backup / list-backups /
    restore / reconfig / service-unit, via click.testing.CliRunner.
"""

import getpass
import os
import subprocess
import sqlite3

import pytest
import requests
from click.testing import CliRunner
from werkzeug.security import check_password_hash

import aquaPi.cli as cli_module
import aquaPi.driver.DriverText as dt_mod
from aquaPi import db
from aquaPi.cli import cli
from aquaPi.driver import create_io_registry
from aquaPi.machineroom.msg_bus import MsgBus
from aquaPi.machineroom.in_nodes import AnalogInput


@pytest.fixture(autouse=True, scope='session')
def _io_registry():
    create_io_registry()


@pytest.fixture
def runner():
    return CliRunner()


@pytest.fixture(autouse=True)
def _german(monkeypatch):
    """ init-admin/reconfig talk the user's language: the tests below
        check the German texts, independent of this machine's locale
    """
    monkeypatch.setenv('AQUAPI_LANG', 'de')


@pytest.fixture
def instance_dir(tmp_path):
    """ a minimal, realistic instance/ dir: a wiring.sqlite with one real
        node, a bare users.sqlite - enough for backup/restore to exercise
        real content, without booting a whole MachineRoom/Flask app.
    """
    bus = MsgBus(threaded=False)
    sensor = AnalogInput('Wasser', '', 25.0, '°C')
    sensor.plugin(bus)
    db.save_wiring(bus, str(tmp_path / 'wiring.sqlite'))
    bus.teardown()

    db.get_users_connection(str(tmp_path / 'users.sqlite')).close()
    return tmp_path


def _invoke(runner, instance_dir, args, **kwargs):
    return runner.invoke(cli, ['--instance-path', str(instance_dir)] + args, **kwargs)


def _write_marker_sqlite(path_, marker):
    """ overwrite path_ with a valid (but distinguishable) SQLite file -
        restore's automatic pre-restore safety backup legitimately backs
        up whatever's currently there via sqlite3's own online backup
        API, which requires a real database, not arbitrary bytes.
    """
    conn = sqlite3.connect(str(path_))
    try:
        conn.execute('CREATE TABLE marker (value TEXT)')
        conn.execute('INSERT INTO marker VALUES (?)', (marker,))
        conn.commit()
    finally:
        conn.close()


def _read_marker_sqlite(path_):
    conn = sqlite3.connect(str(path_))
    try:
        return conn.execute('SELECT value FROM marker').fetchone()[0]
    finally:
        conn.close()


# --- backup / list-backups --------------------------------------------------

def test_list_backups_empty_is_friendly_not_an_error(runner, instance_dir):
    result = _invoke(runner, instance_dir, ['list-backups'])
    assert result.exit_code == 0
    assert 'No backups found' in result.output
    assert './manage backup' in result.output


def test_backup_then_list_backups_shows_it(runner, instance_dir):
    result = _invoke(runner, instance_dir, ['backup'])
    assert result.exit_code == 0
    assert 'Backup created:' in result.output

    result = _invoke(runner, instance_dir, ['list-backups'])
    assert result.exit_code == 0
    backups = db.list_backups(str(instance_dir / 'backups'))
    assert len(backups) == 1
    assert backups[0]['filename'] in result.output


def test_backup_respects_aquapi_backup_dir_env_override(runner, instance_dir, monkeypatch, tmp_path):
    custom_dir = tmp_path / 'elsewhere'
    monkeypatch.setenv('AQUAPI_BACKUP_DIR', str(custom_dir))
    result = _invoke(runner, instance_dir, ['backup'])
    assert result.exit_code == 0
    assert db.list_backups(str(custom_dir)) != []
    assert db.list_backups(str(instance_dir / 'backups')) == []


def test_backup_respects_aquapi_backup_keep_env_override(runner, instance_dir, monkeypatch):
    monkeypatch.setenv('AQUAPI_BACKUP_KEEP', '1')
    _invoke(runner, instance_dir, ['backup'])
    _invoke(runner, instance_dir, ['backup'])
    assert len(db.list_backups(str(instance_dir / 'backups'))) == 1


# --- restore -----------------------------------------------------------------

def test_restore_missing_archive_errors_cleanly(runner, instance_dir):
    result = _invoke(runner, instance_dir, ['restore', 'no-such-backup.zip'])
    assert result.exit_code != 0
    assert 'not found' in result.output


def test_restore_full_with_bare_filename_resolves_against_backup_dir(runner, instance_dir):
    _invoke(runner, instance_dir, ['backup'])
    archive_name = db.list_backups(str(instance_dir / 'backups'))[0]['filename']

    os.remove(instance_dir / 'wiring.sqlite')
    result = _invoke(runner, instance_dir, ['restore', archive_name, '--yes'])
    assert result.exit_code == 0
    assert (instance_dir / 'wiring.sqlite').exists()
    assert 'Restart aquaPi' in result.output


def test_restore_takes_an_automatic_safety_backup_first(runner, instance_dir):
    _invoke(runner, instance_dir, ['backup'])
    archive_name = db.list_backups(str(instance_dir / 'backups'))[0]['filename']

    _invoke(runner, instance_dir, ['restore', archive_name, '--yes'])
    backups = db.list_backups(str(instance_dir / 'backups'))
    assert any('pre-restore' in b['filename'] for b in backups)


def test_restore_only_wiring_leaves_users_untouched(runner, instance_dir):
    _invoke(runner, instance_dir, ['backup'])
    archive_name = db.list_backups(str(instance_dir / 'backups'))[0]['filename']

    _write_marker_sqlite(instance_dir / 'users.sqlite', 'sentinel-untouched')
    result = _invoke(runner, instance_dir, ['restore', archive_name, '--only', 'wiring', '--yes'])
    assert result.exit_code == 0
    assert _read_marker_sqlite(instance_dir / 'users.sqlite') == 'sentinel-untouched'


def test_restore_only_kind_absent_from_archive_errors(runner, instance_dir, tmp_path):
    # an archive with only a wiring db present
    archive = db.create_backup_archive(
        str(instance_dir / 'wiring.sqlite'), str(tmp_path / 'no-users-here.sqlite'),
        str(instance_dir / 'backups'))
    result = _invoke(runner, instance_dir, ['restore', os.path.basename(archive), '--only', 'users', '--yes'])
    assert result.exit_code != 0
    assert 'no' in result.output.lower()


def test_restore_declining_confirmation_aborts_without_restoring(runner, instance_dir):
    _invoke(runner, instance_dir, ['backup'])
    archive_name = db.list_backups(str(instance_dir / 'backups'))[0]['filename']

    _write_marker_sqlite(instance_dir / 'wiring.sqlite', 'not-yet-overwritten')
    result = _invoke(runner, instance_dir, ['restore', archive_name], input='n\n')
    assert result.exit_code == 0
    assert 'Aborted' in result.output
    assert _read_marker_sqlite(instance_dir / 'wiring.sqlite') == 'not-yet-overwritten'


def _fake_run_recorder(calls, fail_on=None):
    """ a stand-in for subprocess.run() that records every command it was
        called with instead of executing it, optionally raising
        CalledProcessError for a command matching 'fail_on' (a substring
        of the joined argv) - lets tests exercise the stop/restart flow
        without a real systemd/sudo.
    """
    def _run(cmd, *args, **kwargs):
        calls.append(cmd)
        if fail_on and fail_on in ' '.join(cmd):
            raise subprocess.CalledProcessError(1, cmd)
        return subprocess.CompletedProcess(cmd, 0)
    return _run


def test_restore_stops_and_restarts_an_active_systemd_service(runner, instance_dir, monkeypatch):
    _invoke(runner, instance_dir, ['backup'])
    archive_name = db.list_backups(str(instance_dir / 'backups'))[0]['filename']

    monkeypatch.setattr(cli_module, '_systemd_service_active', lambda: True)
    calls = []
    monkeypatch.setattr(cli_module.subprocess, 'run', _fake_run_recorder(calls))

    result = _invoke(runner, instance_dir, ['restore', archive_name, '--yes'])
    assert result.exit_code == 0
    assert 'will be stopped before restoring and started again' in result.output
    assert f'{cli_module._SERVICE_NAME}.service restarted with the restored data' in result.output

    joined = [' '.join(c) for c in calls]
    assert any(f'systemctl stop {cli_module._SERVICE_NAME}' in c for c in joined)
    assert any(f'systemctl start {cli_module._SERVICE_NAME}' in c for c in joined)
    stop_idx = next(i for i, c in enumerate(joined) if 'stop' in c)
    start_idx = next(i for i, c in enumerate(joined) if 'start' in c)
    assert stop_idx < start_idx


def test_restore_restarts_service_even_if_the_restore_itself_fails(runner, instance_dir, monkeypatch):
    _invoke(runner, instance_dir, ['backup'])
    archive_name = db.list_backups(str(instance_dir / 'backups'))[0]['filename']

    monkeypatch.setattr(cli_module, '_systemd_service_active', lambda: True)
    calls = []
    monkeypatch.setattr(cli_module.subprocess, 'run', _fake_run_recorder(calls))
    monkeypatch.setattr(cli_module.db, 'restore_backup_archive',
                        lambda *a, **kw: (_ for _ in ()).throw(RuntimeError('boom')))

    result = _invoke(runner, instance_dir, ['restore', archive_name, '--yes'])
    assert result.exit_code != 0  # the underlying failure still surfaces
    joined = [' '.join(c) for c in calls]
    assert any(f'systemctl stop {cli_module._SERVICE_NAME}' in c for c in joined)
    assert any(f'systemctl start {cli_module._SERVICE_NAME}' in c for c in joined)


def test_restore_aborts_without_touching_databases_if_stopping_the_service_fails(
        runner, instance_dir, monkeypatch):
    _invoke(runner, instance_dir, ['backup'])
    archive_name = db.list_backups(str(instance_dir / 'backups'))[0]['filename']

    monkeypatch.setattr(cli_module, '_systemd_service_active', lambda: True)
    calls = []
    monkeypatch.setattr(cli_module.subprocess, 'run', _fake_run_recorder(calls, fail_on='stop'))
    restore_called = []
    monkeypatch.setattr(cli_module.db, 'restore_backup_archive',
                        lambda *a, **kw: restore_called.append(1))

    result = _invoke(runner, instance_dir, ['restore', archive_name, '--yes'])
    assert result.exit_code != 0
    assert not restore_called  # never got anywhere near touching a database


def test_restore_no_automatic_stop_message_when_service_inactive(runner, instance_dir, monkeypatch):
    _invoke(runner, instance_dir, ['backup'])
    archive_name = db.list_backups(str(instance_dir / 'backups'))[0]['filename']
    monkeypatch.setattr(cli_module, '_systemd_service_active', lambda: False)

    result = _invoke(runner, instance_dir, ['restore', archive_name, '--yes'])
    assert result.exit_code == 0
    assert 'stop it yourself first' in result.output
    assert 'Restart aquaPi for the restored data' in result.output


# --- reconfig -----------------------------------------------------------------

def test_reconfig_configures_email_and_skips_telegram(runner, instance_dir):
    stdin = 'y\nsmtp.example.com\nme@example.com\nsecret\nme@example.com\nyou@example.com\nn\n'
    result = _invoke(runner, instance_dir, ['reconfig'], input=stdin)
    assert result.exit_code == 0

    users_db = str(instance_dir / 'users.sqlite')
    email_cfg = db.get_notification_config(users_db, 'Email')
    assert email_cfg == [{
        'server': 'smtp.example.com', 'login': 'me@example.com', 'pwd': 'secret',
        'from': 'me@example.com', 'to': 'you@example.com',
    }]
    assert db.get_notification_config(users_db, 'Telegram') is None


_EMAIL_INPUT = 'y\nsmtp.example.com\nme@example.com\nsecret\nme@example.com\n{to}\n'


@pytest.mark.parametrize('to, answer, old, expected', [
    ('you@example.com', '\n', None, 'you@example.com'),                 # Enter = yes
    ('you@example.com', 'n\n', None, None),
    ('you@example.com', '', 'old@example.com', 'old@example.com'),      # not asked
    ('a@example.com, b@example.com', '', None, None),                   # not asked
])
def test_reconfig_offers_the_email_address_for_the_admin(runner, instance_dir, to, answer, old, expected):
    users_db = str(instance_dir / 'users.sqlite')
    db.ensure_default_admin(users_db)
    if old:
        db.set_user_email(users_db, db.get_user_by_username(users_db, 'admin')['id'], old)
    result = _invoke(runner, instance_dir, ['reconfig'],
                     input=_EMAIL_INPUT.format(to=to) + answer + 'n\n')
    assert result.exit_code == 0
    assert ('"admin"' in result.output) == bool(answer)
    assert db.get_user_by_username(users_db, 'admin')['email'] == expected


class _FakeTelegram:
    """ stands in for requests.post to api.telegram.org: a known token,
        the bot's pending updates, or no connection at all
    """
    def __init__(self, updates=(), offline=False):
        self.updates = list(updates)
        self.offline = offline

    def __call__(self, url, json=None, timeout=None):
        if self.offline:
            raise requests.exceptions.ConnectionError('offline')
        ok = '/bot12345:token/' in url
        result = {'username': 'aqua_bot'} if url.endswith('getMe') else self.updates
        return _FakeResponse({'ok': ok, 'result': result if ok else None})


class _FakeResponse:
    def __init__(self, data):
        self._data = data

    def json(self):
        return self._data


def _group_update(text, chat_id=-1001, title='Aquarium'):
    return {'update_id': 1, 'message': {'text': text,
            'chat': {'id': chat_id, 'title': title, 'type': 'supergroup'}}}


@pytest.fixture
def telegram(monkeypatch):
    fake = _FakeTelegram()
    monkeypatch.setattr(dt_mod.requests, 'post', fake)
    return fake


def test_reconfig_telegram_finds_and_saves_the_chat(runner, instance_dir, telegram):
    telegram.updates = [_group_update('/aquapi@aqua_bot')]
    # token, Enter after sending, accept the found chat
    result = _invoke(runner, instance_dir, ['reconfig'], input='n\ny\n12345:token\n\n\n')
    assert result.exit_code == 0
    assert '/aquapi@aqua_bot' in result.output
    telegram_cfg = db.get_notification_config(str(instance_dir / 'users.sqlite'), 'Telegram')
    assert telegram_cfg == [{'bot_token': '12345:token', 'chat_id': -1001,
                             'chat_name': 'Aquarium'}]


def test_reconfig_telegram_asks_again_for_an_invalid_token(runner, instance_dir, telegram):
    telegram.updates = [_group_update('aquaPi')]
    result = _invoke(runner, instance_dir, ['reconfig'],
                     input='n\ny\nwrong\n12345:token\n\n\n')
    assert result.exit_code == 0
    assert 'kennt diesen Bot-Token nicht' in result.output
    telegram_cfg = db.get_notification_config(str(instance_dir / 'users.sqlite'), 'Telegram')
    assert telegram_cfg[0]['bot_token'] == '12345:token'
    assert telegram_cfg[0]['chat_id'] == -1001


def test_reconfig_telegram_no_message_found_falls_back_to_manual(runner, instance_dir, telegram):
    # token, Enter, nothing found -> no retry, then chat name and a chat id
    stdin = 'n\ny\n12345:token\n\nn\nMy Chat\n-42\n'
    result = _invoke(runner, instance_dir, ['reconfig'], input=stdin)
    assert result.exit_code == 0
    assert 'Keine Nachricht mit "aquaPi" gefunden.' in result.output
    telegram_cfg = db.get_notification_config(str(instance_dir / 'users.sqlite'), 'Telegram')
    assert telegram_cfg == [{'bot_token': '12345:token', 'chat_name': 'My Chat',
                             'chat_id': '-42'}]


def test_reconfig_blank_telegram_chat_id_is_omitted_not_stored_empty(runner, instance_dir, telegram):
    telegram.offline = True
    stdin = 'n\ny\n12345:token\nMy Chat\n\n'
    result = _invoke(runner, instance_dir, ['reconfig'], input=stdin)
    assert result.exit_code == 0

    telegram_cfg = db.get_notification_config(str(instance_dir / 'users.sqlite'), 'Telegram')
    assert telegram_cfg == [{'bot_token': '12345:token', 'chat_name': 'My Chat'}]
    assert 'chat_id' not in telegram_cfg[0]


def test_reconfig_declining_a_channel_leaves_existing_config_untouched(runner, instance_dir):
    users_db = str(instance_dir / 'users.sqlite')
    db.set_notification_config(users_db, 'Email', [{'server': 'old', 'login': 'x',
                                                     'pwd': 'y', 'from': 'a', 'to': 'b'}])
    result = _invoke(runner, instance_dir, ['reconfig'], input='n\nn\n')
    assert result.exit_code == 0
    assert db.get_notification_config(users_db, 'Email')[0]['server'] == 'old'


def test_reconfig_declining_everything_reports_no_changes_and_skips_restart(runner, instance_dir):
    result = _invoke(runner, instance_dir, ['reconfig'], input='n\nn\n')
    assert result.exit_code == 0
    assert 'Keine Änderungen vorgenommen.' in result.output
    assert 'neu gestartet' not in result.output


def test_reconfig_restarts_an_active_systemd_service_after_a_real_change(runner, instance_dir, monkeypatch):
    monkeypatch.setattr(cli_module, '_systemd_service_active', lambda: True)
    calls = []
    monkeypatch.setattr(cli_module.subprocess, 'run', _fake_run_recorder(calls))

    stdin = 'y\nsmtp.example.com\nme@example.com\nsecret\nme@example.com\nyou@example.com\nn\n'
    result = _invoke(runner, instance_dir, ['reconfig'], input=stdin)
    assert result.exit_code == 0
    assert f'{cli_module._SERVICE_NAME}.service neu gestartet.' in result.output
    assert any(f'systemctl restart {cli_module._SERVICE_NAME}' in ' '.join(c) for c in calls)


def test_reconfig_no_restart_attempted_when_nothing_changed_even_if_service_active(
        runner, instance_dir, monkeypatch):
    monkeypatch.setattr(cli_module, '_systemd_service_active', lambda: True)
    calls = []
    monkeypatch.setattr(cli_module.subprocess, 'run', _fake_run_recorder(calls))

    result = _invoke(runner, instance_dir, ['reconfig'], input='n\nn\n')
    assert result.exit_code == 0
    assert 'Keine Änderungen vorgenommen.' in result.output
    assert calls == []  # no systemctl call at all - nothing to take effect


def test_reconfig_warns_but_does_not_fail_if_restart_itself_fails(
        runner, instance_dir, monkeypatch, telegram):
    telegram.offline = True
    monkeypatch.setattr(cli_module, '_systemd_service_active', lambda: True)
    monkeypatch.setattr(cli_module.subprocess, 'run', _fake_run_recorder([], fail_on='restart'))

    stdin = 'n\ny\n12345:token\nMy Chat\n\n'
    result = _invoke(runner, instance_dir, ['reconfig'], input=stdin)
    assert result.exit_code == 0  # the config was still saved successfully
    assert 'konnte nicht automatisch neu gestartet werden' in result.output
    # the actual save must not have been rolled back just because the
    # follow-up restart failed
    telegram_cfg = db.get_notification_config(str(instance_dir / 'users.sqlite'), 'Telegram')
    assert telegram_cfg[0]['chat_name'] == 'My Chat'


# --- reconfig with existing accounts ---------------------------------------------

def _email(to):
    return {'server': 's', 'login': 'l', 'pwd': 'geheim', 'from': 'a@x.test', 'to': to}


def _chat(name, chat_id):
    return {'bot_token': '12345:token', 'chat_name': name, 'chat_id': chat_id}


@pytest.fixture
def accounts(instance_dir):
    """ 2 emails, 3 chats; returns a function to read them again """
    users_db = str(instance_dir / 'users.sqlite')
    db.set_notification_config(users_db, 'Email', [_email('eins@x.test'), _email('zwei@x.test')])
    db.set_notification_config(users_db, 'Telegram', [_chat('A', 1), _chat('B', 2), _chat('C', 3)])
    return lambda channel: db.get_notification_config(users_db, channel)


def test_reconfig_adds_an_account(runner, instance_dir, accounts, telegram):
    telegram.updates = [_group_update('aquaPi')]
    result = _invoke(runner, instance_dir, ['reconfig'],
                     input='n\nj\nn\n12345:token\n\n\n\n')
    assert result.exit_code == 0, result.output
    assert [a['chat_name'] for a in accounts('Telegram')] == ['A', 'B', 'C', 'Aquarium']
    assert len(accounts('Email')) == 2


def test_reconfig_changes_one_chat_and_keeps_its_token(runner, instance_dir, accounts, telegram):
    telegram.updates = [_group_update('aquaPi', chat_id=-100777, title='B')]
    # change #2, keep the token, message sent, accept the chat, done
    result = _invoke(runner, instance_dir, ['reconfig'], input='n\nj\na\n2\n\n\n\n\n')
    assert result.exit_code == 0, result.output
    assert accounts('Telegram') == [_chat('A', 1), _chat('B', -100777), _chat('C', 3)]


def test_reconfig_changes_one_email(runner, instance_dir, accounts):
    # change #1: keep all but the recipient
    result = _invoke(runner, instance_dir, ['reconfig'],
                     input='j\na\n1\n\n\n\n\nneu@x.test\n\nn\n')
    assert result.exit_code == 0, result.output
    assert accounts('Email') == [_email('neu@x.test'), _email('zwei@x.test')]
    assert 'geheim' not in result.output


def test_reconfig_removes_one_account_after_confirmation(runner, instance_dir, accounts):
    result = _invoke(runner, instance_dir, ['reconfig'], input='n\nj\nl\n2\n\nl\n2\nj\n\n')
    assert result.exit_code == 0, result.output
    assert [a['chat_name'] for a in accounts('Telegram')] == ['A', 'C']
    assert 'rücken eine Nummer auf' in result.output


def test_reconfig_menu_without_change_saves_nothing(runner, instance_dir, accounts):
    result = _invoke(runner, instance_dir, ['reconfig'], input='j\n\nj\nx\n\n')
    assert result.exit_code == 0
    assert 'Keine Änderungen vorgenommen.' in result.output
    assert '12345:token' not in result.output


# --- test-notify --------------------------------------------------------------------

class _FakeChats:
    """ Telegram API with one group; 'member' is our bot's membership """
    def __init__(self, member, may_send=True, send_error=None, type_='supergroup'):
        self.sent = []
        self.send_error = send_error
        self.results = {
            'getMe': {'id': 7, 'username': 'aqua_bot'},
            'getChat': {'type': type_, 'title': 'Aquarium',
                        'permissions': {'can_send_messages': may_send}},
            'getChatMemberCount': 4,
            'getChatMember': member}

    def __call__(self, url, json=None, timeout=None):
        api = url.rsplit('/', 1)[1]
        if api == 'sendMessage':
            if self.send_error:
                return _FakeResponse({'ok': False, 'error_code': 400,
                                      'description': self.send_error})
            self.sent.append(json['text'])
            return _FakeResponse({'ok': True, 'result': {}})
        return _FakeResponse({'ok': True, 'result': self.results[api]})


@pytest.mark.parametrize('member,may_send,type_,ok', [
    ({'status': 'member'}, True, 'supergroup', True),
    ({'status': 'member'}, False, 'supergroup', False),
    ({'status': 'administrator'}, False, 'supergroup', True),
    ({'status': 'administrator', 'can_post_messages': False}, True, 'channel', False),
    ({'status': 'restricted', 'can_send_messages': False}, True, 'supergroup', False),
    ({'status': 'restricted', 'can_send_messages': True}, True, 'supergroup', True),
    ({'status': 'kicked'}, True, 'supergroup', False),
])
def test_telegram_chat_status(monkeypatch, member, may_send, type_, ok):
    monkeypatch.setattr(dt_mod.requests, 'post', _FakeChats(member, may_send, type_=type_))
    assert dt_mod.telegram_chat_status(_chat('A', 1))['may_write'] == ok


def test_test_notify_reports_each_account(runner, instance_dir, accounts, monkeypatch):
    chats = _FakeChats({'status': 'member'}, send_error='not enough rights')
    monkeypatch.setattr(dt_mod.requests, 'post', chats)
    mails = []
    monkeypatch.setattr(dt_mod.DriverEmail, '_send', lambda self, text, urgent: mails.append(text))
    result = _invoke(runner, instance_dir, ['test-notify'])
    assert result.exit_code == 1
    assert len(mails) == 2 and result.output.count('Testnachricht gesendet') == 2
    assert result.output.count('not enough rights') == 3
    assert '@aqua_bot (member)' in result.output and '4 Mitglieder' in result.output
    assert '12345:token' not in result.output and 'geheim' not in result.output


def test_test_notify_check_only_sends_nothing(runner, instance_dir, accounts, monkeypatch):
    chats = _FakeChats({'status': 'member'})
    monkeypatch.setattr(dt_mod.requests, 'post', chats)
    monkeypatch.setattr(dt_mod.DriverEmail, '_send', lambda *args, **kwargs: 1 / 0)
    result = _invoke(runner, instance_dir, ['test-notify', '--check-only'])
    assert result.exit_code == 0 and not chats.sent


def test_test_notify_without_accounts(runner, instance_dir):
    result = _invoke(runner, instance_dir, ['test-notify'])
    assert result.exit_code == 0 and 'keine Benachrichtigungen' in result.output


# --- service-unit --------------------------------------------------------------

def test_service_unit_renders_expected_content(runner, instance_dir):
    result = runner.invoke(cli, ['service-unit'])
    assert result.exit_code == 0
    assert 'Type=simple' in result.output
    assert 'gunicorn' not in result.output.lower()
    assert f'User={getpass.getuser()}' in result.output
    assert 'ExecStart=' in result.output and '/venv/bin/flask run --host 0.0.0.0 --port 5000' in result.output
    assert '[Install]' in result.output and 'WantedBy=multi-user.target' in result.output


def test_service_unit_custom_host_and_port(runner):
    result = runner.invoke(cli, ['service-unit', '--host', '127.0.0.1', '--port', '8080'])
    assert result.exit_code == 0
    assert '--host 127.0.0.1 --port 8080' in result.output


def test_service_unit_install_and_uninstall_together_is_rejected(runner):
    result = runner.invoke(cli, ['service-unit', '--install', '--uninstall'])
    assert result.exit_code != 0
    assert 'mutually exclusive' in result.output


def test_init_admin_creates_admin_and_prints_a_working_password(runner, tmp_path):
    # a fresh release install: no instance/ dir and no users yet
    instance = tmp_path / 'instance'
    result = _invoke(runner, instance, ['init-admin'])
    assert result.exit_code == 0, result.output

    password = next(line.split(':', 1)[1].strip() for line in result.output.splitlines()
                    if 'Passwort:' in line)
    row = db.get_user_by_username(str(instance / 'users.sqlite'), 'admin')
    assert row['role'] == 'admin'
    assert check_password_hash(row['password_hash'], password)


def test_init_admin_leaves_existing_users_alone(runner, tmp_path):
    instance = tmp_path / 'instance'
    _invoke(runner, instance, ['init-admin'])
    before = db.list_users(str(instance / 'users.sqlite'))

    result = _invoke(runner, instance, ['init-admin'])
    assert result.exit_code == 0
    assert 'Passwort:' not in result.output
    assert db.list_users(str(instance / 'users.sqlite')) == before


def test_reconfig_works_without_an_instance_dir(runner, tmp_path):
    # install.sh runs reconfig before the app has ever started, so before
    # anything created instance/ - this used to fail with
    # "unable to open database file" and abort the installer
    instance = tmp_path / 'instance'
    result = _invoke(runner, instance, ['reconfig'], input='n\nn\n')
    assert result.exit_code == 0, result.output
    assert instance.is_dir()


def test_service_unit_includes_questdb_and_orders_aquapi_after_it(runner, monkeypatch):
    monkeypatch.setattr(cli_module, '_find_questdb',
                        lambda root: ('/opt/questdb-7.4.2/questdb.sh', '/usr/lib/jvm/java-17'))
    result = runner.invoke(cli, ['service-unit'])
    assert result.exit_code == 0, result.output
    assert '# /etc/systemd/system/questdb.service' in result.output
    assert 'ExecStart=/opt/questdb-7.4.2/questdb.sh start -c' in result.output
    assert 'Environment=JAVA_HOME=/usr/lib/jvm/java-17' in result.output
    assert 'After=network-online.target questdb.service' in result.output
    assert 'Wants=network-online.target questdb.service' in result.output
    # aquapi.service must only start once QuestDB accepts connections
    assert "ExecStartPost=/bin/bash -c 'for i in {1..90}; do (echo > /dev/tcp/127.0.0.1/8812)" in result.output
    assert 'TimeoutStartSec=150' in result.output


def test_service_unit_without_questdb_has_no_questdb_unit(runner, monkeypatch):
    monkeypatch.setattr(cli_module, '_find_questdb', lambda root: None)
    result = runner.invoke(cli, ['service-unit'])
    assert result.exit_code == 0
    assert 'questdb' not in result.output
    assert 'After=network-online.target\n' in result.output


def test_find_questdb_uses_the_release_from_init(tmp_path):
    (tmp_path / 'init').write_text('QuestRel="7.4.2"  # comment\n')
    for rel in ('7.1.3', '7.4.2'):
        d = tmp_path / f'questdb-{rel}' / 'bin'
        d.mkdir(parents=True)
        (d / 'questdb.sh').write_text('#!/bin/sh\n')
        (d / 'java').write_text('')      # bundled JRE
    script, java_home = cli_module._find_questdb(str(tmp_path))
    assert script.endswith('questdb-7.4.2/bin/questdb.sh')
    assert java_home is None


def test_service_unit_install_writes_and_starts_both_units(runner, monkeypatch):
    monkeypatch.setattr(cli_module, '_find_questdb', lambda root: ('/q/questdb.sh', None))
    calls = []
    monkeypatch.setattr(cli_module.subprocess, 'run',
                        lambda cmd, **kw: calls.append(cmd) or subprocess.CompletedProcess(cmd, 0))
    result = runner.invoke(cli, ['service-unit', '--install', '--yes'])
    assert result.exit_code == 0, result.output
    starts = [c[-1] for c in calls if c[:4] == ['sudo', 'systemctl', 'enable', '--now']]
    assert starts == ['questdb', 'aquapi']
    # a QuestDB started by hand (./init) is stopped before the unit takes over
    assert calls.index(['/q/questdb.sh', 'stop']) < calls.index(
        ['sudo', 'systemctl', 'enable', '--now', 'questdb'])


def test_find_questdb_is_none_on_32_bit(tmp_path, monkeypatch):
    d = tmp_path / 'questdb-7.4.2'
    d.mkdir()
    (d / 'questdb.sh').write_text('#!/bin/sh\n')
    monkeypatch.setattr(cli_module.platform, 'architecture', lambda: ('32bit', 'ELF'))
    assert cli_module._find_questdb(str(tmp_path)) is None


# --- language of init-admin / reconfig -----------------------------------------

@pytest.mark.parametrize('env, file, expected', [
    ({'AQUAPI_LANG': 'en', 'LANG': 'de_DE.UTF-8'}, 'de', 'en'),   # override wins
    ({'LANG': 'en_GB.UTF-8'}, 'de', 'de'),                         # saved choice beats locale
    ({'LANG': 'de_AT.UTF-8'}, None, 'de'),
    ({'LANG': 'en_GB.UTF-8'}, None, 'en'),                         # Raspberry Pi OS default
    ({}, None, 'en'),
])
def test_language_detection(monkeypatch, tmp_path, env, file, expected):
    for var in ('AQUAPI_LANG', 'LC_ALL', 'LC_MESSAGES', 'LANG'):
        monkeypatch.delenv(var, raising=False)
    for var, value in env.items():
        monkeypatch.setenv(var, value)
    if file:
        (tmp_path / 'language').write_text(file + '\n')
    assert cli_module._detect_lang(str(tmp_path)) == expected


def test_init_admin_in_english(runner, tmp_path, monkeypatch):
    monkeypatch.setenv('AQUAPI_LANG', 'en')
    result = _invoke(runner, tmp_path / 'instance', ['init-admin'])
    assert result.exit_code == 0
    assert 'Your admin login' in result.output
    assert 'Password:' in result.output


def test_reconfig_in_english(runner, instance_dir, monkeypatch):
    monkeypatch.setenv('AQUAPI_LANG', 'en')
    result = _invoke(runner, instance_dir, ['reconfig'], input='n\nn\n')
    assert result.exit_code == 0
    assert 'Set up Email now? [y/N]' in result.output
    assert 'No changes made.' in result.output


def test_reconfig_german_accepts_j(runner, instance_dir):
    stdin = 'j\nsmtp.example.com\nme@example.com\nsecret\nme@example.com\nyou@example.com\nn\n'
    result = _invoke(runner, instance_dir, ['reconfig'], input=stdin)
    assert result.exit_code == 0
    assert 'Email jetzt einrichten? [j/N]' in result.output
    assert db.get_notification_config(str(instance_dir / 'users.sqlite'), 'Email')
