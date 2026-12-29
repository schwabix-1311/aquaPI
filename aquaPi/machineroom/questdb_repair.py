#!/usr/bin/env python3
""" Automatic repair of QuestDB tables after a power cut.

    QuestDB first writes new rows to a write-ahead log (WAL), then applies
    them to the table. If power fails, the last few entries of the WAL may be
    damaged. QuestDB then suspends the table: rows are still accepted, but
    never show up, until someone resumes it by SQL.
"""

import logging
from itertools import count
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

# _next_intact: nothing was written since the restart yet
NOT_YET = -1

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


def _next_intact(conn: Any, table: str, applied: int, start_txn: int) -> int | None:
    """ The damage is at the end of the WAL segment that was in use when power
        failed; QuestDB begins a new one after a restart. So continue there,
        or return NOT_YET if there is none so far.
        Entries after `start_txn` (the last one when aquaPi started) are never
        skipped: if those fail, it wasn't the power cut. Don't compare times
        instead: a Pi's clock is wrong after a power cut until it's online.
    """
    columns = f"SELECT sequencerTxn, walId, segmentId FROM wal_transactions('{table}') "
    damaged = conn.execute(columns + f'WHERE sequencerTxn = {applied + 1}').fetchone()
    if not damaged or applied >= start_txn:
        return None
    intact = conn.execute(columns + f'WHERE sequencerTxn > {applied + 1} AND '
                          f'(walId != {damaged[1]} OR segmentId != {damaged[2]}) '
                          'ORDER BY sequencerTxn LIMIT 1').fetchone()
    if not intact:
        return NOT_YET
    return intact[0] if intact[0] - 1 <= start_txn else None


def repair_table(conn: Any, table: str, start_txn: int) -> bool | None:
    """ resume a suspended table, skip damaged entries only if there's no
        other way. Returns True if the table is fine (again), None if this
        must be repeated once there are new entries.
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
        intact = _next_intact(conn, table, state[1], start_txn)
        if intact is None:
            break
        if intact == NOT_YET:
            log.warning('QuestDB table %r: repair continues with the next new value', table)
            return None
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


def _watch(conn_str: str, start_txns: dict[str, int]) -> None:
    waiting: dict[str, int] = {}    # table: last entry, repair once there are more
    for check in count():
        if check >= CHECKS and not waiting:
            return
        try:
            with pg.connect(conn_str, autocommit=True) as conn:
                for table in TABLES:
                    state = _state(conn, table)
                    if state and state[2] == waiting.get(table):
                        continue
                    waiting.pop(table, None)
                    result = repair_table(conn, table, start_txns.get(table, 0))
                    if result is False:
                        return      # needs a human, don't repeat the messages
                    if result is None and state:
                        waiting[table] = state[2]
        except Exception as ex:
            log.warning('QuestDB check failed: %r', ex)
        sleep(CHECK_INTERVAL)


def start_repair(conn: Any, conn_str: str) -> None:
    """ check and repair in the background during the first minutes, once per
        process. Never prevents aquaPi's start. Call it before anything is
        written.
    """
    global _started  # pylint: disable=W0603
    with _start_lock:
        if _started:
            return
        _started = True
    start_txns = {}
    try:
        for table in TABLES:
            state = _state(conn, table)
            if state:
                start_txns[table] = state[2]
    except Exception as ex:
        log.warning('QuestDB check failed: %r', ex)
    Thread(name='QuestDBrepair', target=_watch, args=(conn_str, start_txns), daemon=True).start()
