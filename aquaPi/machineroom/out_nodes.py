#!/usr/bin/env python3

from abc import ABC, abstractmethod
import logging
from typing import Any
from threading import (Lock, Thread)
import time

from .msg_types import (Msg, MsgData)
from .msg_bus import (BusListener, BusRole, DataRange, Setting)
from .port_driver import PortDriverMixin
from ..driver import (OutDriver, PortFunc)


log = logging.getLogger('machineroom.out_nodes')


# ========== outputs AKA Device ==========


class DeviceNode(PortDriverMixin, BusListener, ABC):
    """ Base class for OUT_ENDP such as relay, PWM, GPIO pins.
        Receives float input from listened sender.
        Binary devices should use a threashold of 50 or pythonic
        truth testing, whatever is more intuitive for each dev.
    """
    ROLE = BusRole.OUT_ENDP
    _DRIVER_BASE = OutDriver
    _PORT_CAPABILITY = 'writing data'

    def __init__(self, name: str, receives: str, port: str,
                 _cont=False):
        super().__init__(name, receives, _cont=_cont)
        self.unit: str = '%'
        self._driver: OutDriver | None = None
        self._port: str = ''
        # bypass the port setter here - it's too early for _sync_driver()
        # to run (subclass attrs like _inverted/minimum/maximum aren't set
        # yet); each subclass's own __init__ does its own initial sync
        # (switch()/set_percent()/set()) once fully constructed.
        self._apply_port(port)

    def __getstate__(self) -> dict[str, Any]:
        state = super().__getstate__()
        state["port"] = self.port
        return state

    def __str__(self) -> str:
        return f'{type(self).__name__}({self.name}/{self.port})'

    @PortDriverMixin.port.setter
    def port(self, port: str) -> None:
        self._apply_port(port)
        if self._driver:
            # a runtime port change (e.g. via /settings) attaches a driver
            # that starts in its own default state - push the node's
            # current data to it now, instead of leaving it stale until
            # the next MsgData that happens to differ from self.data.
            self._sync_driver()

    def on_fault(self) -> None:
        log.error('%s: no valid input, switching off', self.id)
        self._switch_off()

    def on_fault_end(self) -> None:
        # the data that ended the fault also sets our new state
        log.warning('%s: input is valid again', self.id)

    @abstractmethod
    def _switch_off(self) -> None:
        pass

    def _sync_driver(self) -> None:
        """ push the node's current state to a freshly (re)attached
            driver. No-op by default; overridden by subclasses that can
            re-push their state (SwitchDevice, AnalogDevice).
            SlowPwmDevice doesn't need this - its background pulse thread
            already re-reads self._driver on its own on every toggle.
        """
        pass

    def pullout(self) -> bool:
        self.port = ''
        return super().pullout()

    def get_settings(self) -> list[Setting]:
        settings = super().get_settings()
        settings.append(self._port_setting('outputPort'))
        return settings

    @classmethod
    def get_settings_schema(cls) -> list[Setting]:
        schema = super().get_settings_schema()
        schema.append(cls.get_port_schema('outputPort'))
        return schema


class SwitchDevice(DeviceNode):
    """ A binary output to a GPIO pin or relay.

        Options:
            name       - unique name of this output node in UI
            receives   - id of a single (!) input to receive data from
            port       - name of a IoRegistry port driver to drive output
            inverted   - swap the boolean interpretation for active low outputs

        Output:
            drive output with bool(input), possibly inverted
    """
    data_range = DataRange.BINARY
    _port_funcs = [PortFunc.Bout]

    def __init__(self, name: str, receives: str, port: str,
                 inverted: bool = False, _cont: bool = False):
        super().__init__(name, receives, port, _cont=_cont)
        self._inverted = inverted
        self.switch(self.data if _cont else False)
        log.verbose('%s init to %f|%r', self.name, self.data, inverted)

    def __getstate__(self) -> dict[str, Any]:
        state = super().__getstate__()
        state["inverted"] = self.inverted
        return state

    def __setstate__(self, state: dict[str, Any]) -> None:
        self.data = state['data']
        SwitchDevice.__init__(self, state['name'], state['receives'], state['port'],
                              inverted=state['inverted'], _cont=True)

    @property
    def inverted(self) -> bool:
        return self._inverted

    @inverted.setter
    def inverted(self, inverted: bool) -> None:
        self._inverted = inverted
        self.switch(self.data)

    def listen(self, msg: Msg) -> None:
        if isinstance(msg, MsgData):
            data = (msg.data > 50.)
            if self.data != data:
                self.switch(data)  # also posts
            else:
                self.post(MsgData(self.id, 100 if self.data else 0))

        super().listen(msg)

    def _sync_driver(self) -> None:
        self.switch(self.data)

    def _switch_off(self) -> None:
        self.switch(False)

    def switch(self, state: bool) -> None:
        self.data: bool = state

        log.verbose('SwitchDevice %s: turns %s', self.id, 'ON' if self.data else 'OFF')
        if self._driver:
            if not self.inverted:
                self._driver.write(self.data)
            else:
                self._driver.write(not self.data)
        self.post(MsgData(self.id, 100 if self.data else 0))

    def get_settings(self) -> list[Setting]:
        settings = super().get_settings()
        schema = {s.key: s for s in type(self).get_settings_schema()}
        settings.append(self._fill_setting(schema['inverted']))
        return settings

    @classmethod
    def get_settings_schema(cls) -> list[Setting]:
        schema = super().get_settings_schema()
        schema.append(Setting('inverted', 'inverted', False, type='checkbox'))
        return schema


class SlowPwmDevice(DeviceNode):
    """ An analog output to a binary GPIO pin or relay using slow PWM.

        Options:
            name       - unique name of this output node in UI
            receives   - id of a single (!) input to receive data from
            port       - name of a IoRegistry port driver to drive output
            inverted   - swap the boolean interpretation for active low outputs
            cycle      - optional cycle time in sec for generated PWM

        Output:
            drive output with PWM(input/100 * cycle), possibly inverted
    """
    data_range = DataRange.BINARY
    _port_funcs = [PortFunc.Bout]

    def __init__(self, name: str, receives: str, port: str,
                 inverted: bool = False, cycle: float = 60.,
                 _cont: bool = False):
        super().__init__(name, receives, port, _cont=_cont)
        self.data: float = 0.0      # off until there's input
        self.cycle = float(cycle)
        self._inverted = inverted
        self._on = False
        self._thread = None
        self._thread_stop = False
        # protects starting the pulse thread in set() below - during
        # startup, node.plugin()'s MsgHello cascades can re-enter set()
        # for this same device several times in quick succession
        self._set_lock = Lock()
        # the first input starts the pulse thread, and so the first cycle
        self._write(False)
        log.verbose('%s init to %f|%r|%r s', self.name, self.data, inverted, cycle)

    def __getstate__(self) -> dict[str, Any]:
        state = super().__getstate__()
        state["cycle"] = self.cycle
        state["inverted"] = self._inverted
        return state

    def __setstate__(self, state: dict[str, Any]) -> None:
        self.data = state['data']
        SlowPwmDevice.__init__(self, state['name'], state['receives'], state['port'],
                               inverted=state['inverted'], cycle=state['cycle'],
                               _cont=True)

    @property
    def inverted(self) -> bool:
        return self._inverted

    @inverted.setter
    def inverted(self, inverted: bool) -> None:
        self._inverted = inverted
        if self._driver:   # re-drive the current state with the new polarity
            self._driver.write(self._on if not inverted else not self._on)

    def listen(self, msg: Msg) -> None:
        if isinstance(msg, MsgData):
            log.debug('%s: ======= received %f from %s', self.id, msg.data, msg.sender)
            self.set(float(msg.data))

        super().listen(msg)

    def _switch_off(self) -> None:
        self.set(0.)

    def _write(self, state: bool) -> None:
        self._on = state
        if self._driver:
            self._driver.write(state if not self._inverted else not state)
        log.debug('%s: ======= posts %d', self.id, 100 if state else 0)
        self.post(MsgData(self.id, 100 if state else 0))

    def _pulse(self) -> None:
        """ thread body: a failure in the cycle loop (driver, bus post) is
            logged, the output switched off - the safe state for a heater -
            and the loop restarted, instead of the thread silently dying
        """
        while not self._thread_stop:
            try:
                self._pulse_cycles()
            except Exception:
                log.exception('%s: PWM pulse failed - output off, retrying', self.id)
                try:
                    self._write(False)
                except Exception:
                    log.exception('%s: could not switch the output off', self.id)
                time.sleep(1.0)

    def _pulse_cycles(self) -> None:
        """ PWM on a fixed cycle grid that never restarts. Restarting the
            cycle on every new input value (as this used to) cut any cycle
            longer than the input's update interval short after its on-phase:
            30% with a 120s cycle and a 60s sensor read interval ran the
            heater 36s of every 60s, i.e. at 60%. Within a cycle the output
            is on while the elapsed time is below the *current* value's
            on-time - a lower value ends the on-phase early (a switch-off
            never waits for the cycle to end), a higher one extends it while
            still on - and it turns on at most once per cycle.
        """
        lead_edge = time.time()
        while not self._thread_stop:
            cycle = self.cycle
            end = lead_edge + cycle
            if self.data / 100 * cycle > 0.1:
                self._write(True)
            elif self._on:
                self._write(False)
            while not self._thread_stop:
                now = time.time()
                if now >= end:
                    break
                on_until = lead_edge + self.data / 100 * cycle
                if self._on and now >= on_until and self.data < 100:
                    self._write(False)
                    continue
                target = on_until if self._on else end
                time.sleep(max(0.0, min(.1, target - now)))
            # stay on the grid; only skip ahead if we fell a whole cycle behind
            lead_edge = end if time.time() - end < cycle else time.time()

    def set(self, perc: float) -> None:
        """ takes effect within the running cycle (see _pulse), the pulse
            thread is started once and keeps running
        """
        log.verbose('SlowPwmDevice %s: sets %.1f %%  (%.3f of %f s)',
                    self.id, perc, self.cycle * perc/100, self.cycle)
        with self._set_lock:
            self.data = perc
            if not (self._thread and self._thread.is_alive()):
                self._thread_stop = False
                self._thread = Thread(name='PIDpulse', target=self._pulse, daemon=True)
                self._thread.start()

    def pullout(self) -> bool:
        # no join(): the thread notices within 0.1s, and joining here could
        # block on a bus post from that same thread
        self._thread_stop = True
        return super().pullout()

    def get_settings(self) -> list[Setting]:
        settings = super().get_settings()
        schema = {s.key: s for s in type(self).get_settings_schema()}
        settings.append(self._fill_setting(schema['cycle']))
        settings.append(self._fill_setting(schema['inverted']))
        return settings

    @classmethod
    def get_settings_schema(cls) -> list[Setting]:
        schema = super().get_settings_schema()
        schema.append(Setting('cycle', 'cycle', 60.0, type='duration', min=10, max=300, step=1))
        schema.append(Setting('inverted', 'inverted', False, type='checkbox'))
        return schema


class AnalogDevice(DeviceNode):
    """ An analog output using PWM (or DAC), 0..100% input range is
        mapped to the pysical minimum...maximum range of this node.

        Options:
            name     - unique name of this output node in UI
            receives - id of a single (!) input to receive data from
            port     - name of a IoRegistry port driver to drive output
            minimum  - minimum percentage value to avoid flicker, or reliable start (motor!)
            maximum  - upper physical percentage limit (overload, brightness, ...)
            percept  - perceptive correction using in², close to linear brightness perception

        Output:
            drive analog output with minimum...maximum, optional perceptive correction
    """
    data_range = DataRange.PERCENT
    _port_funcs = [PortFunc.Aout]

    def __init__(self, name: str, receives: str, port: str,
                 percept: bool = False, minimum: float = 0, maximum: float = 100,
                 _cont=False):
        super().__init__(name, receives, port, _cont=_cont)
        self.percept = percept
        self.minimum = min(max(0., minimum), 90.)
        self.maximum = min(max(minimum + 1., maximum), 100.)
        if _cont:
            # not set_percent(), see _sync_driver()
            self._sync_driver()
        else:
            self.set_percent(0)
        log.verbose('%s init to %r | pe %r | min %f | max %f',
                    self.name, self.data, percept, minimum, maximum)

    def __getstate__(self) -> dict[str, Any]:
        state = super().__getstate__()
        state["percept"] = self.percept
        state["minimum"] = self.minimum
        state["maximum"] = self.maximum
        return state

    def __setstate__(self, state: dict[str, Any]) -> None:
        self.data = state['data']
        AnalogDevice.__init__(self, state['name'], state['receives'],
                              state['port'], percept=state['percept'],
                              minimum=state['minimum'], maximum=state['maximum'], _cont=True)

    def listen(self, msg: Msg) -> None:
        if isinstance(msg, MsgData):
            # compare outputs: self.data is scaled, msg.data isn't
            if self.data != self._scaled(float(msg.data)):
                self.set_percent(float(msg.data))  # also posts
            else:
                self.post(MsgData(self.id, round(self.data, 4)))

        super().listen(msg)

    def _switch_off(self) -> None:
        self.set_percent(0.)

    def _scaled(self, percent: float) -> float:
        """ the output value for an input of 0..100 % """
        out_val = percent
        if out_val > 0.:
            if self.percept:
                out_val = (out_val ** 2) / (100 ** 2) * 100
                log.debug('  percept to %f %%', out_val)
            out_range = self.maximum - self.minimum
            out_val = out_val / 100 * out_range
            log.debug('  scale to %f %% [%f]', out_val, out_range)
            out_val += self.minimum
        return out_val

    def set_percent(self, percent: float) -> None:
        log.debug('%s set to %f %%', self.name, round(percent, 4))
        out_val = self._scaled(percent)
        log.debug('    finally %f %%', out_val)
        self.data = out_val

        if self._driver:
            self._driver.write(out_val)
        self.post(MsgData(self.id, round(out_val, 4)))  # to make our state known

    def _sync_driver(self) -> None:
        # NOT set_percent(self.data) - self.data already holds the fully
        # scaled/percept-corrected *output* value (see set_percent() above),
        # so re-running it through set_percent() would double-apply that
        # scaling. Push the already-computed value straight to the driver.
        if self._driver:
            self._driver.write(self.data)

    def get_settings(self) -> list[Setting]:
        settings = super().get_settings()
        schema = {s.key: s for s in type(self).get_settings_schema()}
        settings.append(self._fill_setting(schema['minimum']))
        settings.append(self._fill_setting(schema['maximum']))
        settings.append(self._fill_setting(schema['percept']))
        return settings

    @classmethod
    def get_settings_schema(cls) -> list[Setting]:
        schema = super().get_settings_schema()
        schema.append(Setting('minimum', 'minimum', 0, type='number', min=0, max=99))
        schema.append(Setting('maximum', 'maximum', 100, type='number', min=1, max=100))
        schema.append(Setting('percept', 'percept', False, type='checkbox'))
        return schema
