"""Offline reservation engine for a dedicated SQLite ledger, no network client."""
import hashlib
import re
from datetime import datetime
from zoneinfo import ZoneInfo

from .ai_plan import MODELS, USD, CEILING, TARGET

WAT = ZoneInfo("Africa/Lagos")


def route(*, fresh, complete, stage):
    if fresh is not True or complete is not True:
        return None
    return {'screen': 0, 'thesis': 1, 'critic': 2, 'conflict': 3, 'exception': 4}.get(stage)


def prepare(db):
    db.execute("""CREATE TABLE IF NOT EXISTS ai_holds(
        fingerprint TEXT PRIMARY KEY, month TEXT NOT NULL, model INTEGER NOT NULL,
        amount INTEGER NOT NULL CHECK(amount>=0), state TEXT NOT NULL,
        started INTEGER NOT NULL, latency INTEGER)""")
    db.execute("CREATE INDEX IF NOT EXISTS ai_month ON ai_holds(month,model)")


def reserve(db, evidence, model, inputs, outputs, *, enabled=False, allowances=None, budget=TARGET):
    """Use a separate autocommit connection. Inputs and outputs must be upper bounds."""
    if enabled is not True:
        return 'disabled', None
    if type(model) is not int or not 0 <= model < len(MODELS):
        return 'abstain', None
    if not isinstance(evidence, str) or not re.fullmatch('[a-f0-9]{64}', evidence):
        raise ValueError('Expected a canonical evidence digest')
    for value, limit in ((inputs,32000),(outputs,8192),(budget,CEILING)):
        if type(value) is not int or not 0 < value <= limit:
            raise ValueError('Invalid bound')
    m = MODELS[model]
    credit = (allowances or {}).get(m.provider, 0)
    if type(credit) is not int or not 0 <= credit <= CEILING:
        raise ValueError('Invalid provider allocation')
    ticket = hashlib.sha256(f'{evidence}/{m.name}'.encode()).hexdigest()
    charge = m.incoming * inputs + m.outgoing * outputs
    db.execute('BEGIN IMMEDIATE')
    try:
        now = datetime.now(WAT)
        month = now.strftime('%Y-%m')
        if db.execute('SELECT 1 FROM ai_holds WHERE fingerprint=?', (ticket,)).fetchone():
            return 'duplicate', None
        totals = dict(db.execute('SELECT model,sum(amount) FROM ai_holds WHERE month=? GROUP BY model',(month,)))
        provider = sum(v for k, v in totals.items() if MODELS[k].provider == m.provider)
        if charge > min(budget-sum(totals.values()), credit-provider,
                        m.cap*USD-totals.get(model,0)):
            return 'blocked', None
        db.execute('INSERT INTO ai_holds VALUES(?,?,?,?,?,?,NULL)',
                   (ticket,month,model,charge,'reserved',int(now.timestamp())))
        db.commit()
        return 'reserved', ticket
    finally:
        if db.in_transaction:
            db.rollback()


def settle(db, ticket, amount, latency):
    """Use None on ambiguous failures to keep the full hold. Record overruns in full."""
    if type(latency) is not int or latency < 0 or (
            amount is not None and (type(amount) is not int or amount < 0)):
        raise ValueError('Invalid usage')
    if db.in_transaction:
        raise ValueError('Separate connection required')
    with db:
        changed = db.execute("""UPDATE ai_holds SET amount=coalesce(?,amount),state=?,latency=?
            WHERE fingerprint=? AND state='reserved'""",
            (amount,'unknown' if amount is None else 'settled',latency,ticket))
        if changed.rowcount != 1:
            raise ValueError('Unknown or closed hold')
