#!/usr/bin/env python3
""" Tests for Step 12: /api/node-types/ and /api/nodes/ (POST/PUT/DELETE),
    the backend part of the new /config graph editor.
"""

import os
from http import HTTPStatus

import pytest
from flask import Flask

import aquaPi
from aquaPi import auth, db, api
from aquaPi.driver import create_io_registry
from aquaPi.machineroom.msg_bus import MsgBus
from aquaPi.machineroom.in_nodes import AnalogInput
from aquaPi.machineroom.out_nodes import SwitchDevice
from aquaPi.machineroom.ctrl_nodes import MinimumCtrl
from aquaPi.machineroom.alert_nodes import Alert, AlertAbove


_TEMPLATE_FOLDER = os.path.join(os.path.dirname(aquaPi.__file__), 'templates')


@pytest.fixture(autouse=True, scope='session')
def _io_registry():
    create_io_registry()


@pytest.fixture
def bus():
    bus = MsgBus(threaded=False)
    sensor = AnalogInput('Wasser', '', 25.0, '°C')
    sensor.plugin(bus)

    ctrl = MinimumCtrl('Heizen', sensor.id, setpoint=24.0, hysteresis=0.5)
    ctrl.plugin(bus)

    out = SwitchDevice('Heizstab', ctrl.id, '')
    out.plugin(bus)

    alert = Alert('Warnungen', AlertAbove(sensor.id, 30.0), '')
    alert.plugin(bus)

    yield bus
    bus.teardown()


class _FakeMachineRoom:
    def __init__(self, bus: MsgBus):
        self.bus = bus
        self.saved = 0

    def save_nodes(self, container):
        self.saved += 1


@pytest.fixture
def app(tmp_path, bus):
    app = Flask(__name__, template_folder=_TEMPLATE_FOLDER)
    app.config['INSTANCE_PATH'] = str(tmp_path)
    app.config['TESTING'] = True

    auth.init_app(app)
    app.register_blueprint(auth.bp)
    app.register_blueprint(api.bp)
    app.extensions['machineroom'] = _FakeMachineRoom(bus)

    @app.route('/', endpoint='spa.spa')
    def spa_stub():
        return 'spa'

    return app


@pytest.fixture
def client(app):
    return app.test_client()


@pytest.fixture
def users(app):
    users_db = db.get_users_db_path(app.config['INSTANCE_PATH'])
    db.create_user(users_db, 'viewer1', 'viewerPass1', role='viewer')
    db.create_user(users_db, 'operator1', 'operatorPass1', role='operator')
    db.create_user(users_db, 'admin1', 'adminPass123', role='admin')


def _login(client, username, password):
    return client.post('/login', data={'username': username, 'password': password},
                       follow_redirects=False)


# --- GET /api/node-types/ ---------------------------------------------


def test_node_types_unauthenticated_succeeds_as_anonymous_viewer(client):
    resp = client.get('/api/node-types/')
    assert resp.status_code == HTTPStatus.OK


def test_node_types_lists_creatable_types(client, users):
    _login(client, 'viewer1', 'viewerPass1')
    resp = client.get('/api/node-types/')
    assert resp.status_code == HTTPStatus.OK

    schema = resp.get_json()
    assert 'AnalogInput' in schema
    assert 'MinimumCtrl' in schema
    assert schema['MinimumCtrl']['receives'] == 'single'
    # Alert reports 'receives': 'none' - it has no plain receives list;
    # its watched nodes live in a 'conditions' record-list field
    assert 'Alert' in schema
    assert schema['Alert']['receives'] == 'none'
    cond_field = next(f for f in schema['Alert']['fields'] if f['key'] == 'conditions')
    assert cond_field['attrs']['type'] == 'record-list'
    assert [s['key'] for s in cond_field['attrs']['recordSchema']] == \
        ['class', 'node_id', 'limit', 'duration']

    # the 'port' select carries both the free subset (options) and every
    # port of its function (allPorts) for the /wiring draft editor
    port_field = next(f for f in schema['SwitchDevice']['fields'] if f['key'] == 'port')
    assert set(port_field['attrs']['options']) <= set(port_field['attrs']['allPorts'])
    assert len(port_field['attrs']['allPorts']) >= len(port_field['attrs']['options'])
    # ... and which ports of other functions share a pin with each of them
    assert 'PWM 1' in port_field['attrs']['portConflicts']['GPIO 19 out']


# --- POST /api/nodes/ ---------------------------------------------------


def test_create_node_requires_admin(client, users):
    _login(client, 'operator1', 'operatorPass1')
    resp = client.post('/api/nodes/', json={
        'type': 'AnalogInput', 'name': 'Luft',
        'fields': {'port': '', 'unit': '°C'},
    })
    assert resp.status_code == HTTPStatus.FORBIDDEN


def test_create_analog_input_and_wire_to_controller(client, users, bus):
    _login(client, 'admin1', 'adminPass123')

    resp = client.post('/api/nodes/', json={
        'type': 'AnalogInput', 'name': 'Luft',
        'fields': {'port': '', 'unit': '°C', 'initval': 20.0},
        'pos_x': 10, 'pos_y': 20,
    })
    assert resp.status_code == HTTPStatus.CREATED
    data = resp.get_json()
    assert data['type'] == 'AnalogInput'
    assert data['pos_x'] == 10
    assert data['pos_y'] == 20

    new_node = bus.get_node('luft')
    assert new_node is not None
    assert new_node.unit == '°C'

    # now rewire the existing controller to receive from the new sensor
    # instead (MinimumCtrl only accepts a single 'receives' source)
    resp = client.put('/api/nodes/heizen', json={'receives': ['luft']})
    assert resp.status_code == HTTPStatus.OK
    assert bus.get_node('heizen').receives == ['luft']


def test_create_node_unknown_type_returns_400(client, users):
    _login(client, 'admin1', 'adminPass123')
    resp = client.post('/api/nodes/', json={'type': 'NoSuchType', 'name': 'X'})
    assert resp.status_code == HTTPStatus.BAD_REQUEST


def test_create_alert_node(client, users, bus):
    # Alert is creatable with port/repeat and no conditions (empty
    # 'conditions' record-list field -> silenced alert)
    _login(client, 'admin1', 'adminPass123')
    resp = client.post('/api/nodes/', json={
        'type': 'Alert', 'name': 'Neuer Alarm',
        'fields': {'port': '', 'repeat': 3600},
    })
    assert resp.status_code == HTTPStatus.CREATED
    data = resp.get_json()
    assert data['type'] == 'Alert'
    assert data['role'] == 'ALERTS'

    new_node = bus.get_node('neueralarm')
    assert new_node is not None
    assert new_node.conditions == set()
    assert new_node.receives == []


def test_create_alert_node_with_conditions(client, users, bus):
    # an Alert can now be created with its conditions in one call
    _login(client, 'admin1', 'adminPass123')
    resp = client.post('/api/nodes/', json={
        'type': 'Alert', 'name': 'Alarm Mit',
        'fields': {'port': '', 'repeat': 3600, 'conditions': [
            {'class': 'AlertBelow', 'node_id': 'wasser', 'limit': 20.0, 'duration': 3},
        ]},
    })
    assert resp.status_code == HTTPStatus.CREATED
    node = bus.get_node('alarmmit')
    assert len(node.conditions) == 1
    assert node.receives == ['wasser']
    assert next(iter(node.conditions)).duration == 3


def test_create_alert_node_rejects_receives(client, users):
    # Alert's schema reports 'receives': 'none' - conditions, not a
    # plain receives list, are how an Alert watches other nodes
    _login(client, 'admin1', 'adminPass123')
    resp = client.post('/api/nodes/', json={
        'type': 'Alert', 'name': 'Neuer Alarm', 'receives': ['wasser'],
        'fields': {'port': '', 'repeat': 3600},
    })
    assert resp.status_code == HTTPStatus.BAD_REQUEST


def test_create_node_duplicate_name_returns_400(client, users):
    _login(client, 'admin1', 'adminPass123')
    resp = client.post('/api/nodes/', json={
        'type': 'AnalogInput', 'name': 'Wasser',  # already exists
        'fields': {'unit': '°C'},
    })
    assert resp.status_code == HTTPStatus.BAD_REQUEST


def test_create_node_missing_required_field_returns_400(client, users):
    _login(client, 'admin1', 'adminPass123')
    resp = client.post('/api/nodes/', json={
        'type': 'MinimumCtrl', 'name': 'NeuerCtrl', 'receives': ['wasser'],
        'fields': {},  # 'setpoint' is required
    })
    assert resp.status_code == HTTPStatus.BAD_REQUEST


def test_create_node_unknown_receives_returns_400(client, users):
    _login(client, 'admin1', 'adminPass123')
    resp = client.post('/api/nodes/', json={
        'type': 'MinimumCtrl', 'name': 'NeuerCtrl', 'receives': ['doesnotexist'],
        'fields': {'setpoint': 25.0},
    })
    assert resp.status_code == HTTPStatus.BAD_REQUEST


def test_create_node_string_source_returns_400(client, users):
    # the Alert 'warnungen' is STRING-typed - cannot feed a numeric
    # consumer (POST path)
    _login(client, 'admin1', 'adminPass123')
    resp = client.post('/api/nodes/', json={
        'type': 'History', 'name': 'Verlauf', 'receives': ['warnungen'],
        'fields': {'capacity': 24 * 60 * 60},
    })
    assert resp.status_code == HTTPStatus.BAD_REQUEST
    assert 'STRING' in resp.get_json()['error']


def test_update_node_string_source_returns_400(client, users, bus):
    # PUT path: wiring the Alert as a MinimumCtrl's source is rejected,
    # the ctrl keeps its existing wiring
    _login(client, 'admin1', 'adminPass123')
    resp = client.put('/api/nodes/heizen', json={'receives': ['warnungen']})
    assert resp.status_code == HTTPStatus.BAD_REQUEST
    assert bus.get_node('heizen').receives == ['wasser']


def test_create_node_too_many_receives_for_single_returns_400(client, users):
    _login(client, 'admin1', 'adminPass123')
    resp = client.post('/api/nodes/', json={
        'type': 'MinimumCtrl', 'name': 'NeuerCtrl', 'receives': ['wasser', 'heizen'],
        'fields': {'setpoint': 25.0},
    })
    assert resp.status_code == HTTPStatus.BAD_REQUEST


def test_create_node_persists_wiring(client, users, app):
    _login(client, 'admin1', 'adminPass123')
    client.post('/api/nodes/', json={
        'type': 'AnalogInput', 'name': 'Luft', 'fields': {'unit': '°C'},
    })
    assert app.extensions['machineroom'].saved == 1


# --- PUT /api/nodes/<id> ------------------------------------------------


def test_update_node_requires_admin(client, users):
    _login(client, 'operator1', 'operatorPass1')
    resp = client.put('/api/nodes/heizen', json={'fields': {'setpoint': 26.0}})
    assert resp.status_code == HTTPStatus.FORBIDDEN


def test_update_node_fields(client, users, bus):
    _login(client, 'admin1', 'adminPass123')
    resp = client.put('/api/nodes/heizen', json={'fields': {'setpoint': 27.0}})
    assert resp.status_code == HTTPStatus.OK
    assert bus.get_node('heizen').setpoint == 27.0


def test_update_node_group_and_position(client, users, bus):
    _login(client, 'admin1', 'adminPass123')
    resp = client.put('/api/nodes/heizen', json={'group': 'Becken 1', 'pos_x': 5, 'pos_y': 6})
    assert resp.status_code == HTTPStatus.OK
    node = bus.get_node('heizen')
    assert node.group == 'Becken 1'
    assert node.pos_x == 5
    assert node.pos_y == 6


def test_update_node_unknown_returns_404(client, users):
    _login(client, 'admin1', 'adminPass123')
    resp = client.put('/api/nodes/doesnotexist', json={'group': 'x'})
    assert resp.status_code == HTTPStatus.NOT_FOUND


def test_update_node_rejects_cycle(client, users, bus):
    _login(client, 'admin1', 'adminPass123')
    # heizstab receives from heizen; making heizen receive from heizstab
    # would create a 2-node cycle
    resp = client.put('/api/nodes/heizen', json={'receives': ['heizstab']})
    assert resp.status_code == HTTPStatus.BAD_REQUEST
    assert bus.get_node('heizen').receives == ['wasser']


def test_update_node_rejects_self_reference(client, users, bus):
    _login(client, 'admin1', 'adminPass123')
    resp = client.put('/api/nodes/heizen', json={'receives': ['heizen']})
    assert resp.status_code == HTTPStatus.BAD_REQUEST


def test_update_node_rejects_unknown_field(client, users):
    _login(client, 'admin1', 'adminPass123')
    resp = client.put('/api/nodes/heizen', json={'fields': {'nope': 1}})
    assert resp.status_code == HTTPStatus.BAD_REQUEST


def test_update_node_alert_fields_allowed_receives_still_rejected(client, users):
    # Alert now has a NODE_TYPE_SCHEMA entry, so its real constructor
    # fields (port/repeat) can be edited via this generic route too, same
    # as any other type - but 'receives' stays rejected, since Alert's
    # receives are derived from conditions, never a plain settable list
    _login(client, 'admin1', 'adminPass123')
    resp = client.put('/api/nodes/warnungen', json={'fields': {'repeat': 10}})
    assert resp.status_code == HTTPStatus.OK

    resp = client.put('/api/nodes/warnungen', json={'receives': ['wasser']})
    assert resp.status_code == HTTPStatus.BAD_REQUEST

    resp = client.put('/api/nodes/warnungen', json={'group': 'Alerts'})
    assert resp.status_code == HTTPStatus.OK


# --- DELETE /api/nodes/<id> --------------------------------------------


def test_delete_node_requires_admin(client, users):
    _login(client, 'operator1', 'operatorPass1')
    resp = client.delete('/api/nodes/heizstab')
    assert resp.status_code == HTTPStatus.FORBIDDEN


def test_delete_node_unknown_returns_404(client, users):
    _login(client, 'admin1', 'adminPass123')
    resp = client.delete('/api/nodes/doesnotexist')
    assert resp.status_code == HTTPStatus.NOT_FOUND


def test_delete_leaf_node(client, users, bus):
    _login(client, 'admin1', 'adminPass123')
    resp = client.delete('/api/nodes/heizstab')
    assert resp.status_code == HTTPStatus.NO_CONTENT
    assert bus.get_node('heizstab') is None


def test_delete_referenced_node_cleans_dangling_reference(client, users, bus):
    _login(client, 'admin1', 'adminPass123')
    resp = client.delete('/api/nodes/wasser')
    assert resp.status_code == HTTPStatus.NO_CONTENT
    assert bus.get_node('wasser') is None
    # 'heizen' listened to 'wasser' - reference must be cleaned, not dangling
    assert 'wasser' not in bus.get_node('heizen').receives


def test_delete_node_cleans_up_referencing_alert_condition(client, users, bus):
    # 'warnungen' watches 'wasser' via an AlertCond - deleting 'wasser'
    # must prune that condition too, not just plain 'receives' lists
    _login(client, 'admin1', 'adminPass123')
    resp = client.delete('/api/nodes/wasser')
    assert resp.status_code == HTTPStatus.NO_CONTENT
    node = bus.get_node('warnungen')
    assert all(c.node_id != 'wasser' for c in node.conditions)
    assert 'wasser' not in node.receives


def test_delete_node_persists_wiring(client, users, app):
    _login(client, 'admin1', 'adminPass123')
    client.delete('/api/nodes/heizstab')
    assert app.extensions['machineroom'].saved == 1


# --- Alert conditions via PUT /api/nodes/<id>/settings ----------------
# (the dedicated PUT /api/nodes/<id>/conditions route was removed once
#  'conditions' became an ordinary record-list settings field)


def _put_conditions(client, node_id, conditions):
    return client.put(f'/api/nodes/{node_id}/settings', json={'conditions': conditions})


def test_get_alert_settings_exposes_conditions_record_list(client, users, bus):
    _login(client, 'admin1', 'adminPass123')
    resp = client.get('/api/nodes/warnungen/settings')
    assert resp.status_code == HTTPStatus.OK
    entry = next(e for e in resp.get_json() if e['key'] == 'conditions')
    assert entry['attrs']['type'] == 'record-list'
    sub = {s['key']: s for s in entry['attrs']['recordSchema']}
    assert sub['class']['attrs']['options'] == ['AlertAbove', 'AlertBelow']
    assert sub['node_id']['attrs']['nodeFilter'] == 'numeric'
    # value is the current condition set, serialised as plain dicts
    assert entry['value'] == [{'class': 'AlertAbove', 'node_id': 'wasser',
                               'limit': 30.0, 'duration': 0}]


def test_set_conditions_rejects_viewer(client, users):
    _login(client, 'viewer1', 'viewerPass1')
    assert _put_conditions(client, 'warnungen', []).status_code == HTTPStatus.FORBIDDEN


def test_set_conditions_allows_operator(client, users, bus):
    _login(client, 'operator1', 'operatorPass1')
    resp = _put_conditions(client, 'warnungen', [
        {'class': 'AlertAbove', 'node_id': 'wasser', 'limit': 30.0}])
    assert resp.status_code == HTTPStatus.OK
    assert len(bus.get_node('warnungen').conditions) == 1


def test_set_conditions_replaces_and_derives_receives(client, users, bus):
    _login(client, 'admin1', 'adminPass123')
    resp = _put_conditions(client, 'warnungen', [
        {'class': 'AlertBelow', 'node_id': 'wasser', 'limit': 10.0, 'duration': 5}])
    assert resp.status_code == HTTPStatus.OK
    node = bus.get_node('warnungen')
    assert len(node.conditions) == 1
    cond = next(iter(node.conditions))
    assert type(cond).__name__ == 'AlertBelow'
    assert cond.limit == 10.0 and cond.duration == 5
    assert node.receives == ['wasser']


def test_set_conditions_accepts_empty_list(client, users, bus):
    _login(client, 'admin1', 'adminPass123')
    resp = _put_conditions(client, 'warnungen', [])
    assert resp.status_code == HTTPStatus.OK
    node = bus.get_node('warnungen')
    assert node.conditions == set()
    assert node.receives == []


def test_set_conditions_rejects_unknown_class(client, users):
    _login(client, 'admin1', 'adminPass123')
    resp = _put_conditions(client, 'warnungen', [
        {'class': 'AlertLongActive', 'node_id': 'wasser', 'limit': 1.0}])
    assert resp.status_code == HTTPStatus.BAD_REQUEST


def test_set_conditions_rejects_unknown_node_id(client, users):
    _login(client, 'admin1', 'adminPass123')
    resp = _put_conditions(client, 'warnungen', [
        {'class': 'AlertAbove', 'node_id': 'doesnotexist', 'limit': 1.0}])
    assert resp.status_code == HTTPStatus.BAD_REQUEST


def test_set_conditions_rejects_self_reference(client, users):
    _login(client, 'admin1', 'adminPass123')
    resp = _put_conditions(client, 'warnungen', [
        {'class': 'AlertAbove', 'node_id': 'warnungen', 'limit': 1.0}])
    assert resp.status_code == HTTPStatus.BAD_REQUEST


def test_set_conditions_persists_wiring(client, users, app):
    _login(client, 'admin1', 'adminPass123')
    _put_conditions(client, 'warnungen', [])
    assert app.extensions['machineroom'].saved == 1


def test_suggested_defaults_are_valid():
    # the add dialog submits every default it shows, so each must pass
    # the validation of its own field (min/max/options)
    for type_name, schema in db.get_node_type_schema().items():
        defaults = {f['key']: f['value'] for f in schema['fields']
                    if f.get('value') is not None and not f.get('liveOnly')}
        assert api._validate_fields(schema['fields'], defaults, require_all=True) \
            .keys() >= defaults.keys(), type_name
