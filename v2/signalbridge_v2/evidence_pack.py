"""Build local research packets only from scan data and time-bounded public caches."""
import hashlib
import json
import re
import sqlite3
from decimal import Decimal, InvalidOperation

from . import fundamentals as fund
from .research import ACTIVE
from .telemetry import CORE

DAY = 86400000


def select(row, keys):
    return {k: row.get(k) for k in keys.split()}


def candidate(symbol, at, root):
    match = re.fullmatch(r"([A-Z0-9]{2,25})_?USDT",symbol)
    if not match:
        return "Unsupported ticker", None
    try:
        with fund.connect(root) as db:
            if db is None:
                return "Cache unavailable", None
            rows = db.execute("""SELECT id,updated,seen,cap,fdv,volume FROM assets
                WHERE seen=(SELECT max(seen) FROM assets WHERE seen BETWEEN ? AND ?)
                AND symbol=? LIMIT 2""",(at-DAY,at,match[1])).fetchall()
            if len(rows)>1:
                return "Multiple ticker matches", None
            if rows and at-DAY <= rows[0]['updated'] <= rows[0]['seen'] <= at:
                return "Ticker match only · identity unverified", dict(rows[0])
            return "No recent match", None
    except (OSError,sqlite3.Error,ValueError,TypeError):
        return "Cache unavailable", None


def positive(x):
    try:
        v=Decimal(str(x))
        return v.is_finite() and v>0
    except InvalidOperation:
        return False


def build(report, headlines, pulse, previous, now, history, expires, root=fund.ROOT):
    at = report['as_of']
    x = report['instrument']
    blockers = []
    if history:
        blockers.append('Historical observation')
    if report.get('status') not in ACTIVE:
        blockers.append('Outside active discoveries')
    if not isinstance(expires,int) or expires<=now:
        blockers.append('Expired or unknown lifetime')
    source,received = x.get('source'),x.get('received')
    if not (type(source) is int and type(received) is int and
            now-75000 <= source <= received <= at <= now and positive(x.get('last'))):
        blockers.append('Invalid price or quote timing')
    frames = {}
    for name, step in [('5m',300000),('1h',3600000)]:
        frame = (report.get('technical') or {}).get('frames',{}).get(name,{})
        if frame.get('state')!='Ready' or frame.get('end')!=at//step*step or frame.get('latest_missing'):
            blockers.append(name+' window incomplete')
        else:
            frames[name]=select(frame,'end trend ema9 ema21 rsi atr atr_pct distance efficiency bandwidth')
            frames[name]['regime']=select(frame.get('regime') or {},'label structure volatility conflict')
    if report.get('pending') or report.get('rejected'):
        blockers.append('Pending or rejected assessment')
    metrics=select(report.get('metrics') or {},'return_5m return_15m return_1h return_4h return_24h btc_relative relative_volume turnover_ratio spread_bps depth oi_change rate basis price_gap structure')
    if any(metrics[k] is None for k in CORE):
        blockers.append('Core metrics missing')
    news=[]
    for item in headlines:
        h=dict(item)
        if at-7*DAY <= h['seen'] <= at and at-7*DAY <= (h.get('published') or h['seen']) <= at:
            news.append(dict(select(h,'source published seen'),title=h['title'][:240]))
        if len(news)==5:
            break
    reason,asset=candidate(x['symbol'],at,root)
    prior=None
    if previous and previous.get('as_of',at)<at and all(
        previous.get('instrument',{}).get(k)==x[k] for k in ('symbol','kind','venue')):
        prior=select(previous,'as_of score risk completeness direction')
    packet=dict(schema=1,scan=select(report,'as_of event config version status direction score risk completeness missing support contrary rejected invalidation'),
        market=select(x,'symbol venue kind source received last turnover oi funding interval'),
        metrics=metrics,technical=frames,previous=prior,
        hype=select(report.get('hype') or {},'level score available'),
        unverified_headlines=news,unverified_coingecko=asset,identity=reason,
        discussion=select(pulse,'count authors tone opposed concentrated rising prior') if pulse and pulse.get('label')=='$'+x['symbol'][:-4].rstrip('_') else None)
    raw=json.dumps(packet,sort_keys=True,separators=(',',':'),allow_nan=False)
    return dict(data=packet, fingerprint=hashlib.sha256(raw.encode()).hexdigest(),blockers=blockers)
