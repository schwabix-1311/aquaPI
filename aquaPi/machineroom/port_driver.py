#!/usr/bin/env python3

import logging
from contextlib import contextmanager
from typing import Iterator

from .msg_bus import Setting
from ..driver import IoRegistry, PortFunc, natural_key


log = logging.getLogger('machineroom.port_driver')


_keep_missing = False


@contextmanager
def keep_nodes_with_missing_ports() -> Iterator[None]:
    """ While restoring the saved wiring, a node whose hardware is missing
        (sensor unplugged, chip not answering, ...) is kept without a driver,
        see PortDriverMixin.port_error. Elsewhere, e.g. when a user picks a
        port, a failure is still raised.
    """
    global _keep_missing  # pylint: disable=W0603
    _keep_missing = True
    try:
        yield
    finally:
        _keep_missing = False


class PortDriverMixin:
    """ Mixin for nodes that attach to an optional IoRegistry port
        driver, destructing any previous one first - the same
        attach/detach/isinstance-check/log shape independently
        reimplemented by InputNode, DeviceNode and Alert.

        A using class must declare self._driver/self._port itself
        (before first assigning self.port), set the class attributes
        _DRIVER_BASE (InDriver or OutDriver) and _PORT_CAPABILITY (a
        short description for the log message, e.g. 'reading data'),
        and may override _port_driver_opts()/_sync_driver() for
        class-specific extra factory options / post-attach side
        effects (both no-ops by default).
    """
    _DRIVER_BASE: type
    _PORT_CAPABILITY: str = 'this'
    _port_funcs: list[PortFunc] = []  # overridden by concrete subclasses
    port_error: str = ''  # why the driver of our port is missing

    @property
    def port(self) -> str:
        return self._port

    @port.setter
    def port(self, port: str) -> None:
        self._apply_port(port)
        self._sync_driver()

    def _apply_port(self, port: str) -> None:
        """ (re)connect self._driver to `port`, destructing any
            previous one. Does not run _sync_driver() - callers that
            need the port attached before their own state is fully
            set up (e.g. during __init__) can call this directly.
        """
        if self._driver:
            IoRegistry.get().driver_destruct(self._port, self._driver)
            self._driver = None
        # the wiring editor also submits an unchanged port: just try again
        retry = bool(self.port_error) and port == self._port
        driver = None
        if port:
            try:
                driver = IoRegistry.get().driver_factory(port, self._port_driver_opts())
            except Exception as ex:
                if not (_keep_missing or retry):
                    raise
                self.port_error = getattr(ex, 'msg', '') or repr(ex)
                self._fault = True
                self.alert = ('No hardware!', 'err')
                self._port = port
                return
        if self.port_error:
            self.port_error = ''
            self._fault = False
            self.alert = None
        if port:
            if isinstance(driver, self._DRIVER_BASE):
                self._driver = driver
            else:
                log.error('Port %s does not support %s. %s will be ignored.',
                          port, self._PORT_CAPABILITY, self.name)
        self._port = port

    def _port_driver_opts(self):
        return None

    def _sync_driver(self) -> None:
        """ push/pull the node's state to/from a freshly (re)attached
            driver. No-op by default.
        """

    @classmethod
    def get_port_schema(cls, label: str, required: bool = True) -> Setting:
        """ static counterpart to _port_setting() below - the free-ports
            query only needs _port_funcs (a class attribute), so this works
            without any instance, for the /config create form. Tolerates
            IoRegistry not being initialized yet (e.g. get_node_type_schema()
            called outside a running app, such as some test setups) by
            falling back to an empty options list.

            required=True (the default) marks an unset port as something
            apply_config_diff's whole-draft save gate must reject - a
            real sensor/actuator with no port is silently inert. Alert
            passes required=False: its escalation channel is genuinely
            optional (a dashboard-only alert with no channel still
            works), unlike InputNode/DeviceNode's port.
        """
        try:
            reg = IoRegistry.get()
            free = reg.get_ports_by_function(cls._port_funcs, in_use=False)
            used = reg.get_ports_by_function(cls._port_funcs, in_use=True)
            conflicts = reg.get_port_conflicts([*free, *used])
        except Exception:
            free, used, conflicts = [], [], {}
        return Setting('port', label, '', type='select',
                       options=sorted(free, key=natural_key),
                       all_ports=sorted(set(free) | set(used), key=natural_key),
                       port_conflicts=conflicts,
                       required=required)

    def _port_setting(self, label: str) -> Setting:
        """ the 'port' Setting entry shared by InputNode/DeviceNode's
            get_settings() - offers every currently-free port of this
            node's function(s), plus its own current port if it holds one
        """
        schema = type(self).get_port_schema(label)
        options = schema.options
        if self.port and self.port not in options:
            options = sorted(options + [self.port], key=natural_key)
        return schema.with_value(self.port, options=options)
