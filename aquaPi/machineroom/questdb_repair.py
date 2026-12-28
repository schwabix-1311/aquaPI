#!/usr/bin/env python3
""" Automatic repair of QuestDB tables after a power cut.

    QuestDB first writes new rows to a write-ahead log (WAL), then applies
    them to the table. If power fails, the last few entries of the WAL may be
    damaged. QuestDB then suspends the table: rows are still accepted, but
    never show up, until someone resumes it by SQL.
"""

import logging
from datetime import datetime, timezone
from shutil import disk_usage
from threading import Lock, Thread
from time import sleep
from typing import Any

try:
    import psycopg as pg
except Exception:
    pg = None  # type: ignore[assignment]


log = logging.getLogger('machineroom.questdb_repair')

TABLES = ('value', 'calibration_log')

# QuestDB may notice the damage only a while after the start
CHECKS = 30
CHECK_INTERVAL = 10.0   # [s]

SETTLE_POLLS = 10
SETTLE_INTERVAL = 1.0   # [s]
MAX_SKIPS = 5           # per table and check
MIN_DISK_FREE = 100 * 1024 * 1024

_started = False
_start_lock = Lock()


def _state(conn: Any, table: str) -> tuple[bool, int, int] | None:
    """ (suspended, last applied entry, last written entry), None if there
        is no such table
    """
    return conn.execute('SELECT suspended, writerTxn, sequencerTxn FROM wal_tables() '
                        f"WHERE name = '{table}'").fetchone()


def _resume(conn: Any, table: str, from_txn: int | None = None) -> tuple[bool, int, int]:
    """ resume, then wait until all is applied, or the table is suspended again
    """
    conn.execute(f'ALTER TABLE {table} RESUME WAL'
                 + (f' FROM TXN {from_txn}' if from_txn is not None else ''))
    for _ in range(SETTLE_POLLS):
        sleep(SETTLE_INTERVAL)
        state = _state(conn, table)
        if state[0] or state[1] >= state[2]:
            break
    return state


def _next_intact(conn: Any, table: str, applied: int, before: datetime) -> int | None:
    """ The damage is at the end of the WAL segment that was in use when power
        failed; QuestDB begins a new one after a restart. So continue there.
        Entries written since `before` are never skipped: if those fail, it
        wasn't the power cut.
    """
    columns = f"SELECT sequencerTxn, timestamp, walId, segmentId FROM wal_transactions('{table}') "
    damaged = conn.execute(columns + f'WHERE sequencerTxn = {applied + 1}').fetchone()
    if not damaged:
        return None
    intact = conn.execute(columns + f'WHERE sequencerTxn > {applied + 1} AND '
                          f'(walId != {damaged[2]} OR segmentId != {damaged[3]}) '
                          'ORDER BY sequencerTxn LIMIT 1').fetchone()
    if not intact:
        return None
    last = conn.execute(columns + f'WHERE sequencerTxn = {intact[0] - 1}').fetchone()
    return intact[0] if last and last[1] < before else None


def repair_table(conn: Any, table: str, before: datetime) -> bool:
    """ resume a suspended table, skip damaged entries only if there's no
        other way. Returns True if the table is fine (again).
    """
    state = _state(conn, table)
    if not state or not state[0]:
        return True

    log.warning('QuestDB table %r is damaged (suspended), probably after a power cut'
                ' - repairing', table)
    state = _resume(conn, table)

    for _ in range(MAX_SKIPS):
        if not state[0]:
            break
        if disk_usage('.').free < MIN_DISK_FREE:
            log.error('QuestDB table %r stays suspended: disk is full', table)
            return False
        intact = _next_intact(conn, table, state[1], before)
        if intact is None:
            break
        log.error('QuestDB table %r: dropped %d damaged entries, their data is lost',
                  table, intact - state[1] - 1)
        state = _resume(conn, table, intact)

    if state[0]:
        log.error('QuestDB table %r could not be repaired, history is not recorded', table)
        return False

    # QuestDB tends to pause after skipping, another resume gets it going
    if state[1] < state[2]:
        state = _resume(conn, table)
    log.warning('QuestDB table %r repaired, recording history again', table)
    return not state[0]


def _watch(conn_str: str, before: datetime) -> None:
    for _ in range(CHECKS):
        try:
            with pg.connect(conn_str, autocommit=True) as conn:
                if not all([repair_table(conn, table, before) for table in TABLES]):
                    return      # needs a human, don't repeat the messages
        except Exception as ex:
            log.warning('QuestDB check failed: %r', ex)
        sleep(CHECK_INTERVAL)


def start_repair(conn_str: str) -> None:
    """ check and repair in the background during the first minutes, once per
        process. Never delays or prevents aquaPi's start.
    """
    global _started  # pylint: disable=W0603
    with _start_lock:
        if _started:
            return
        _started = True
    # QuestDB's timestamps are naive UTC
    before = datetime.now(timezone.utc).replace(tzinfo=None)
    Thread(name='QuestDBrepair', target=_watch, args=(conn_str, before), daemon=True).start()
