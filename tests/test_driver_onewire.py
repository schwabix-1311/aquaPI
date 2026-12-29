#!/usr/bin/env python3
""" Tests for DriverDS1820's 1-Wire pin detection
    (aquaPi/driver/DriverOneWire.py) - fake device tree files, no hardware.
"""

import pytest

import aquaPi.driver.DriverOneWire as ow
from aquaPi.driver.base import DriverReadError, PortFunc


def _gpios(tmp_path, name, *cells):
    node = tmp_path / name / 'of_node'
    node.mkdir(parents=True)
    (node / 'gpios').write_bytes(b''.join(c.to_bytes(4, 'big') for c in cells))


def _pattern(tmp_path):
    return str(tmp_path / '*' / 'of_node' / 'gpios')


def test_w1_pin_from_device_tree(tmp_path):
    # as read on a Pi Zero 2 W with plain dtoverlay=w1-gpio
    _gpios(tmp_path, 'onewire@0', 7, 4, 0)
    assert ow.w1_gpio_pins(_pattern(tmp_path)) == [4]


def test_w1_second_bus_and_pullup_pin(tmp_path):
    _gpios(tmp_path, 'onewire@0', 7, 4, 0)
    _gpios(tmp_path, 'onewire@16', 7, 22, 0, 7, 23, 0)   # data + pull-up pin
    assert ow.w1_gpio_pins(_pattern(tmp_path)) == [4, 22, 23]


def test_w1_not_enabled(tmp_path):
    assert ow.w1_gpio_pins(_pattern(tmp_path)) == []


def _sensor(tmp_path, monkeypatch, raw, millideg, with_temperature=True):
    """ a DS1820 as the kernel shows it in sysfs """
    monkeypatch.setattr('aquaPi.driver.base.is_raspi', lambda: True)
    (tmp_path / 'w1_slave').write_text(f'{raw} : crc={raw[-2:]} YES\n{raw} t={millideg}\n')
    if with_temperature:
        (tmp_path / 'temperature').write_text(f'{millideg}\n')
    drv = ow.DriverDS1820({'adr': str(tmp_path)}, PortFunc.Ain)
    assert not drv._fake
    return drv


@pytest.mark.parametrize('with_temperature', [True, False])
def test_all_zero_answer_is_no_reading(tmp_path, monkeypatch, with_temperature):
    # seen on a Pi 3 right after the data wire was pulled off
    drv = _sensor(tmp_path, monkeypatch, '00 00 00 00 00 00 00 00 00', 0, with_temperature)
    with pytest.raises(DriverReadError):
        drv.read()


@pytest.mark.parametrize('with_temperature', [True, False])
def test_real_temperatures_are_read(tmp_path, monkeypatch, with_temperature):
    drv = _sensor(tmp_path, monkeypatch, '34 01 4b 46 7f ff 0c 10 1c', 19250, with_temperature)
    assert drv.read() == 19.25


def test_real_zero_degrees_is_valid(tmp_path, monkeypatch):
    drv = _sensor(tmp_path, monkeypatch, '00 00 4b 46 7f ff 0c 10 1c', 0)
    assert drv.read() == 0
