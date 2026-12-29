#!/usr/bin/env python3

from abc import (ABC, abstractmethod)
import logging
from dataclasses import dataclass, replace as dataclass_replace
from queue import Queue, Empty
from enum import (Enum, Flag, auto)
from typing import (Iterable, Any)
from threading import (Event, Lock, RLock, Thread)

from .msg_types import (Msg, MsgInfra, MsgHello, MsgData, MsgFault, MsgBye)


log = logging.getLogger('machineroom.msg_bus')


class BusRole(Flag):
    IN_ENDP = auto()  # data sources: sensor, switch, schedule
    OUT_ENDP = auto()  # output: relays, logs, mails
    CTRL = auto()  # the core of a controller: process IN -> OUT
    AUX = auto()  # helper func: 2:1/n:1, e.g. avg, delay
    HISTORY = auto()  # nodes recording the output of other nodes
    ALERTS = auto()  # nodes processing alert conditions
    UNDEF = 0


class DataRange(Enum):
    UNDEF = 0
    ANALOG = auto()   # float, any range, typically input sensors
    BINARY = auto()   # hard on=100 / off=0
    PERCENT = auto()  # normalized 0..100%, the bulk of data
    PERC_3 = auto()   # tupel of 3 percentages, e.g. RGB light
    STRING = auto()   # string , e.g. alert text


#############################


@dataclass
class Setting:
    """ One entry returned by BusNode.get_settings(), describing a single
        operational property for the /settings UI: its current value, and,
        for editable ones, enough metadata (type/min/max/step) to render
        and validate an input widget without any further parsing.
    """
    key: str | None       # None = read-only
    label: str             # i18n key into pages.settings.fields.<label>, not raw text
    # None for a schema-only entry (get_settings_schema(), no instance yet) -
    # if such an entry does carry a value, it's a suggested default for the
    # /config create form, not a claim about any real node's current state.
    # get_settings() always overwrites this with the real value.
    value: Any = None
    # 'number' | 'checkbox' | 'text' | 'select' | 'multiselect' | 'duration'
    # | 'time' | 'record-list'
    type: str = 'text'
    min: float | None = None
    max: float | None = None
    step: float | None = None
    options: list[str] | None = None   # choices for 'select' / 'multiselect'
    optional: bool = False             # True = value may be left empty/unset
    # True = must end up with a non-empty value. Two consumers: (1) the
    # /config create flow (api.py's _validate_fields) rejects a create
    # that omits this key entirely and has no usable schema default -
    # only meaningful on a get_settings_schema() entry there. (2) a
    # field can also be required with an empty-string/list *sentinel*
    # default rather than no default at all (e.g. 'port': '' - a
    # get_port_schema() entry) - (1) never catches that (a default
    # value, even the sentinel, always wins over the required check),
    # so apply_config_diff's whole-draft save gate independently walks
    # every resulting node's *effective* final value for each required
    # field, regardless of how it got there (untouched, updated,
    # freshly created), and rejects the save if still empty.
    required: bool = False
    # True = only meaningful as a constructor argument at node creation,
    # never re-read afterward (get_settings() never includes it - see
    # e.g. UiSwitchInput.initval). /config's create dialog should still
    # collect it, but editing an existing node's copy is a silent no-op,
    # so the dialog should not offer it there.
    creation_only: bool = False
    # True = only ever meant to be edited one field at a time, committed
    # immediately (the real /settings page's own per-field PUT, or a
    # Dashboard widget - see e.g. UiSwitchInput.value) - never through
    # /config's create/edit dialog, which stages a whole node's fields
    # together and only commits them on a later, unrelated "Save
    # changes": for a field that's also independently live-editable
    # elsewhere, that staging can silently revert a change made in the
    # meantime.
    live_only: bool = False
    # True = a real, validated field (required/min/max/type all still
    # enforced normally) that never gets the generic per-field widget -
    # a dedicated, bespoke SPA component elsewhere handles its display
    # and edit instead (e.g. ScaleAux.points -> CalibrationHelper,
    # which isn't a fit for any generic widget: not a plain scalar, and
    # SettingRecordList's variable-length add/remove UI doesn't suit a
    # fixed pair). /wiring's WiringNodeDialog and /parameters'
    # NodeSettingsFields both filter this out of their generic per-field
    # render loop the same way they already filter creation_only/live_only.
    custom_widget: bool = False
    # for type='duration': value/min/max/step always travel the API as
    # seconds (wire unit) - the /settings widget lets the user display/edit
    # in s, min or h, converting back to seconds before saving. The largest
    # unit offered/auto-picked is derived client-side from `max` itself
    # (e.g. a 600s max reads as "10 min", but a 300s max won't offer hours
    # - "0.083 h" helps no one); a field with no `max` is unbounded (up to
    # h). factor converts between the wire unit (seconds) and whatever
    # unit the node itself stores internally (1 = node already stores
    # seconds; 3600 = node stores hours, etc.) - see get_settings()/
    # api_set_node_settings().
    factor: float = 1
    # named interpolation values for label's i18n template, e.g.
    # label='setpoint', label_params={'unit': 'pH'} for a locale string
    # like 'Sollwert [{unit}]' - same {name} convention vue-i18n already
    # uses elsewhere in the SPA (e.g. '{count} node(s) selected').
    label_params: dict[str, Any] | None = None
    # only for type='record-list': the Setting list describing ONE record's
    # fields (value is then a list[dict]). Sub-field values travel verbatim -
    # no factor/duration recursion, a record-list sub-field is a plain
    # number/select/text/checkbox. The whole list is filled by the owning
    # class in get_settings() (like live 'port' options), not _fill_setting().
    record_schema: list['Setting'] | None = None
    # for a record-list 'select' sub-field whose choices are live nodes the
    # class schema can't enumerate (e.g. an AlertCond's watched node):
    # 'numeric' | 'usable' | 'any' - resolved client-side by SettingRecordList
    # against the live node list (wiringConnect.js), and server-side by
    # feeding the chosen ids through the normal existence/data_range/cycle
    # checks.
    node_filter: str | None = None
    # for a 'select' whose option VALUES are code identifiers: an i18n key
    # prefix the widget prepends to each value to get its display label
    # (e.g. 'misc.alertConds.' -> $t('misc.alertConds.AlertAbove')).
    option_label_prefix: str | None = None
    # for the live-filtered 'port' select: every port name of the node's
    # function, free AND in-use, while `options` stays the currently-free
    # subset. The /wiring draft editor needs the full set to work out which
    # ports a pending (unsaved) edit has vacated - see wiringPortOptions.js.
    all_ports: list[str] | None = None
    # only for the 'port' select: which other ports (of any function) each
    # port excludes, e.g. {'GPIO 4 out': ['DS1820 #1', 'GPIO 4 in']} - lets
    # the /wiring dialog respect ports taken by unsaved draft nodes
    port_conflicts: dict[str, list[str]] | None = None

    @property
    def editable(self) -> bool:
        return self.key is not None

    def with_value(self, value: Any, **overrides: Any) -> 'Setting':
        """ copy this (schema) entry, filling in its real current value -
            and, for the handful of fields whose bounds/label_params also
            depend on instance state (e.g. ThresholdCtrl.setpoint), any
            further per-instance overrides.
        """
        return dataclass_replace(self, value=value, **overrides)

    def to_dict(self) -> dict[str, Any]:
        """ JSON-serializable shape shared by both /settings
            (api.py's GET/PUT /api/nodes/<id>/settings, from an instance's
            get_settings()) and /config (db.py's get_node_type_schema(),
            from a class's get_settings_schema()) - the two call sites
            differ only in whether `value` is a real current value or a
            schema-only suggested default (None for a required field with
            no sensible one). `value`/min/max/step here always already
            travel in the wire unit (seconds, for type='duration') - attrs.
            factor is included only so a caller holding a *different*,
            already-in-internal-units number (e.g. /config's ConfigNodeDialog,
            which pre-fills an edit form straight from a live node's own
            attribute rather than a fresh get_settings() call) can convert
            it to match, the same way get_settings()/api_set_node_settings()
            do server-side.
        """
        attrs: dict[str, Any] = {k: v for k, v in {
            'type': self.type, 'min': self.min, 'max': self.max, 'step': self.step,
            'options': self.options, 'optional': self.optional or None,
            'factor': self.factor if self.factor != 1 else None,
        }.items() if v is not None}
        if self.record_schema is not None:
            attrs['recordSchema'] = [s.to_dict() for s in self.record_schema]
        if self.node_filter is not None:
            attrs['nodeFilter'] = self.node_filter
        if self.option_label_prefix is not None:
            attrs['optionLabelPrefix'] = self.option_label_prefix
        if self.all_ports is not None:
            attrs['allPorts'] = self.all_ports
        if self.port_conflicts is not None:
            attrs['portConflicts'] = self.port_conflicts
        result: dict[str, Any] = {
            'key': self.key,
            'label': self.label,
            'value': self.value,
            'attrs': attrs,
            'editable': self.editable,
        }
        if self.required:
            result['required'] = True
        if self.creation_only:
            result['creationOnly'] = True
        if self.live_only:
            result['liveOnly'] = True
        if self.custom_widget:
            result['customWidget'] = True
        if self.label_params is not None:
            result['labelParams'] = self.label_params
        return result


class HeartbeatMixin:
    """ Mixin for nodes that only post on an actual value change and have
        no periodic upstream to piggyback on (e.g. a settled fade, or a
        UI input nobody is touching) - they can otherwise stay silent for
        hours. That silence has two visible costs: a downsampled/clustered
        history query's FILL(PREV) can permanently latch onto whatever
        (possibly still-transitioning) value was last averaged into a
        bucket, and a live chart's line simply stops advancing towards
        "now". Periodically re-posting the current, unchanged value keeps
        History fed and self-correcting.
        A using class must call _start_heartbeat()/_stop_heartbeat() from
        its own plugin()/pullout() (after/before the super() call).
    """
    HEARTBEAT_INTERVAL = 60  # seconds

    def _start_heartbeat(self) -> None:
        self._heartbeat_stop = Event()
        self._heartbeat_thread = Thread(name=self.id + '.heartbeat',
                                        target=self._heartbeat, daemon=True)
        self._heartbeat_thread.start()

    def _stop_heartbeat(self) -> None:
        if getattr(self, '_heartbeat_thread', None):
            # wake the thread immediately instead of leaving it to sleep
            # out its current interval (up to HEARTBEAT_INTERVAL seconds)
            # before join() could ever return
            self._heartbeat_stop.set()
            self._heartbeat_thread.join()
            self._heartbeat_thread = None

    def _heartbeat(self) -> None:
        while not self._heartbeat_stop.wait(self.HEARTBEAT_INTERVAL):
            self.post(MsgData(self.id, self.data))


class BusNode(ABC):
    """ BusNode is a minimal bus participant
        It has little overhead, can only post messages.
        The bus protocol (MsgHello/MsgBye)
        is handled internally. Overload if you need one of them,
        but don't forget to call super().listen(...)
    """
    ROLE: BusRole = BusRole.UNDEF
    data_range = DataRange.UNDEF

    @classmethod
    def get_receives_kind(cls) -> str:
        """ 'none' | 'single' | 'multi' - how many 'receives' wires this
            type accepts, derived from the class hierarchy (see
            BusListener._receives_kind and its overrides) rather than a
            hand-maintained table - a plain BusNode (not a BusListener at
            all, e.g. AnalogInput/ScheduleInput) has no _receives_kind and
            correctly falls back to 'none'.
        """
        return getattr(cls, '_receives_kind', 'none')

    def __init__(self, name: str, _cont: bool = False):
        self.name = name
        self.id = name.lower()  # uuid.uuid4(uuid.NAMSPACE_OID,name)
        self.id = self.id.replace(' ', '').replace('.', '').replace(';', '')
        self.id = self.id.replace('Ä', 'Ae').replace('ä', 'ae')
        self.id = self.id.replace('Ö', 'Oe').replace('ö', 'oe')
        self.id = self.id.replace('Ü', 'Ue').replace('ü', 'ue')
        self.id = self.id.replace('-', '_').replace('ß', 'ss')
        self.id = self.id.replace('/', '_').replace('\\', '_')
        # hack: replace non-ASCII with xml refs, then back to utf-8
        self.id = str(self.id.encode('ascii', 'xmlcharrefreplace'), errors='strict')
        self.identifier = self.__class__.__qualname__ + '.' + self.id
        # log.debug(self.id)

        self.receives = []
        self._bus: 'MsgBus' | None = None  # forward ref to class MsgBus
        if not _cont:
            self.data: Any = 0
        self.unit: str = ''
        self.rcv_unit: str = ''
        self.alert: tuple[str, str] | None = None
        self._fault: bool = False  # our own hardware is missing or fails
        self._faulty_inputs: set[str] = set()  # ids that sent us a MsgFault
        self.group: str = ''  # optional user-defined group, used to filter/fold
                              # nodes in the dashboard and on /settings
        self.pos_x: float = 0.0  # canvas position on the /config graph editor
        self.pos_y: float = 0.0

    def __getstate__(self) -> dict[str, Any]:
        state = {'name': self.name}
        state["id"] = self.id
        state["identifier"] = self.identifier
        state["data"] = self.data
        state["receives"] = self.receives
        state["unit"] = self.unit
        state["rcv_unit"] = self.rcv_unit
        state["data_range"] = self.data_range.name
        state["group"] = self.group
        state["pos_x"] = self.pos_x
        state["pos_y"] = self.pos_y
        return state

    def __setstate__(self, state: dict[str, Any]) -> None:
        self.data = state['data']
        BusNode.__init__(self, state['name'], _cont=True)
        self.receives = state['receives']
        self.unit = state['unit']
        self.group = state.get('group', '')
        self.pos_x = state.get('pos_x', 0.0)
        self.pos_y = state.get('pos_y', 0.0)

    def __str__(self) -> str:
        return f'{type(self).__name__}({self.name})'

    def plugin(self, bus: 'MsgBus') -> None:
        if self._bus:
            self._bus.unregister(self)
            self._bus = None
        bus.register(self)
        self._bus = bus
        self.post(MsgHello(self.id))
        log.verbose('%s plugged in, role %s', str(self), str(self.ROLE))

    def pullout(self) -> bool:
        if not self._bus:
            return False
        self.post(MsgBye(self.id))
        self._bus.unregister(self)
        self._bus = None
        log.verbose('%s pulled', str(self))
        return True

    @property
    def faulty(self) -> bool:
        """ True while our data can't be trusted. Faults of senders we no
            longer receive from (rewired, deleted) don't count.
        """
        return self._fault or any(rcv in self._faulty_inputs for rcv in self.receives)

    @property
    def shown_alert(self) -> tuple[str, str] | None:
        """ what the dashboard shows: our own alert, unless invalid input
            makes it (and our data) meaningless
        """
        if self.faulty and not self._fault \
                and self.ROLE in (BusRole.CTRL, BusRole.AUX, BusRole.OUT_ENDP):
            return ('Sensor error!', 'err')
        return self.alert

    def track_fault(self, msg: Msg) -> None:
        """ called by the bus with each message, before listen() """
        was_faulty = self.faulty
        if isinstance(msg, MsgFault):
            self._faulty_inputs.add(msg.sender)
            if not was_faulty:
                self.on_fault()
            if self.ROLE in (BusRole.CTRL, BusRole.AUX):
                # each time, not just the first: a new listener may have
                # joined in the meantime
                self.post(MsgFault(self.id))
        elif isinstance(msg, (MsgData, MsgBye)) and msg.sender in self._faulty_inputs:
            self._faulty_inputs.discard(msg.sender)
            if was_faulty and not self.faulty:
                self.on_fault_end()

    def on_fault(self) -> None:
        """ our input became invalid """

    def on_fault_end(self) -> None:
        """ all our inputs are valid again """

    def post(self, msg: Msg) -> None:
        # also covers nodes posting on their own, e.g. a running fade or the
        # heartbeat - else those would switch the outputs back on
        if isinstance(msg, MsgData) and self.faulty \
                and self.ROLE in (BusRole.IN_ENDP, BusRole.CTRL, BusRole.AUX):
            msg = MsgFault(self.id)
        if self._bus:
            self._bus.post(msg)

    def listen(self, msg: Msg) -> None:
        # standard reactions to messages
        if isinstance(msg, MsgHello) \
           and self.ROLE == BusRole.IN_ENDP:
            sender = self._bus.get_node(msg.sender)
            if self in sender.get_receives(True):
                log.debug('%s.causes %s to post MsgData', str(msg), str(self))
                self.post(MsgData(self.id, self.data))

    def get_receives(self, recurse: bool = False) -> list['BusNode']:
        receives: list['BusNode'] = []
        if self._bus:
            for rcv in self.receives:
                node = self._bus.get_node(rcv)
                if node:
                    log.debug('%s.get_receives %r', str(self), rcv)
                    receives.append(node)
            if recurse:
                for s_node in receives:
                    receives = s_node.get_receives(recurse) + receives
        return receives

    def get_listeners(self, recurse: bool = False) -> list['BusNode']:
        listeners: list[BusNode] = []
        if self._bus:
            for node in self._bus.nodes:
                if node.ROLE in (BusRole.HISTORY, BusRole.ALERTS):
                    continue
                if self.id in node.receives:
                    listeners.append(node)
                    if recurse:
                        s_node = self._bus.get_node(node.id)
                        if s_node:
                            listeners = listeners + s_node.get_listeners(recurse)
        return listeners

    @abstractmethod
    def get_settings(self) -> list[Setting]:
        return []

    @classmethod
    def get_settings_schema(cls) -> list[Setting]:
        """ static counterpart to get_settings() - key/label/type/min/max/
            step/options/factor/required for every setting this *type*
            exposes, no value, no instance needed. Used by the /config
            create form (db.get_node_type_schema()) and as the source
            get_settings() itself fills values from (_fill_setting()
            below). May be a superset of what get_settings() returns - some
            fields only matter at construction time (e.g. UiSwitchInput's
            initval, consumed once into self.data and never stored back).
        """
        return []

    def _fill_setting(self, entry: Setting) -> Setting:
        """ generic value-fill for the common case: the schema entry's key
            names a real attribute on self, no further transformation
            needed beyond the wire-unit conversion 'duration'-type settings
            already use (see Setting.factor). Fields needing more than that
            (rcv_unit-dependent bounds, live port options, a 'record-list'
            value that must be JSON-serialised, ...) are filled by hand
            instead of going through this helper.
        """
        value = getattr(self, entry.key)
        if entry.type == 'duration' and entry.factor != 1:
            value = value * entry.factor
        return entry.with_value(value)


class BusListener(BusNode, ABC):
    """ BusListener is an extension to BusNode.
        Listeners usually have one input they listen to
        and react by posting messages.
        A derived class must call super().listen(msg) to keep
        protocol intact! Bus protocol is handled there.
    """
    # common-case default (a controller/device/aux with exactly one
    # source) - overridden to 'multi' by the handful of classes whose
    # __init__ actually takes Iterable[str]: MultiInAux, History, Alert.
    _receives_kind: str = 'single'

    def __init__(self, name: str, receives: str | Iterable[str] = '*',
                 _cont=False):
        super().__init__(name, _cont=_cont)
        if receives:
            if isinstance(receives, str):
                self.receives = [receives]
            else:
                self.receives = [rcv for rcv in receives]

    def __setstate__(self, state: dict[str, Any]) -> None:
        self.data = state['data']
        BusListener.__init__(self, state['name'],
                             receives=state['receives'],
                             _cont=True)
        self.group = state.get('group', '')
        self.pos_x = state.get('pos_x', 0.0)
        self.pos_y = state.get('pos_y', 0.0)

    def get_settings(self) -> list[Setting]:
        # convention for subclasses adding their own Setting()s on top of
        # this: connectivity fields first (this base's 'receives', a
        # subclass's own 'port' if any), then the field(s) defining what
        # the node fundamentally represents (e.g. 'unit'/'setpoint'/
        # 'frequency'/'value'), then tuning/behavior fields, then modifiers
        # like 'inverted'/'repeat' last.
        settings = super().get_settings()
        schema = next(s for s in type(self).get_settings_schema()
                      if s.label == 'receives')
        settings.append(schema.with_value(
            ';'.join(MsgBus.to_names(self.get_receives()))))
        return settings

    @classmethod
    def get_settings_schema(cls) -> list[Setting]:
        schema = super().get_settings_schema()
        schema.append(Setting(None, 'receives'))
        return schema


#############################


class MsgBus:
    """ Communication channel between all registered
        BusNodes.
        Supports public and 1:1 messaging, plugin/pullout
        notification and message filtering for each listener.
        Msg dispatcher can run as blocking loop of post()
        or in a worker thread. Unthreaded is much faster
        and easier to debug, thus the default.
        Several get_* methods build the interface to Flask backend
    """

    def __init__(self, threaded: bool = False):
        self._threaded = threaded
        self.nodes: set[BusNode] = set()
        self.dbg_cnt: int = 0
        # one Queue per subscribed SSE connection, so every connected
        # client independently sees every change - a single shared
        # "pending changes" set would let only whichever client reacted
        # first actually consume each change, starving the others
        self._change_subscribers: list[Queue] = []
        self._subscribers_lock = Lock()
        # guards self.nodes only - NOT anything that can block on another
        # thread (a listener's .listen() can legitimately do that, e.g.
        # SunCtrl/FadeCtrl joining their own fader thread, which itself
        # posts back onto this bus - holding this lock across such a call
        # deadlocks the instant that other thread also needs the lock to
        # make progress; caught exactly that way while first writing this
        # fix). So this only ever wraps a quick, non-blocking read/mutation
        # of self.nodes itself - never the n.listen(msg) loop. RLock, not
        # Lock: still reentrant-safe if register()/unregister() are ever
        # called from within a dispatch in the future.
        self._dispatch_lock = RLock()
        self._queue: Queue | None = None

        if threaded:
            self._queue = Queue(maxsize=10)
            Thread(target=self._dispatch, daemon=True).start()

    def __getstate__(self) -> dict[str, Any]:
        state = {'nodes': self.nodes, 'threaded': self._threaded}
        log.debug('MsgBus.getstate %r', state)
        return state

    def __setstate__(self, state: dict[str, Any]) -> None:
        log.debug('MsgBus.setstate %r', state)
        MsgBus.__init__(self, state['threaded'])
        for n in state['nodes']:
            n.plugin(self)

    def __str__(self) -> str:
        return f'{type(self).__name__}({len(self.nodes)} nodes)'

    def register(self, node: BusNode) -> None:
        """ Add a BusNode to the bus. Do not call directly,
            use BusNode.plugin() instead!
            Raises exception if duplicate id.
        """
        # reject ambiguities in id or name
        if self.get_node(node.id):
            raise Exception(f'Duplicate node: name {node.name}, id {node.id}')

        if self._queue:
            # empty the queue before nodes change - outside the lock
            # below: draining only happens via _dispatch()'s worker
            # thread, which itself needs that same lock per message, so
            # holding it here while waiting would deadlock
            self._queue.join()
        with self._dispatch_lock:
            self.nodes.add(node)

    def unregister(self, node: BusNode):
        """ Remove BusNode from bus. Do not call directly,
            use BusNode.plugin() instead!
        """
        if node:
            if self._queue:
                # empty the queue before nodes change (see register())
                self._queue.join()
            with self._dispatch_lock:
                self.nodes.remove(node)

    def post(self, msg: Msg) -> None:
        """ Put message into the queue or dispatch in a
            blocking loop.
        """
        self.dbg_cnt += 1
        msg.dbg_cnt = self.dbg_cnt
        log.debug('%s   post + %s', str(self), str(msg))
        if self._queue:
            self._queue.put(msg, block=True, timeout=5)
        else:
            self._dispatch_one(msg)

    def _dispatch(self) -> None:
        """ Dispatch all queued messages in a worker thread
        """
        while self._queue:  # always True, make mypy happy
            msg = self._queue.get()
            self._dispatch_one(msg)
            self._queue.task_done()

    def _dispatch_one(self, msg: Msg) -> None:
        """ Dispatch one message to all listeners in a blocking loop.
        """
        # dispatch the message
        log.verbose('%s =>', str(msg))

        # snapshot self.nodes under the lock (register()/unregister()
        # mutate it from other threads) - released again immediately
        # after, on purpose: n.listen(msg) below can legitimately block
        # on another thread (e.g. SunCtrl/FadeCtrl joining their own
        # fader thread), which must never happen while holding this lock
        with self._dispatch_lock:
            rcv_nodes: set[BusNode] = {n for n in self.nodes if n.id != msg.sender}
            # ... and apply each node's filter for non-Infra msgs
            if not isinstance(msg, MsgInfra):
                rcv_nodes = {n for n in rcv_nodes
                             if {msg.sender, '*'}.intersection(n.receives)}

        log.debug('===== %s to be received by: %s', str(msg), str(rcv_nodes))

        for n in rcv_nodes:
            log.verbose('  %s -> %s', str(msg), str(n))
            n.track_fault(msg)
            n.listen(msg)

        if isinstance(msg, (MsgData, MsgFault)):
            log.debug('  send change notification for %s', str(msg))
            self.report_change(msg.sender)

        log.debug('===== %s DONE', str(msg))

    def teardown(self) -> None:
        """ Prepare for shutdown, e.g. unplug all.
        """
        for n in self.nodes.copy():
            log.debug('teardown %s', str(n))
            n.pullout()

    def get_node(self, id_or_name: str) -> BusNode | None:
        """ Find BusNode by id or name.
            id is derived from name, and both are unique.
        """
        lst = [n for n in self.nodes if id_or_name in (n.id, n.name)]
        return lst[0] if len(lst) == 1 else None

    # former BusBroker functions, i.e. the interface for Flask backend

    def get_nodes(self, roles: set[BusRole] = None) -> list[BusNode]:
        """ return list of current nodes: { id:BusNode, ... }
            filtered by set of roles, or all
        """
        return [n for n in self.nodes if not roles or n.ROLE in roles]

    def get_controller_nodes(self):
        """ return list of controller nodes: { id:BusNode, ... }
            Jinja code has no access to BusRoles -> specialized get_nodes
        """
        return self.get_nodes(roles=BusRole.CTRL)

    def get_input_nodes(self):
        """ return list of input nodes: { id:BusNode, ... }
            Jinja code has no access to BusRoles -> specialized get_nodes
        """
        return self.get_nodes(roles=BusRole.IN_ENDP)

    def get_output_nodes(self):
        """ return list of output nodes: { id:BusNode, ... }
            Jinja code has no access to BusRoles -> specialized get_nodes
        """
        return self.get_nodes(roles=BusRole.OUT_ENDP)

    def get_auxiliary_nodes(self):
        """ return list of auxiliary nodes: { id:BusNode, ... }
            Jinja code has no access to BusRoles -> specialized get_nodes
        """
        return self.get_nodes(roles=BusRole.AUX)

    @staticmethod
    def to_names(node_list: Iterable[BusNode]) -> list[str]:
        """ return a list of names from whatever iterable container with nodes
        """
        return [node.name for node in node_list]

    def subscribe_changes(self) -> Queue:
        """ register a new SSE connection's change queue - call once per
            connection (see api_sse()), and unsubscribe_changes() it
            again when that connection closes.
        """
        q: Queue = Queue()
        with self._subscribers_lock:
            self._change_subscribers.append(q)
        return q

    def unsubscribe_changes(self, q: Queue) -> None:
        with self._subscribers_lock:
            if q in self._change_subscribers:
                self._change_subscribers.remove(q)

    def report_change(self, node_id: str) -> None:
        """ push the changed node id to every subscribed SSE connection's
            own queue, so each one independently sees every change -
            a single shared "pending changes" set would let only
            whichever client reacted first actually consume each change,
            starving the others.
        """
        log.debug('report_change: %s', node_id)
        with self._subscribers_lock:
            subscribers = list(self._change_subscribers)
        for q in subscribers:
            q.put(node_id)

    def wait_for_changes(self, q: Queue, timeout: float | None = None) -> set[str]:
        """ block until at least one node reported a data change on this
            connection's queue, then drain and return whatever else is
            already pending too (coalesces bursts into one SSE message).
            Returns an empty set if `timeout` elapses with no change, so
            a caller streaming SSE can send a heartbeat and eventually
            notice a dead connection instead of blocking forever.
        """
        try:
            change = {q.get(timeout=timeout)}
        except Empty:
            return set()
        while not q.empty():
            change.add(q.get_nowait())
        log.verbose('self.wait_for_changes returns %d: %s', len(change), str(change))
        return change
