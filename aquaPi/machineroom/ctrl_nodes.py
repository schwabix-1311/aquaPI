#!/usr/bin/env python3

from abc import ABC
import logging
from typing import Any, Callable
import operator
from time import (time, sleep)
import math
import random
from datetime import timedelta
from threading import RLock, Thread

from .msg_bus import (Msg, MsgData)
from .msg_bus import (BusListener, BusRole, DataRange, HeartbeatMixin, MsgBus, Setting)


log = logging.getLogger('machineroom.ctrl_nodes')


def get_unit_limits(unit: str) -> dict:
    if ('°C') in unit:
        return {'min': 15, 'max': 35, 'step': 0.1}
    elif ('°F') in unit:
        return {'min': 59, 'max': 95, 'step': 0.2}
    elif ('pH') in unit:
        return {'min': 5.0, 'max': 9.0, 'step': 0.05}
    elif ('%') in unit:
        return {'min': 0, 'max': 100, 'step': 1}
    return {}


# ========== controllers ==========


class ControllerNode(BusListener, ABC):
    """ The base class of all controllers, i.e. nodes that connect
        1 input to output(s).
        The required core of each controller chain.
    """
    ROLE = BusRole.CTRL
    data_range = DataRange.BINARY

    def __init__(self, name: str, receives: str, _cont: bool = False):
        super().__init__(name, receives, _cont=_cont)
        self.data: float = 0.0
        self.unit: str = '%'

    def _ensure_rcv_unit(self) -> None:
        if not self.rcv_unit:
            for rcv in self.get_receives():
                self.rcv_unit = rcv.unit
                break

    def __getstate__(self) -> dict[str, Any]:
        self._ensure_rcv_unit()
        state = super().__getstate__()
        state["rcv_unit"] = self.rcv_unit
        return state

    def get_settings(self) -> list[Setting]:
        self._ensure_rcv_unit()
        return super().get_settings()


class ThresholdCtrl(ControllerNode):
    """ A controler switching when passing a threshold
    """
    def __init__(self, name: str, receives: str,
                 setpoint: float, hysteresis: float,
                 cmp_on: Callable[[float, float], bool],
                 cmp_off: Callable[[float, float], bool],
                 direction: str,
                 _cont: bool = False):
        super().__init__(name, receives, _cont=_cont)
        self.setpoint: float = setpoint
        self.hysteresis: float = hysteresis
        self._cmp_on = cmp_on
        self._cmp_off = cmp_off
        self._dir = direction
        self.alert: tuple[str, str] | None = None

    def __getstate__(self) -> dict[str, Any]:
        state = super().__getstate__()
        state["setpoint"] = self.setpoint
        state["hysteresis"] = self.hysteresis
        state["alert"] = self.alert
        return state

    def _threshold_on(self) -> float:
        raise NotImplementedError

    def _threshold_off(self) -> float:
        raise NotImplementedError

    def listen(self, msg: Msg) -> None:
        if isinstance(msg, MsgData):
            val = float(msg.data)
            new_val = self.data
            if self._cmp_on(val, self._threshold_on()):
                new_val = 100.0
            elif self._cmp_off(val, self._threshold_off()):
                new_val = 0.0

            log.debug('%s: %.2f -> %.2f', type(self).__name__, self.data, new_val)
            self.data = new_val

            if self._cmp_on(val, self._threshold_on() * 0.95):
                self.alert = (self._dir, 'err')
                log.info('%s %s: output %f - alert %r',
                         type(self).__name__, self.id, self.data, self.alert)
            else:
                self.alert = ('*', 'act')  if self.data else None
                log.info('%s %s: output %f',
                         type(self).__name__, self.id, self.data)

            self.post(MsgData(self.id, self.data))

        super().listen(msg)

    def get_settings(self) -> list[Setting]:
        settings = super().get_settings()
        schema = {s.key: s for s in type(self).get_settings_schema()}
        # min/max/step depend on self.rcv_unit, only known once wired -
        # can't be part of the static schema, see get_unit_limits() above.
        settings.append(schema['setpoint'].with_value(self.setpoint,
                        label_params={'unit': self.rcv_unit},
                        **get_unit_limits(self.rcv_unit)))
        settings.append(schema['hysteresis'].with_value(self.hysteresis,
                        label_params={'unit': self.rcv_unit}))
        return settings

    @classmethod
    def get_settings_schema(cls) -> list[Setting]:
        schema = super().get_settings_schema()
        schema.append(Setting('setpoint', 'setpoint', type='number', required=True))
        schema.append(Setting('hysteresis', 'hysteresis', 0.0,
                              type='number', min=0, max=5, step=0.01))
        return schema


class MinimumCtrl(ThresholdCtrl):
    """ A controller keeping a minimum threshold.
        Should usually drive an output changing the input in the appropriate
        direction.

        Options:
            name       - unique name of this controller node in UI
            receives   - id of a single (!) input to receive measurements from
            setpoint   - the minimum measurement to maintain
            hysteresis - a tolerance, to reduce switch frequency

        Output:
            posts a single
              100 when input < (thr. - hyst./2),
              0 when input >= (thr. + hyst./2)
    """
    def __init__(self, name: str, receives: str,
                 setpoint: float, hysteresis: float = 0,
                 _cont: bool = False):
        super().__init__(name, receives,
                         setpoint, hysteresis,
                         cmp_on=operator.lt, cmp_off=operator.ge,
                         direction='LOW',
                         _cont=_cont)

    def __setstate__(self, state: dict[str, Any]) -> None:
        self.data = state['data']
        MinimumCtrl.__init__(self, state['name'], state['receives'],
                             state['setpoint'], hysteresis=state['hysteresis'],
                             _cont=True)
        self.alert = state['alert']

    def _threshold_on(self) -> float:
        return self.setpoint - self.hysteresis / 2

    def _threshold_off(self) -> float:
        return self.setpoint + self.hysteresis / 2


class MaximumCtrl(ThresholdCtrl):
    """ A controller keeping a maximum threshold.
        Should usually drive an output changing the input in the appropriate
        direction.

        Options:
            name       - unique name of this controller node in UI
            receives   - id of a single (!) input to receive measurements from
            setpoint   - the maximum measurement to maintain
            hysteresis - a tolerance, to reduce switch frequency

        Output:
            posts a single
              100 when input > (thr. + hyst./2),
              0 when input <= (thr. - hyst./2)
    """
    def __init__(self, name: str, receives: str,
                 setpoint: float, hysteresis: float = 0,
                 _cont: bool = False):
        super().__init__(name, receives,
                         setpoint, hysteresis,
                         cmp_on=operator.gt, cmp_off=operator.le,
                         direction='HIGH',
                         _cont=_cont)

    def __setstate__(self, state: dict[str, Any]) -> None:
        self.data = state['data']
        MaximumCtrl.__init__(self, state['name'], state['receives'],
                             state['setpoint'], hysteresis=state['hysteresis'],
                             _cont=True)
        self.alert = state['alert']

    def _threshold_on(self) -> float:
        return self.setpoint + self.hysteresis / 2

    def _threshold_off(self) -> float:
        return self.setpoint - self.hysteresis / 2


class PidCtrl(ControllerNode):
    """ A PID controller

        Options:
            name       - unique name of this controller node in UI
            receives   - id of a single (!) input to receive measurements from
            setpoint   - the target value
            p_fact/i_fact,d_fact - the PID factors, may be negative

        Output:
            posts percentage vakues (analog)
    """
    data_range = DataRange.PERCENT

    def __init__(self, name: str, receives: str, setpoint: float,
                 p_fact: float = 100.0, i_fact: float = 0.05, d_fact: float = 0.,
                 _cont: bool = False):
        super().__init__(name, receives, _cont=_cont)
        self.setpoint: float = setpoint
        self.p_fact: float = p_fact
        self.i_fact: float = i_fact
        self.d_fact: float = d_fact
        self._err_sum: float = 0
        self._err_old: float = 0
        self._tm_old: float = 0
        self._resume_output: float | None = None
        self.data: float = 50.

    def __getstate__(self) -> dict[str, Any]:
        state = super().__getstate__()
        state["setpoint"] = self.setpoint
        state["p_fact"] = self.p_fact
        state["i_fact"] = self.i_fact
        state["d_fact"] = self.d_fact
        return state

    def __setstate__(self, state: dict[str, Any]) -> None:
        log.debug('__SETstate__ %r', state)
        PidCtrl.__init__(self, state['name'], state['receives'], state['setpoint'],
                         p_fact=state['p_fact'], i_fact=state['i_fact'], d_fact=state['d_fact'],
                         _cont=True)
        # bumpless restart: the integral isn't persisted, and restarting
        # it at 0 would put the output back at the neutral 50% - for a
        # heater that holds at ~20% that means hours of overtemperature
        # until the integral has unwound again. Instead, the first
        # measurement seeds the integral so the output continues at the
        # persisted value.
        self.data = min(max(0., float(state['data'])), 100.)
        self._resume_output = self.data

    def on_fault(self) -> None:
        # continue like after a restart, else the time without data would
        # count as one huge integration step
        self._tm_old = 0
        self._resume_output = self.data

    def listen(self, msg: Msg) -> None:
        if isinstance(msg, MsgData):
            log.debug('PID got %s', msg)
            now = time()
            ta = now - self._tm_old
            err = float(msg.data) - self.setpoint
            if self._tm_old >= 1.:
                # time-weighted accumulation (~ integral of err over time,
                # i.e. Riemann sum err*dt), NOT scaled again by the
                # current tick's ta afterward - the previous code did
                # both (unweighted accumulation, then multiplied the
                # whole sum by only the latest ta), which made i_dev
                # swing by however much tick timing happened to jitter
                # (observed live: ~12x between a 25s and a 301s tick),
                # independent of the actual physical error trend
                #
                # conditional integration (clamping anti-windup): while
                # output is already pinned at a bound AND the current
                # error still pushes the same direction, don't accumulate
                # - a plain post-hoc '_err_sum /= 2' once saturated causes
                # a discontinuous jump in i_dev; freezing accumulation up
                # front avoids ever winding up in the first place, so
                # there's nothing to unwind, and no decay constant to tune
                saturated_high = self.data >= 100. and err < 0
                saturated_low = self.data <= 0. and err > 0
                if not (saturated_high or saturated_low):
                    self._err_sum += err * ta
                # p_fact is the direct %-output-per-unit-error gain
                # (p_fact=1 -> 1 percentage point of output per degree
                # of error), unlike i_fact/d_fact below which keep their
                # pre-existing (undocumented) *100 scale - dividing here
                # cancels the val*100 further down, so only p_fact's
                # units change, not i_dev/d_dev's.
                p_dev = self.p_fact * err / 100.
                i_dev = self.i_fact * self._err_sum / 100
                d_dev = self.d_fact / ta * (err - self._err_old)
                val = p_dev + i_dev + d_dev

                log.verbose('PID err %f, e-sum %f | P %+.1f%% / I %+.1f%% / D %+.1f %%, ',
                            err, self._err_sum,
                            100 * p_dev, 100 * i_dev, 100 * d_dev)
                self.data = min(max(0., 50. - val*100.), 100.)
                log.info('PID -> %f (%+.1f)', self.data, -val * 100)
                self.post(MsgData(self.id, round(self.data, 4)))
            elif self._resume_output is not None and self.i_fact:
                # solve 50 - p*err - i*err_sum == resume_output for err_sum
                self._err_sum = (50. - self._resume_output - self.p_fact * err) / self.i_fact
            if self._resume_output is not None:
                # outputs are off until we post something
                self._resume_output = None
                self.post(MsgData(self.id, round(self.data, 4)))
            self._err_old = err
            self._tm_old = now

        super().listen(msg)

    def get_settings(self) -> list[Setting]:
        settings = super().get_settings()
        schema = {s.key: s for s in type(self).get_settings_schema()}
        settings.append(schema['setpoint'].with_value(self.setpoint,
                        label_params={'unit': self.rcv_unit}))
        settings.append(self._fill_setting(schema['p_fact']).with_value(
                        self.p_fact, label_params={'unit': self.rcv_unit}))
        settings.append(self._fill_setting(schema['i_fact']))
        settings.append(self._fill_setting(schema['d_fact']))
        return settings

    @classmethod
    def get_settings_schema(cls) -> list[Setting]:
        schema = super().get_settings_schema()
        schema.append(Setting('setpoint', 'setpoint', type='number', step=0.1, required=True))
        schema.append(Setting('p_fact', 'pFact', 100.0, type='number',
                              min=-1000, max=1000, step=0.1))
        schema.append(Setting('i_fact', 'iFact', 0.05, type='number', min=-10, max=10, step=0.01))
        schema.append(Setting('d_fact', 'dFact', 0.0, type='number', min=-10, max=10, step=0.1))
        return schema


class FadeCtrl(HeartbeatMixin, ControllerNode):
    """ Single channel linear fading controller, usable for light (dusk/dawn).
        A change of input value will start a ramp from current to new
        percentage. The duration of this ramp is deltaPerc / 100 * fade_time.
        Durations for fade-in and fade-out can be different and may be 0 for
        hard switches.
        The ramp steps by 0.1%, or more to keep step duration >= 100 ms.

        Options:
            name       - unique name of this controller node in UI
            receives   - id of a single (!) input to receive measurements from
            fade_time  - time span in secs to transition to the target state
            fade_out   - optional time span in secs to transition to off
                         defaults to fade_time

        Output:
            float - posts series of percentages after input state change
    """
    data_range = DataRange.PERCENT

    def __init__(self, name: str, receives: str,
                 fade_time: int | timedelta = 0,
                 fade_out: int | timedelta | None = 0, _cont: bool = False):
        super().__init__(name, receives, _cont=_cont)
        if isinstance(fade_time, timedelta):
            self.fade_time: int = int(fade_time.total_seconds())
        else:
            self.fade_time = fade_time

        if fade_out is None:
            self.fade_out: int = self.fade_time
        else:
            if isinstance(fade_out, timedelta):
                self.fade_out = int(fade_out.total_seconds())
            else:
                self.fade_out = fade_out
        self._fader_thread: Thread | None = None
        self._fader_stop: bool = False
        # serializes the join-old/create-and-start-new sequence in
        # listen() below against itself - without it, two concurrent
        # listen() calls (e.g. during load_wiring()'s replay cascade) can
        # both read _fader_thread as the same not-yet-started Thread and
        # one of them .join()s it before the other's .start() ran
        # ("cannot join thread before it is started"). Never held across
        # anything that can block on the fader thread itself making
        # progress - _fader() below doesn't need this lock at all, so
        # .join()ing it while holding this is safe. RLock (not Lock): the
        # block also calls self.post(), which - if it ever cascaded back
        # into this same node's listen() on the same thread - must not
        # deadlock on its own lock.
        self._fader_lock = RLock()
        if not _cont:
            self.data = 0.0
        self.target: float = self.data

    def __getstate__(self) -> dict[str, Any]:
        state = super().__getstate__()
        state["fade_time"] = self.fade_time
        state["fade_out"] = self.fade_out
        return state

    def __setstate__(self, state: dict[str, Any]) -> None:
        self.data = state['data']
        FadeCtrl.__init__(self, state['name'], state['receives'],
                          fade_time=state['fade_time'], fade_out=state['fade_out'],
                          _cont=True)

    def plugin(self, bus: MsgBus) -> None:
        super().plugin(bus)
        self._start_heartbeat()

    def pullout(self) -> bool:
        self._stop_heartbeat()
        return super().pullout()

    def listen(self, msg: Msg) -> None:
        if isinstance(msg, MsgData):
            log.verbose('FadeCtrl: got %f', msg.data)
            self.target = float(msg.data)
            if self.data != self.target:
                with self._fader_lock:
                    if self._fader_thread:
                        self._fader_stop = True
                        self._fader_thread.join()
                        self.post(MsgData(self.id, round(self.data, 4)))  # start of new ramp

                    # fade_time or fade_out can be 0 -> switch to target
                    if (self.data < self.target and not self.fade_time) \
                            or (self.data > self.target and not self.fade_out):
                        self.data = self.target
                        log.info('FadeCtrl %s: output %f', self.id, self.data)
                        self.post(MsgData(self.id, self.data))
                    else:
                        log.debug('_fader %f -> %f', self.data, self.target)
                        self._fader_thread = Thread(name=self.id, target=self._fader, daemon=True)
                        self._fader_thread.start()

        super().listen(msg)

    def _fader(self):
        """ This fader uses constant steps of 0.1% unless this would be >10 steps/sec
        """
        f_time = self.fade_time  if self.data < self.target else self.fade_out
        delta_d = self.target - self.data      # total change
        delta_t = abs(delta_d) / 100 * f_time  # total time for this change
        step_t = max(delta_t / 1000, 0.1)      # try 1000 steps, at most 10 steps per sec
        step_d = delta_d * step_t / delta_t
        log.info('FadeCtrl %s: fading in %f s from %f -> %f, change by %f every %f s',
                 self.id, delta_t, self.data, self.target, step_d, step_t)

        next_t = time() + step_t
        while abs(self.target - self.data) > abs(step_d):
            self.data += step_d
            log.debug('_fader %f ...', self.data)

            self.alert = ('\u2197'  if self.target > self.data else '\u2198', 'act')
            self.post(MsgData(self.id, round(self.data, 4)))
            sleep(max(0, next_t - time()))
            next_t += step_t
            if self._fader_stop:
                log.info('FadeCtrl %s: fader stopped', self.id)
                break
        else:
            if self.data != self.target:
                self.data = self.target
                self.post(MsgData(self.id, self.data))  # end of ramp
            self.alert = None
            log.info('FadeCtrl %s: fader DONE', self.id)

        self._fader_thread = None
        self._fader_stop = False

    def get_settings(self) -> list[Setting]:
        settings = super().get_settings()
        schema = {s.key: s for s in type(self).get_settings_schema()}
        settings.append(self._fill_setting(schema['fade_time']))
        settings.append(self._fill_setting(schema['fade_out']))
        return settings

    @classmethod
    def get_settings_schema(cls) -> list[Setting]:
        schema = super().get_settings_schema()
        schema.append(Setting('fade_time', 'fadeIn', 0, type='duration', min=0))
        schema.append(Setting('fade_out', 'fadeOut', 0, type='duration', min=0))
        return schema


class Cloud(object):
    """ Represents a single cloud
    """
    def __init__(self, cloudiness: int):
        self.born: float = time()
        if cloudiness & 1:  # odd weather types have shorter darker clouds
            self.duration: int = random.randint(1, 60 * 60)
            self.darkness: int = random.randint(1, 20)
        else:
            self.duration = random.randint(1, 8 * 60 * 60)
            self.darkness = random.randint(1, 8)

    def current_shadow(self) -> float:
        return self.halfsine(time() - self.born, self.duration, self.darkness)

    @staticmethod
    def halfsine(elapsed_t, wave_t, max_p):
        """ calculate value of a sine half-wave of amplitude max_p
            and duration wave_t at position elapsed_t

            For a more realistic transition from dark night to daylight and
            back, https://de.wikipedia.org/wiki/Sonnenaufgang offers a quite
            simple formula "Zeitabhängigkeit der Helligkeit".
            The formula is E = 80*POWER(1,15; (t [min])), aproximating
            -60 ... +30 min of sun rise for Germany.
            This does not work well with our Scheduler trigger, as at
            "sun rise" time the brightness is not 0.
            A trigger 60min before sunrise would be unexpected. Should we
            ignore this effect for sunrise, but implement it for sunset??
            t	E           1.15^t
           (-70	0,0045      0,0001)
            -60	0,0182      0,0002
            -50	0,0738      0,0009
            -40	0,2987      0,0037
            -30	1,2082      0,0151
            -20	4,8880      0,0611
            -10	19,7748     0,2472
            0	80,0000     1,0000 (sun rise!)
            10	323,6446	4,0456
            20	1309,3230	16,3665
            30	5296,9418	66,2118
           (40	21429,0837	267,8635)
            And how is this related to max brightness?
        """
        t = elapsed_t / wave_t * math.pi
        return math.sin(t) * max_p


class SunCtrl(HeartbeatMixin, ControllerNode):
    """ A single channel light controller, simulating ascend/descend
        aproximated by a sine wave (xscend).
        Any input change starts a new cycle; an ongoing cycle is aborted.
        Unlike FadeCtrl, SunCtrl starts ascend with darkness.
        As soon as a target level (>0) is reached the random cloud simulation
        will start. An input of 0 will stop this and trigger a descend.
        The ramp steps by >=0.1% to keep step duration >= 100 ms.

        Options:
            name     - unique name of this controller node in UI
            receives - id of a single (!) input to receive measurements from
            xscend   - duration of each of ascend and descend, [h]

        Output:
            float - posts series of percentages after input state change
    """
    data_range = DataRange.PERCENT

    def __init__(self, name: str, receives: str,
                 xscend: float = 1, _cont: bool = False):
        super().__init__(name, receives, _cont=_cont)
        self.xscend = xscend
        if isinstance(xscend, timedelta):
            self.xscend = xscend.total_seconds() / 60 / 60
        self._fader_thread: Thread | None = None
        self._fader_stop: bool = False
        # see FadeCtrl._fader_lock's comment - same reasoning, same fix
        self._fader_lock = RLock()
        self._high: float = 0.0
        self.clouds: list[Cloud] = []
        self.cloudiness: int = 0

        if not _cont:
            self.data = 0.0
        self.target: float = self.data

    def __getstate__(self) -> dict[str, Any]:
        state = super().__getstate__()
        state["xscend"] = self.xscend
        state["cloudiness"] = self.cloudiness
        return state

    def __setstate__(self, state: dict[str, Any]) -> None:
        self.data = state['data']
        SunCtrl.__init__(self, state['name'], state['receives'],
                         xscend=state['xscend'],
                         _cont=True)

    def plugin(self, bus: MsgBus) -> None:
        super().plugin(bus)
        self._start_heartbeat()

    def pullout(self) -> bool:
        self._stop_heartbeat()
        return super().pullout()

    def listen(self, msg: Msg) -> None:
        if isinstance(msg, MsgData):
            log.verbose('SunCtrl: got %f', msg.data)
            with self._fader_lock:
                if self._fader_thread:
                    self._fader_stop = True
                    self._fader_thread.join()
                self.target = float(msg.data)
                if self.target:
                    self._high = self.target
                    self.cloudiness = int(random.random() * 7.5)
                    log.info('SunCtrl: cloudiness %d', self.cloudiness)

                if self.target != self.data:
                    log.debug('_fader %f -> %f', self.data, self.target)
                    self._fader_thread = Thread(name=self.id, target=self._fader, daemon=True)
                    self._fader_thread.start()

        super().listen(msg)

    def _make_next_step(self, phase: str, new_data: float) -> None:
        if abs(new_data - self.data) >= 0.1:
            self.data = new_data
            log.verbose('SunCtrl %s: %s %f%%', self.id, phase, self.data)
            self.post(MsgData(self.id, self.data))
        sleep(max(1, new_data/30))  # shorten steps for low values

    def _calculate_clouds(self) -> float:
        if random.random() < 0.002 and len(self.clouds) < self.cloudiness:
            cloud = Cloud(self.cloudiness)
            self.clouds.append(cloud)
            log.info('SunCtrl %s: new cloud (%dmin | %d%%)',
                     self.id, cloud.duration/60, cloud.darkness)

        shadow = 0.0
        for i, cloud in enumerate(self.clouds.copy()):
            if cloud.born + cloud.duration < time():
                self.clouds.remove(cloud)
            else:
                sh = cloud.current_shadow()
                log.debug('SunCtrl %s: cloud %d = %f%%', self.id, i, sh)
                shadow = min(shadow + sh, 80)
        shadow = (100.0 - shadow) / 100
        log.debug('SunCtrl %s: cloud factor %f', self.id, shadow)
        return shadow

    def _fader(self) -> None:
        """ This fader updates every second in low range, less often >30%
            Changes are delayed until <0.1%
        """
        xscend = self.xscend * 60 * 60
        start = now = time()
        if self.target:
            self.alert = ('\u2197', 'act')  # north east arrow
            self.data = 0  # sart of ascend
            self.post(MsgData(self.id, self.data))
            while now - start < xscend and not self._fader_stop:
                shadow = self._calculate_clouds()
                new_data = Cloud.halfsine(now - start, xscend * 2, self._high) * shadow
                self._make_next_step('ascend', new_data)
                now = time()

            # loop with clouds until fader_stop
            while not self._fader_stop:
                shadow = self._calculate_clouds()
                self.alert = ('\u219d', 'act') if shadow else None  # rightwards wave arrow
                new_data = self._high * shadow
                self._make_next_step('cloudy', new_data)
                now = time()
        else:
            self.alert = ('\u2198', 'act')  # south east arrow
            while now - start < xscend and not self._fader_stop:
                shadow = self._calculate_clouds()
                new_data = Cloud.halfsine(now - start + xscend, xscend * 2, self._high) * shadow
                self._make_next_step('descend', new_data)
                now = time()
            self.data = 0  # end of descend

        log.info('SunCtrl %s: fader %s', self.id, 'DONE' if not self._fader_stop else 'stopped')
        self.post(MsgData(self.id, self.data))
        self.alert = None
        self._fader_thread = None
        self._fader_stop = False

    def get_settings(self) -> list[Setting]:
        settings = super().get_settings()
        schema = {s.key: s for s in type(self).get_settings_schema()}
        settings.append(self._fill_setting(schema['xscend']))
        return settings

    @classmethod
    def get_settings_schema(cls) -> list[Setting]:
        schema = super().get_settings_schema()
        schema.append(Setting('xscend', 'ascendDescend', 1.0 * 3600, type='duration',
                              min=0.1*3600, max=5*3600, step=0.1*3600, factor=3600))
        return schema
