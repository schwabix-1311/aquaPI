""" A sensor or output whose hardware is missing keeps its place in the
    wiring, and outputs depending on invalid data switch off.
"""

import json
import time
from unittest.mock import MagicMock

import pytest

from aquaPi import db
from aquaPi.api import _validate_fields
from aquaPi.driver import DriverText
from aquaPi.driver import DriverError, IoRegistry, PortFunc, driver_config
from aquaPi.machineroom.aux_nodes import MaxAux
from aquaPi.machineroom.ctrl_nodes import MinimumCtrl, PidCtrl
from aquaPi.machineroom.in_nodes import AnalogInput
from aquaPi.machineroom.msg_bus import MsgBus, MsgData
from aquaPi.machineroom.msg_types import MsgFault
from aquaPi.machineroom.out_nodes import AnalogDevice, SlowPwmDevice, SwitchDevice

GONE = 'ADC #9 in 3'


def _ports(func, count):
    return sorted(IoRegistry.get().get_ports_by_function([func]))[:count]


def _wait_for(cond, timeout=3.0):
    end = time.monotonic() + timeout
    while not cond() and time.monotonic() < end:
        time.sleep(.02)
    assert cond()


def _set_port(db_path, node_id, port):
    conn = db.get_connection(db_path)
    try:
        with conn:
            row = conn.execute('SELECT params FROM nodes WHERE id=?', (node_id,)).fetchone()
            params = json.loads(row['params'])
            params['port'] = port
            conn.execute('UPDATE nodes SET params=? WHERE id=?', (json.dumps(params), node_id))
    finally:
        conn.close()


@pytest.fixture
def messages(monkeypatch):
    sent = []
    monkeypatch.setattr(db, '_notify_startup_failures', lambda lst: sent.extend(lst) or True)
    return sent


@pytest.fixture
def wiring(tmp_path):
    """ a saved wiring: 1 sensor for a thermostat and a PID heater, all on """
    path = str(tmp_path / 'wiring.sqlite')
    ain = _ports(PortFunc.Ain, 1)[0]
    relay, pwm = _ports(PortFunc.Bout, 2)
    bus = MsgBus()
    nodes = [AnalogInput('Wasser', ain, 25.0, '°C', interval=60),
             MinimumCtrl('Thermostat', 'wasser', 25.0, hysteresis=0),
             SwitchDevice('Relais', 'thermostat', relay),
             PidCtrl('PID', 'wasser', 25.0),
             SlowPwmDevice('Heizstab', 'pid', pwm, cycle=10)]
    for node in nodes:
        node.plugin(bus)
    bus.get_node('relais').switch(True)
    bus.get_node('pid').data = 40.0
    db.save_wiring(bus, path)
    bus.teardown()
    return path, ain


@pytest.fixture
def load(wiring):
    buses = []

    def _load():
        buses.append(db.load_wiring(wiring[0]))
        return buses[-1]
    yield _load
    for bus in buses:
        bus.teardown()


def test_missing_sensor_switches_outputs_off_and_stays_wired(wiring, load, messages):
    path, _ = wiring
    _set_port(path, 'wasser', GONE)
    bus = load()

    sensor = bus.get_node('wasser')
    assert sensor.port == GONE and sensor.alert == ('No hardware!', 'err')
    _wait_for(lambda: bus.get_node('relais').faulty and bus.get_node('heizstab').faulty)
    assert not bus.get_node('relais').data
    assert not bus.get_node('relais')._driver._val
    assert bus.get_node('heizstab').data == 0
    assert bus.get_node('relais').shown_alert == ('Sensor error!', 'err')
    assert len(messages) == 1 and 'wasser' in messages[0]


def test_nothing_is_lost_by_saving_and_the_sensor_comes_back(wiring, load, messages):
    path, ain = wiring
    _set_port(path, 'wasser', GONE)
    bus = load()
    db.save_wiring(bus, path)
    bus.teardown()

    _set_port(path, 'wasser', ain)      # hardware works again after a restart
    bus = load()
    assert len(bus.nodes) == 5
    assert bus.get_node('thermostat').receives == ['wasser']
    assert not bus.get_node('wasser').faulty and bus.get_node('wasser').alert is None
    assert not bus.get_node('heizstab').faulty
    _wait_for(lambda: bus.get_node('heizstab').data == 40.0)


def test_missing_output_is_kept_too(wiring, load, messages):
    path, _ = wiring
    _set_port(path, 'relais', 'GPIO 99 out')
    bus = load()
    assert bus.get_node('relais').port == 'GPIO 99 out'
    assert bus.get_node('relais').alert == ('No hardware!', 'err')
    assert not bus.get_node('heizstab').faulty


def test_starts_even_if_nobody_can_be_notified(wiring, load, monkeypatch, caplog):
    monkeypatch.setattr(db, '_notify_startup_failures', lambda _: False)
    _set_port(wiring[0], 'wasser', GONE)
    assert len(load().nodes) == 5
    assert 'nobody could be notified' in caplog.text


def test_a_port_picked_by_the_user_is_still_checked(wiring, load, messages):
    _set_port(wiring[0], 'wasser', GONE)
    sensor = load().get_node('wasser')
    with pytest.raises(DriverError):
        sensor.port = 'ADC #8 in 0'
    assert sensor.port == GONE and sensor.port_error and sensor.faulty


def test_faulty_node_can_get_another_port(wiring, load, messages):
    path, ain = wiring
    _set_port(path, 'wasser', GONE)
    bus = load()
    db.apply_config_diff(bus, {'updates': [{'id': 'wasser', 'fields': {'port': ain}}]},
                         _validate_fields)
    sensor = bus.get_node('wasser')
    assert sensor.port == ain and not sensor.faulty and sensor.alert is None


def test_other_changes_are_possible_while_hardware_is_missing(wiring, load, messages):
    """ the wiring editor submits all fields, incl. the unchanged port """
    path, _ = wiring
    _set_port(path, 'wasser', GONE)
    bus = load()
    db.apply_config_diff(bus, {'updates': [
        {'id': 'wasser', 'fields': {'port': GONE, 'interval': 30}}]}, _validate_fields)
    assert bus.get_node('wasser').interval == 30
    assert bus.get_node('wasser').port == GONE


def test_faulty_node_can_be_deleted(wiring, load, messages):
    path, _ = wiring
    _set_port(path, 'wasser', GONE)
    bus = load()
    db.apply_config_diff(bus, {'deletes': [n.id for n in bus.nodes]}, _validate_fields)
    assert not bus.nodes


def test_read_errors_switch_off_only_after_a_while(monkeypatch):
    sent = []
    monkeypatch.setattr(db, 'notify_all_channels',
                        lambda text, urgent: sent.append((text, urgent)))
    monkeypatch.setattr(AnalogInput, 'FAULT_AFTER', .5)
    bus = MsgBus()
    sensor = AnalogInput('S', '', 0, '°C', interval=.1)
    sensor.data = 20.0
    ctrl = MinimumCtrl('C', 's', 25.0, hysteresis=0)
    out = SwitchDevice('O', 'c', '')
    works = sensor.read
    seen = set()
    changes = bus.subscribe_changes()
    try:
        for node in (out, ctrl, sensor):
            node.plugin(bus)
        _wait_for(lambda: out.data)

        def fail():
            raise OSError('I2C')
        while not changes.empty():
            changes.get()
        monkeypatch.setattr(sensor, 'read', fail)
        time.sleep(.3)
        while not changes.empty():
            seen.add(changes.get())
        assert 's' in seen      # shown at once, not only when switching off
        assert ctrl.shown_alert == ('LOW', 'err')
        assert out.data and sensor.alert == ('Read error!', 'err')
        assert not sent
        _wait_for(lambda: not out.data)
        _wait_for(lambda: sent)
        assert ctrl.shown_alert == out.shown_alert == ('Sensor error!', 'err')
        assert sensor.shown_alert == ('Read error!', 'err')
        time.sleep(.3)
        assert len(sent) == 1 and 'keine Messwerte' in sent[0][0] and sent[0][1]

        monkeypatch.setattr(sensor, 'read', works)
        _wait_for(lambda: out.data)
        assert out.shown_alert is None and ctrl.shown_alert == ('LOW', 'err')
        _wait_for(lambda: len(sent) == 2)
        assert not sent[1][1]       # good news isn't urgent
    finally:
        bus.teardown()


def test_long_intervals_do_not_delay_switching_off(monkeypatch):
    monkeypatch.setattr(db, 'notify_all_channels', lambda text, urgent: True)
    monkeypatch.setattr(AnalogInput, 'FAULT_AFTER', .5)
    monkeypatch.setattr(AnalogInput, 'RETRY_INTERVAL', .1)
    bus = MsgBus()
    sensor = AnalogInput('S', '', 0, '°C', interval=600)
    reads = []

    def read():
        reads.append(1)
        if len(reads) < 9:
            raise OSError('I2C')
        return 20.0
    monkeypatch.setattr(sensor, 'read', read)
    try:
        sensor.plugin(bus)
        _wait_for(lambda: sensor.faulty)
        _wait_for(lambda: not sensor.faulty)
        time.sleep(.3)
        assert len(reads) == 9      # back to the normal interval
    finally:
        bus.teardown()


def test_one_faulty_input_of_several_is_enough():
    bus = MsgBus()
    aux = MaxAux('M', {'a', 'b'})
    out = AnalogDevice('O', 'm', '')
    for node in (out, aux):
        node.plugin(bus)
    bus.post(MsgData('a', 30.0))
    bus.post(MsgData('b', 60.0))
    assert out.data == 60
    bus.post(MsgFault('a'))
    assert out.data == 0
    bus.post(MsgData('b', 70.0))        # not enough
    assert out.data == 0
    bus.post(MsgData('a', 10.0))
    assert out.data == 70
    bus.teardown()


def test_time_without_data_does_not_count_for_the_pid():
    bus = MsgBus()
    pid = PidCtrl('P', 's', 25.0, p_fact=0, i_fact=1.0)
    out = AnalogDevice('O', 'p', '')
    for node in (out, pid):
        node.plugin(bus)
    pid.data = 40.0
    pid._tm_old = time.time() - 24 * 60 * 60
    bus.post(MsgFault('s'))
    assert out.data == 0
    bus.post(MsgData('s', 24.0))
    assert out.data == 40
    bus.teardown()


@pytest.mark.parametrize('urgent', [True, False])
def test_urgent_emails_have_high_priority(monkeypatch, urgent):
    smtp = MagicMock()
    monkeypatch.setattr(DriverText.smtplib, 'SMTP', smtp)
    cfg = {'server': 's', 'login': 'l', 'pwd': 'p', 'from': 'a@b.test', 'to': 'c@d.test'}
    driver = DriverText.DriverEmail(cfg, PortFunc.Tout)
    monkeypatch.setitem(driver_config, 'Email', [cfg])
    monkeypatch.setitem(driver_config, 'Telegram', [])
    monkeypatch.setattr(IoRegistry.get(), 'driver_factory', lambda port: driver)
    monkeypatch.setattr(IoRegistry.get(), 'driver_destruct', lambda port, drv: None)

    assert db.notify_all_channels('Hilfe', urgent=urgent)
    msg = smtp.return_value.__enter__.return_value.send_message.call_args[0][0]
    assert (msg['Importance'], msg['X-Priority']) == (('high', '1') if urgent else (None, None))
