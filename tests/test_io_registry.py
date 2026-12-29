#!/usr/bin/env python3
""" IoRegistry port reservation semantics, in particular deps:
    - a dual-use pin ('PWM 1' owns 'GPIO 19 in/out') must not be
      double-claimed, in either claim order
    - ports that only *share* a dep (a bus: several DS1820 on one 1-Wire
      pin, several ADC channels on one I2C bus) may coexist
"""

import pytest

from aquaPi.driver import create_io_registry, IoRegistry, PortFunc
from aquaPi.driver.base import DriverPortInuseError


@pytest.fixture(autouse=True, scope='module')
def _io():
    create_io_registry()


@pytest.fixture
def reg():
    r = IoRegistry.get()
    yield r
    # drain any claim a failing test might have leaked
    for name, cnt in list(IoRegistry._primary_claims.items()):
        for _ in range(cnt):
            try:
                r.driver_destruct(name, _Dummy())
            except Exception:
                IoRegistry._primary_claims.pop(name, None)


class _Dummy:
    def close(self):
        pass


def _free(reg, func):
    return set(reg.get_ports_by_function([func], in_use=False))


def test_dual_use_pin_blocks_the_other_form_either_order(reg):
    # claim the raw GPIO first, then the PWM that repurposes the same pin
    d = reg.driver_factory('GPIO 19 out')
    assert 'PWM 1' not in _free(reg, PortFunc.Aout)
    with pytest.raises(DriverPortInuseError):
        reg.driver_factory('PWM 1')
    reg.driver_destruct('GPIO 19 out', d)
    assert 'PWM 1' in _free(reg, PortFunc.Aout)

    # and the other order: PWM first, then the raw GPIO
    d = reg.driver_factory('PWM 1')
    assert 'GPIO 19 out' not in _free(reg, PortFunc.Bout)
    with pytest.raises(DriverPortInuseError):
        reg.driver_factory('GPIO 19 out')
    reg.driver_destruct('PWM 1', d)
    assert 'GPIO 19 out' in _free(reg, PortFunc.Bout)


def test_preview_release_of_a_dep_unblocks_its_primary(reg):
    # claim the raw GPIO for real, hiding 'PWM 1' - a preview that
    # releases just the GPIO must report 'PWM 1' free, while the real
    # registry still reports it in-use (item #8: freeing a dep pin can
    # unblock a primary port that was only hidden because of it)
    d = reg.driver_factory('GPIO 19 out')
    try:
        assert 'PWM 1' not in _free(reg, PortFunc.Aout)

        preview = reg.preview()
        assert not preview.is_free('PWM 1')
        preview.release('GPIO 19 out')
        assert preview.is_free('PWM 1')

        # the real registry is untouched by the preview
        assert 'PWM 1' not in _free(reg, PortFunc.Aout)
    finally:
        reg.driver_destruct('GPIO 19 out', d)


def test_preview_does_not_mutate_the_real_registry(reg):
    preview = reg.preview()
    preview.claim('PWM 1')
    assert preview.is_free('PWM 1') is False
    # the real registry never saw this claim
    assert 'PWM 1' in _free(reg, PortFunc.Aout)
    assert IoRegistry._primary_claims.get('PWM 1', 0) == 0


def test_preview_claim_rejects_the_same_dual_use_conflict_either_order(reg):
    preview = reg.preview()
    preview.claim('PWM 1')
    with pytest.raises(DriverPortInuseError):
        preview.claim('GPIO 19 out')

    preview = reg.preview()
    preview.claim('GPIO 19 out')
    with pytest.raises(DriverPortInuseError):
        preview.claim('PWM 1')


def test_shared_bus_dep_allows_multiple_primaries(reg):
    # two ADC channels on the same I2C bus pins (deps 'GPIO 2 in/out')
    d1 = reg.driver_factory('ADC #1 in 0')
    d2 = reg.driver_factory('ADC #1 in 1')
    reg.driver_destruct('ADC #1 in 0', d1)
    reg.driver_destruct('ADC #1 in 1', d2)

    # a raw GPIO claim on a bus pin is still refused while a channel holds it
    d1 = reg.driver_factory('ADC #1 in 0')
    assert 'GPIO 2 out' not in _free(reg, PortFunc.Bout)
    with pytest.raises(DriverPortInuseError):
        reg.driver_factory('GPIO 2 out')
    reg.driver_destruct('ADC #1 in 0', d1)


def test_gpio_pin_is_either_input_or_output(reg):
    # 'GPIO 13 in' and 'GPIO 13 out' are the same pin: claiming one must
    # block the other, in either order
    d = reg.driver_factory('GPIO 13 out')
    assert 'GPIO 13 in' not in _free(reg, PortFunc.Bin)
    with pytest.raises(DriverPortInuseError):
        reg.driver_factory('GPIO 13 in')
    reg.driver_destruct('GPIO 13 out', d)
    assert 'GPIO 13 in' in _free(reg, PortFunc.Bin)

    d = reg.driver_factory('GPIO 13 in')
    assert 'GPIO 13 out' not in _free(reg, PortFunc.Bout)
    with pytest.raises(DriverPortInuseError):
        reg.driver_factory('GPIO 13 out')
    reg.driver_destruct('GPIO 13 in', d)
    assert 'GPIO 13 out' in _free(reg, PortFunc.Bout)


def test_pca9685_channel_is_either_dimmer_or_switch(reg):
    # each PCA9685 channel is offered as 'PWM' (Aout) and 'out' (Bout);
    # claiming one form must block the other, in either order
    d = reg.driver_factory('PCA9685 #1 CH5 PWM')
    assert 'PCA9685 #1 CH5 out' not in _free(reg, PortFunc.Bout)
    with pytest.raises(DriverPortInuseError):
        reg.driver_factory('PCA9685 #1 CH5 out')
    reg.driver_destruct('PCA9685 #1 CH5 PWM', d)
    assert 'PCA9685 #1 CH5 out' in _free(reg, PortFunc.Bout)

    d = reg.driver_factory('PCA9685 #1 CH5 out')
    assert 'PCA9685 #1 CH5 PWM' not in _free(reg, PortFunc.Aout)
    with pytest.raises(DriverPortInuseError):
        reg.driver_factory('PCA9685 #1 CH5 PWM')
    # other channels of the chip stay available
    assert 'PCA9685 #1 CH6 PWM' in _free(reg, PortFunc.Aout)
    reg.driver_destruct('PCA9685 #1 CH5 out', d)
    assert 'PCA9685 #1 CH5 PWM' in _free(reg, PortFunc.Aout)


def test_port_conflicts_name_both_directions(reg):
    conflicts = reg.get_port_conflicts(['PWM 1', 'GPIO 19 out', 'ADC #1 in 0', 'Email #1'])
    assert conflicts['PWM 1'] == ['GPIO 19 in', 'GPIO 19 out']
    assert conflicts['GPIO 19 out'] == ['GPIO 19 in', 'PWM 1']
    # channels sharing a bus don't exclude each other
    assert not [p for p in conflicts['ADC #1 in 0'] if p.startswith('ADC')]
    assert 'Email #1' not in conflicts


def test_enabled_w1_bus_reserves_its_pin_without_a_sensor(reg, monkeypatch):
    from aquaPi.driver import DriverGPIO as gpio

    monkeypatch.setattr(gpio, 'is_raspi', lambda: True)
    monkeypatch.setattr(gpio, 'w1_gpio_pins', lambda: [4])
    ports = gpio.DriverGPIO.find_ports()
    monkeypatch.setattr(IoRegistry, '_map', {**IoRegistry._map, **ports})

    assert 'GPIO 4 in' not in _free(reg, PortFunc.Bin)
    assert 'GPIO 4 out' not in _free(reg, PortFunc.Bout)
    assert 'GPIO 17 out' in _free(reg, PortFunc.Bout)
    with pytest.raises(DriverPortInuseError):
        reg.driver_factory('GPIO 4 out')

    # a sensor on that bus can come and go, the pin stays reserved
    preview = reg.preview()
    sensor = preview._map['GPIO 17 in']._replace(deps=['GPIO 4 in', 'GPIO 4 out'])
    preview._map['DS1820 #9'] = sensor
    preview.claim('DS1820 #9')
    preview.release('DS1820 #9')
    assert not preview.is_free('GPIO 4 out')
