""" The automatic repair of QuestDB tables suspended by a power cut, against
    a minimal imitation of QuestDB's WAL functions.
"""

import re
from collections import namedtuple

import pytest

from aquaPi.machineroom import questdb_repair as qr

START = 12      # last entry when aquaPi started, after the power cut
Txn = namedtuple('Txn', 'txn wal seg')


class FakeQuest:
    """ `damaged` entries suspend the table; `stall_at` makes it pause there
        once, not suspended, until the next resume
    """
    def __init__(self, txns, applied, damaged=(), stall_at=None, broken=False):
        self.txns = {t.txn: t for t in txns}
        self.applied = applied
        self.damaged = set(damaged)
        self.stall_at = stall_at
        self.broken = broken
        self.suspended = broken or bool(damaged)
        self.resumes = []
        self._result = None

    def _apply(self):
        self.suspended = False
        while self.applied < max(self.txns):
            if self.broken or self.applied + 1 in self.damaged:
                self.suspended = True
                return
            self.applied += 1
            if self.applied == self.stall_at:
                self.stall_at = None
                return

    def execute(self, sql):
        if 'wal_tables' in sql:
            self._result = (self.suspended, self.applied, max(self.txns))
        elif sql.startswith('ALTER TABLE value RESUME WAL'):
            m = re.search(r'FROM TXN (\d+)', sql)
            self.resumes.append(int(m[1]) if m else None)
            if m:
                self.applied = int(m[1]) - 1
            self._apply()
        elif 'sequencerTxn = ' in sql:
            self._result = self.txns.get(int(re.search(r'sequencerTxn = (\d+)', sql)[1]))
        else:
            m = re.search(r'sequencerTxn > (\d+) AND \(walId != (\d+) OR segmentId != (\d+)\)', sql)
            txn, wal, seg = map(int, m.groups())
            self._result = next((t for n, t in sorted(self.txns.items())
                                 if n > txn and (t.wal, t.seg) != (wal, seg)), None)
        return self

    def fetchone(self):
        return self._result


def _txns(old=10, new=5):
    """ `old` entries in WAL 1 from before the power cut, `new` ones in WAL 2 """
    return ([Txn(i, 1, 0) for i in range(1, old + 1)]
            + [Txn(old + i, 2, 0) for i in range(1, new + 1)])


@pytest.fixture(autouse=True)
def no_waiting(monkeypatch):
    monkeypatch.setattr(qr, 'sleep', lambda _: None)


def test_healthy_table_is_left_alone():
    db = FakeQuest(_txns(), applied=15)
    assert qr.repair_table(db, 'value', START)
    assert db.resumes == []


def test_plain_resume_is_tried_first_and_skips_nothing(caplog):
    db = FakeQuest(_txns(), applied=7)
    db.suspended = True
    assert qr.repair_table(db, 'value', START)
    assert db.resumes == [None]
    assert 'damaged' in caplog.text
    assert not [rec for rec in caplog.records if rec.levelname == 'ERROR']


def test_damaged_entries_are_skipped_up_to_the_restart(caplog):
    db = FakeQuest(_txns(), applied=7, damaged=(8, 9, 10))
    assert qr.repair_table(db, 'value', START)
    errors = [rec.getMessage() for rec in caplog.records if rec.levelname == 'ERROR']
    assert len(errors) == 1 and 'dropped 3 ' in errors[0]
    assert db.resumes == [None, 11]
    assert db.applied == 15


def test_stalled_catch_up_is_resumed_again():
    db = FakeQuest(_txns(), applied=7, damaged=(8,), stall_at=12)
    assert qr.repair_table(db, 'value', START)
    assert db.resumes == [None, 11, None]
    assert db.applied == 15


def test_entries_written_since_our_start_are_never_skipped():
    txns = _txns() + [Txn(16, 3, 0)]
    db = FakeQuest(txns, applied=7, broken=True)
    assert not qr.repair_table(db, 'value', START)
    assert db.resumes == [None, 11]


def test_nothing_is_skipped_when_the_disk_is_full(monkeypatch):
    monkeypatch.setattr(qr, 'disk_usage', lambda _: namedtuple('U', 'free')(0))
    db = FakeQuest(_txns(), applied=7, damaged=(8,))
    assert not qr.repair_table(db, 'value', START)
    assert db.resumes == [None]


def test_missing_table_is_fine():
    db = FakeQuest(_txns(), applied=15)
    db.execute = lambda sql: namedtuple('C', 'fetchone')(lambda: None)
    assert qr.repair_table(db, 'calibration_log', START)


def test_repair_waits_for_the_first_new_entry():
    # seen on a Pi 3: QuestDB found the damage before aquaPi had written
    # anything, so there was nothing to continue with yet
    db = FakeQuest(_txns(new=0), applied=7, damaged=(8, 9, 10))
    assert qr.repair_table(db, 'value', 10) is None
    assert db.suspended

    db.txns[11] = Txn(11, 2, 0)
    assert qr.repair_table(db, 'value', 10) is True
    assert db.applied == 11


def test_watch_continues_a_waiting_repair_after_the_usual_checks(monkeypatch):
    db = FakeQuest(_txns(new=0), applied=7, damaged=(8, 9, 10))
    db.__class__.__enter__ = lambda self: self
    db.__class__.__exit__ = lambda self, *_: None
    monkeypatch.setattr(qr, 'TABLES', ('value',))
    monkeypatch.setattr(qr, 'pg', namedtuple('Pg', 'connect')(lambda *_, **__: db))
    naps = []

    def nap(_):
        naps.append(1)
        assert len(naps) < 200, 'never ends'
        if len(naps) == 100:
            db.txns[11] = Txn(11, 2, 0)
    monkeypatch.setattr(qr, 'sleep', nap)

    qr._watch('', {'value': 10})
    assert not db.suspended and db.applied == 11
    # it didn't try again and again while nothing had changed
    assert db.resumes == [None, None, 11]


def test_damage_since_our_start_needs_a_human():
    db = FakeQuest(_txns(), applied=13, damaged=(14,))
    assert qr.repair_table(db, 'value', START) is False
    assert db.resumes == [None]
