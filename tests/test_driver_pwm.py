"""
DriverPWM's sysfs setup against a fake sysfs tree in tmp_path: the kernel
creates a channel's files root-only, udev makes them writable some time later.
"""

import os
from threading import Timer

import pytest

import aquaPi.driver.DriverPWM as pwm_module
from aquaPi.driver.base import DriverError, PortFunc

ATTRS = ('period', 'duty_cycle', 'enable')


@pytest.fixture
def pwm(tmp_path, monkeypatch):
    """ the driver class, set up to use a fake pwmchip in tmp_path. File
        modes don't stop root, so access() is replaced by a mode check.
    """
    cls = pwm_module.DriverPWM
    monkeypatch.setattr('aquaPi.driver.base.is_raspi', lambda: True)
    monkeypatch.setattr(pwm_module, 'access',
                        lambda f, _: os.path.exists(f) and bool(os.stat(f).st_mode & 0o200))
    monkeypatch.setattr(cls, 'PWMCHIP', str(tmp_path))
    monkeypatch.setattr(cls, 'READY_TIMEOUT', 3.0)
    (tmp_path / 'export').touch()
    return cls


def _create_channel(chip, mode):
    (chip / 'pwm1').mkdir()
    for attr in ATTRS:
        (chip / 'pwm1' / attr).touch(mode=mode)


def _make_writable(chip, attrs=ATTRS):
    for attr in attrs:
        (chip / 'pwm1' / attr).chmod(0o644)


def _create(cls):
    return cls({'pin': 19, 'channel': 1}, PortFunc.Aout)


def _content(chip, attr):
    return (chip / 'pwm1' / attr).read_text()


def test_waits_for_slow_udev_after_export(pwm, tmp_path):
    timers = [Timer(.1, _create_channel, (tmp_path, 0o444)),
              Timer(.7, _make_writable, (tmp_path, ('period',))),
              Timer(.9, _make_writable, (tmp_path,))]
    for t in timers:
        t.start()
    driver = _create(pwm)
    assert (tmp_path / 'export').read_text() == '1'
    assert _content(tmp_path, 'period') == str(pwm.PERIOD_NS)
    driver.write(50)
    assert _content(tmp_path, 'enable') == '1'
    driver.close()
    assert _content(tmp_path, 'enable') == '0'


def test_existing_channel_is_not_exported_again(pwm, tmp_path):
    _create_channel(tmp_path, 0o644)
    _create(pwm)
    assert (tmp_path / 'export').read_text() == ''


def test_existing_channel_still_waits_for_udev(pwm, tmp_path):
    _create_channel(tmp_path, 0o444)
    Timer(.3, _make_writable, (tmp_path,)).start()
    _create(pwm)
    assert _content(tmp_path, 'enable') == '0'


def test_timeout_names_the_files_and_close_stays_quiet(pwm, tmp_path, monkeypatch):
    monkeypatch.setattr(pwm, 'READY_TIMEOUT', .2)
    _create_channel(tmp_path, 0o444)
    driver = pwm.__new__(pwm)
    with pytest.raises(DriverError, match='pwm1/period'):
        driver.__init__({'pin': 19, 'channel': 1}, PortFunc.Aout)
    driver.close()      # must not touch the unusable channel
