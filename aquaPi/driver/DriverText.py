#!/usr/bin/env python3

from collections import deque
from datetime import datetime
import logging
from socket import gethostname
import smtplib
from threading import Condition, Thread
import time
from email.message import EmailMessage
from typing import Any, Callable
import requests

from . import driver_config
from .base import (OutDriver, IoPort, PortFunc, DriverConfigError)


log = logging.getLogger('driver.DriverText')

NET_TIMEOUT = 15    # [s], e.g. a mail server that doesn't answer


def _host_label() -> str:
    """ short hostname for tagging outgoing messages, e.g. 'aquapi2' -
        lets recipients tell which aquaPi a mail/message came from when
        several share an inbox or Telegram chat
    """
    return gethostname().split('.')[0]


class Outbox:
    """ Messages that could not be sent, e.g. without internet connection.
        A thread retries them until they get through or are too old. They
        are kept in memory only, i.e. lost when aquaPi stops.
    """

    MAX_AGE = 24 * 60 * 60      # [s]
    MAX_CNT = 100               # then the oldest is dropped
    FIRST_DELAY = 60.0          # [s], doubled after each failure ...
    MAX_DELAY = 600.0           # ... up to this

    def __init__(self):
        self._queue: deque = deque()
        self._cond = Condition()
        self._thread: Thread | None = None

    def add(self, name: str, text: str, send: Callable[[str], None]) -> None:
        """ queue a message; 'send' must raise if it fails """
        with self._cond:
            if len(self._queue) >= self.MAX_CNT:
                log.error('Too many unsent messages, dropping the oldest')
                self._queue.popleft()
            self._queue.append((time.time(), name, text, send))
            if not self._thread:
                self._thread = Thread(name='outbox', target=self._run, daemon=True)
                self._thread.start()

    def _run(self) -> None:
        delay = self.FIRST_DELAY
        while True:
            time.sleep(delay)
            sent_any = self._retry()
            delay = self.FIRST_DELAY if sent_any else min(2 * delay, self.MAX_DELAY)
            with self._cond:
                if not self._queue:
                    self._thread = None
                    return

    def _retry(self) -> bool:
        """ try each message once, returns True if any was sent """
        with self._cond:
            pending = list(self._queue)
        sent_any = False
        offline = set()     # keep the order, and don't wait for each timeout
        for item in pending:
            created, name, text, send = item
            if name in offline:
                continue
            stamp = datetime.fromtimestamp(created).strftime('%d.%m. %H:%M')
            try:
                send(f'{text}\n(verspätet gesendet, Meldung von {stamp})')
                log.warning('%s: sent the delayed message of %s', name, stamp)
                sent_any = True
            except Exception as ex:
                if not _is_permanent(ex) and time.time() - created < self.MAX_AGE:
                    offline.add(name)
                    continue
                log.error('%s: giving up on the message of %s: %r', name, stamp, ex)
            with self._cond:
                if item in self._queue:
                    self._queue.remove(item)
        return sent_any


def _is_permanent(ex: Exception) -> bool:
    """ will sending fail again, e.g. due to a wrong password? """
    if isinstance(ex, smtplib.SMTPRecipientsRefused):
        return all(code >= 500 for code, _ in ex.recipients.values())
    if isinstance(ex, smtplib.SMTPResponseException):
        return ex.smtp_code >= 500
    return not isinstance(ex, OSError)      # incl. those of smtplib and requests


outbox = Outbox()


# ========== text (Email/Telegram) ==========


class DriverText(OutDriver):
    """ abstract base of text (output) drivers such as email, Telegram, display
    """

    def __init__(self, cfg: dict[str, str], func: PortFunc):
        super().__init__(cfg, func)
        self.name = '!abstract TEXT'
        self._val: str = ''

    @staticmethod
    def _host_tag(line: str) -> str:
        """ fold the sending host into a single line (email subject or the
            message's 1st line), no extra line - see _host_label()
        """
        return f'[{_host_label()}] {line}'

    def _send_or_queue(self, text: str, send: Callable[[str], None]) -> None:
        try:
            send(text)
        except Exception as ex:
            if _is_permanent(ex):
                log.error('%s failed to send a message: %r', self.name, ex)
            else:
                log.error('%s can not send a message now, will retry: %r', self.name, ex)
                outbox.add(self.name, text, send)

    # pylint: disable-next=arguments-renamed
    def write(self, subj_text: str) -> None:
        """ 1st line of subj_text is headline, rest is body
        """
        self._val = subj_text

    def read(self) -> str:
        """ read previously written text
        """
        return self._val


class DriverEmail(DriverText):
    """ this driver produces email from a text
    """

    _BUS = 'web API'

    @staticmethod
    def find_ports() -> dict[str, IoPort]:
        io_ports = {}
        if 'Email' not in driver_config:
            log.info('Email is not configured, no Email alerts (set up with ./manage reconfig)')
            return io_ports

        idx = 0
        for cfg in driver_config['Email']:
            req = {'server', 'login', 'pwd', 'from', 'to'}
            if not req <= cfg.keys():
                log.error("Incomplete email configuration #%d!\n"
                          "Please add values for %s to the global config file.",
                          idx + 1, req - cfg.keys())
                raise DriverConfigError()

            try:
                with smtplib.SMTP(cfg['server'], timeout=NET_TIMEOUT) as smtp:
                    # smtp.set_debuglevel(1)
                    smtp.starttls()
                    smtp.login(cfg['login'], cfg['pwd'])

            except Exception as ex:
                if not _is_permanent(ex):
                    # e.g. a router starting slower than we do
                    log.warning('The email server can not be reached yet, messages will be retried: %r', ex)
                else:
                    log.error(str(ex))
                    raise DriverConfigError('Email failure! Check error message:'
                                            + str(ex)) from ex

            port_name = f'Email #{idx + 1}'
            io_ports[port_name] = IoPort(PortFunc.Tout,
                                         DriverEmail,
                                         {'idx': str(idx),
                                          'server': cfg['server'],
                                          'login': cfg['login'],
                                          'pwd': cfg['pwd'],
                                          'from': cfg['from'],
                                          'to': cfg['to'],
                                          },
                                         [],
                                         shareable=True)
            idx += 1
        return io_ports

    def __init__(self, cfg: dict[str, str], func: PortFunc):
        super().__init__(cfg, func)
        self.name = f'Email({cfg["to"]})'
        self.urgent = False     # mark emails as high priority

    def write(self, subj_text: str) -> None:
        """ 1st line is used as subject, rest is body
            If only single line, body will repeat the subject.
        """
        log.verbose('%s -> %r', self.name, subj_text)
        urgent = self.urgent
        self._send_or_queue(subj_text, lambda text: self._send(text, urgent))
        self._val = subj_text

    def _send(self, subj_text: str, urgent: bool) -> None:
        msg = EmailMessage()
        subject, _, body = subj_text.partition('\n')
        msg['Subject'] = self._host_tag(subject)
        msg.set_content(body if '\n' in subj_text else subject)
        msg['From'] = self.cfg["from"]
        msg['To'] = self.cfg["to"]
        if urgent:
            msg['Importance'] = 'high'      # Outlook
            msg['X-Priority'] = '1'         # Thunderbird & others

        with smtplib.SMTP(self.cfg['server'], timeout=NET_TIMEOUT) as smtp:
            # smtp.set_debuglevel(1)
            smtp.starttls()
            smtp.login(self.cfg['login'], self.cfg['pwd'])
            smtp.send_message(msg)


def telegram_url(bot_token: str) -> str:
    return f'https://api.telegram.org/bot{bot_token}/'


def telegram_bot_name(bot_token: str) -> str:
    """ the bot's @username; raises DriverConfigError for an invalid
        token, requests' exceptions if Telegram can't be reached
    """
    return DriverTelegram._bot_request(telegram_url(bot_token), 'getMe')['username']


def find_telegram_chat(bot_token: str) -> dict[str, Any] | None:
    """ {'chat_id', 'chat_name'} of the latest message containing "aquaPi"
        the bot received (Telegram keeps them for 24 hours), or None.
        Works for groups, direct chats with the bot and channels. In a
        group, a bot in its default privacy mode only sees commands, so
        that is where '/aquapi@<bot name>' is needed.
    """
    updates = DriverTelegram._bot_request(telegram_url(bot_token), 'getUpdates')
    for upd in reversed(updates or []):
        msg = upd.get('message') or upd.get('channel_post') or {}
        if 'aquapi' in (msg.get('text') or '').lower():
            chat = msg['chat']
            name = (chat.get('title') or chat.get('username')
                    or chat.get('first_name') or str(chat['id']))
            return {'chat_id': chat['id'], 'chat_name': name}
    return None


def telegram_chat_status(cfg: dict[str, Any]) -> dict[str, Any]:
    """ what Telegram's server knows about a configured chat and our bot in
        it, without sending anything:
        {'bot', 'title', 'type', 'members', 'status', 'may_write'}
        Raises DriverConfigError with Telegram's reason, e.g. for an
        unknown chat, or requests' exceptions if it can't be reached.
    """
    url = telegram_url(cfg['bot_token'])
    bot = DriverTelegram._bot_request(url, 'getMe')
    chat = DriverTelegram._bot_request(url, 'getChat', json={'chat_id': cfg['chat_id']})
    result = {'bot': bot['username'], 'type': chat['type'], 'members': None,
              'title': (chat.get('title') or chat.get('username')
                        or chat.get('first_name') or ''),
              'status': 'member', 'may_write': True}
    if chat['type'] == 'private':
        return result

    result['members'] = DriverTelegram._bot_request(
        url, 'getChatMemberCount', json={'chat_id': cfg['chat_id']})
    member = DriverTelegram._bot_request(
        url, 'getChatMember', json={'chat_id': cfg['chat_id'], 'user_id': bot['id']})
    status = result['status'] = member['status']
    if status == 'administrator':
        may_write = chat['type'] != 'channel' or member.get('can_post_messages', False)
    elif status == 'restricted':
        may_write = member.get('can_send_messages', False)
    elif status == 'member':
        may_write = (chat['type'] != 'channel'
                     and chat.get('permissions', {}).get('can_send_messages', True))
    else:
        may_write = status == 'creator'     # else 'left' or 'kicked'
    result['may_write'] = may_write
    return result


def send_test_message(channel: str, cfg: dict[str, Any], text: str) -> None:
    """ send right now, raises if it fails """
    if channel == 'Email':
        DriverEmail(cfg, PortFunc.Tout)._send(text, urgent=False)
    else:
        DriverTelegram({**cfg, 'url': telegram_url(cfg['bot_token'])}, PortFunc.Tout)._send(text)


class DriverTelegram(DriverText):
    """ this driver sends messages to a Telegram chat via a bot.
        `./manage reconfig` asks for the bot token and finds the chat id
        via find_telegram_chat(). A configuration without chat id is
        completed the same way at startup, but only for this run - it
        isn't saved.
        Caveat: when Telegram upgrades a group to a supergroup, the chat
        gets a new id and the configured one stops working.
    """

    _BUS = 'web API'

    @staticmethod
    def _bot_request(url: str, api: str, json: dict | None = None) -> Any:
        try:
            res = requests.post(f"{url}{api}", json=json, timeout=10).json()
        except requests.exceptions.RequestException as ex:
            # 'from None', as the original has the URL with the bot token,
            # a credential that must not get into the log
            raise requests.exceptions.ConnectionError(
                f'Telegram: {type(ex).__name__}') from None
        if not res['ok']:
            code = res.get('error_code', 0)
            if code == 429 or code >= 500:
                raise requests.exceptions.ConnectionError(f'Telegram: error {code}')
            raise DriverConfigError(f'Telegram refused: {code} {res.get("description", "")}')
        return res['result']

    @staticmethod
    def find_ports() -> dict[str, IoPort]:
        io_ports = {}
        if 'Telegram' not in driver_config:
            log.info('Telegram is not configured, no Telegram alerts (set up with ./manage reconfig)')
            return io_ports

        idx = 0
        for cfg in driver_config['Telegram']:
            if not cfg['bot_token']:
                log.error("The global configuration #%d contains no bot token for Telegram",
                          idx + 1)
                raise DriverConfigError()

            url = telegram_url(cfg['bot_token'])
            try:
                DriverTelegram._bot_request(url, 'getMe')
            except requests.exceptions.ConnectionError:
                log.warning('Telegram can not be reached yet, messages will be retried')

            except DriverConfigError:
                # never log the token itself, it's a credential
                log.error("The bot token of Telegram configuration #%d is invalid!", idx + 1)

            except Exception as ex:
                log.error(str(ex))
                raise DriverConfigError('Telegram failure! Check error message:'
                                        + str(ex)) from ex

            if 'chat_id' not in cfg:
                chat = find_telegram_chat(cfg['bot_token'])
                if chat:
                    cfg.update(chat)
                    log.info("Found Telegram chat %s - run ./manage reconfig to keep it",
                             cfg['chat_name'])

            req = {'bot_token', 'chat_name', 'chat_id'}
            if not req <= cfg.keys():
                log.error("Incomplete Telegram configuration #%d!\n"
                          "Missing %r - set it up with ./manage reconfig.",
                          idx + 1, req - cfg.keys())
                raise DriverConfigError()

            port_name = f'Telegram #{idx + 1}'
            io_ports[port_name] = IoPort(PortFunc.Tout,
                                         DriverTelegram,
                                         {'idx': str(idx),
                                          'url': url,
                                          'chat_name': cfg['chat_name'],
                                          'chat_id': cfg['chat_id']
                                          },
                                         [],
                                         shareable=True)
            idx += 1
        return io_ports

    def __init__(self, cfg: dict[str, str], func: PortFunc):
        super().__init__(cfg, func)
        self.name = f'Telegram({cfg["chat_name"]})'

    def write(self, subj_text: str) -> None:
        """ all lines are sent as one message
        """
        self._send_or_queue(subj_text, self._send)
        self._val = subj_text

    def _send(self, text: str) -> None:
        payload = {"chat_id": self.cfg['chat_id'], 'text': self._host_tag(text)}
        res = DriverTelegram._bot_request(self.cfg['url'], 'sendMessage', json=payload)
        log.verbose('%s -> %r : %r', self.name, text, res)
