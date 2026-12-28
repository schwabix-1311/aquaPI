#!/usr/bin/env python3

import logging
from os import access, path, W_OK
from time import monotonic, sleep

try:
    from RPi.GPIO import gpio_function  # type: ignore[import-untyped]
except (RuntimeError, ModuleNotFoundError):
    # make lint happy with minimal non-funct facade
    def gpio_function(_: int):
        return 0

from .base import (OutDriver, DriverError, IoPort, PortFunc, PinFunc, is_raspi, gpio_deps)


log = logging.getLogger('driver.DriverPWM')


# ========== PWM ==========


class DriverPWM(OutDriver):
    """ one PWM channel, hardware PWM
    """

    _BUS = 'PWM'
    PWMCHIP = '/sys/class/pwm/pwmchip0'
    PERIOD_NS = 3333333     # 300 Hz
    READY_TIMEOUT = 15.0    # [s] generous, a Pi Zero is very busy during boot

    @staticmethod
    def find_ports() -> dict[str, IoPort]:
        io_ports = {}
        if is_raspi():
            log.info('Scanning PWM ports ...')
            cnt = 0
            for pin in range(28):
                try:
                    func = PinFunc(gpio_function(pin))
                except ValueError:
                    log.debug('Unknown function on pin %d = %d', pin, gpio_function(pin))
                    continue
                if func == PinFunc.PWM:
                    io_ports[f'PWM {cnt}'] = IoPort(PortFunc.Aout, DriverPWM,
                                                    {'pin': pin, 'channel': cnt},
                                                    gpio_deps(pin))
                    cnt += 1
        else:
            log.info('Faking PWM ports ...')
            io_ports = {
                f'PWM {ch}': IoPort(PortFunc.Aout, DriverPWM,
                                    {'pin': pin, 'channel': ch, 'fake': True},
                                    gpio_deps(pin))
                for ch, pin in enumerate((18, 19))
            }
        return io_ports

    def __init__(self, cfg: dict[str, str], func: PortFunc):
        super().__init__(cfg, func)
        self._channel: int = int(cfg['channel'])
        self._pin: int = int(cfg['pin'])
        self._ready: bool = False

        if self._fake:
            self.name = self._mark_fake(f'PWM {self._channel} @ pin {self._pin}')
        else:
            self.name = f'PWM {self._channel} @ sysfs'
            self._pwmchannel: str = path.join(self.PWMCHIP, f'pwm{self._channel}')

            if not path.exists(self._pwmchannel):
                log.debug('Creating sysfs PWM channel %d ...', self._channel)
                export = path.join(self.PWMCHIP, 'export')
                self._wait_writable([export])
                self._sysfs_write(export, self._channel)
            # also needed if the channel exists already: a previous process
            # may have exported it just before it ended
            self._wait_writable([path.join(self._pwmchannel, attr)
                                 for attr in ('period', 'duty_cycle', 'enable')])

            self._sysfs_write(path.join(self._pwmchannel, 'period'), self.PERIOD_NS)
            self._sysfs_write(path.join(self._pwmchannel, 'enable'), 0)
            self._ready = True

        self.write(0)

    @classmethod
    def _wait_writable(cls, files: list[str]) -> None:
        """ The kernel creates sysfs PWM files writable for root only. A udev
            rule then hands them to group gpio, from a shell script running
            asynchronously - during boot this can take seconds.
        """
        start = monotonic()
        while pending := [f for f in files if not access(f, W_OK)]:
            if monotonic() - start > cls.READY_TIMEOUT:
                raise DriverError(f'sysfs PWM not writable after {cls.READY_TIMEOUT:.0f} s: '
                                  + ', '.join(pending))
            sleep(.05)
        log.debug('sysfs PWM files ready after %.2f s', monotonic() - start)

    @staticmethod
    def _sysfs_write(file: str, value: int) -> None:
        with open(file, 'wt', encoding='ascii') as f:
            f.write(str(value))

    def _do_close(self) -> None:
        # _ready: nothing to switch off if __init__ failed halfway
        if not self._fake and self._ready:
            self._sysfs_write(path.join(self._pwmchannel, 'enable'), 0)
            log.debug('Disabled sysfs PWM channel %d', self._channel)

    def write(self, value: float) -> None:
        log.verbose('%s -> %f', self.name, float(value))
        if not self._fake:
            if not path.exists(self._pwmchannel):
                log.error('sysfs PWM channel %d vanished, skipping write', self._channel)
                return
            self._sysfs_write(path.join(self._pwmchannel, 'duty_cycle'),
                              int(value / 100.0 * self.PERIOD_NS))
            self._sysfs_write(path.join(self._pwmchannel, 'enable'), 1 if value > 0 else 0)
        self._val = float(value)
