"""Build local research packets only from scan data and time-bounded public caches."""
import hashlib
import json
import re
import sqlite3
from decimal import Decimal, InvalidOperation

from . import fundamentals as fund
from .research import ACTIVE
from .asset_class import supported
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
    group=supported(x,at)
    if group!='Crypto':
        blockers.append(group+' · outside reviewed crypto list')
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
            frames[name]['regime']=select(frame.get('regime') or {},'label structure volatility conflict ratio')
            for side in ('highs','lows'):
                frames[name]['regime'][side]=confirmed((frame.get('regime') or {}).get(side),frame['end'])
    if report.get('pending') or report.get('rejected'):
        blockers.append('Pending or rejected assessment')
    metrics=select(report.get('metrics') or {},'return_5m return_15m return_1h return_4h return_24h btc_relative relative_volume turnover_ratio spread_bps depth oi_change rate basis price_gap structure ceiling floor sustained wick range_ratio sampled_move spread_improvement funding_gap confirmation volume_5m volume_median20 turnover_5m turnover_median20')
    if any(metrics[k] is None for k in CORE):
        blockers.append('Core metrics missing')
    news=[]
    for item in headlines:
        h=dict(item)
        if at-7*DAY <= h['seen'] <= at and at-7*DAY <= (h.get('published') or h['seen']) <= at:
            news.append(dict(select(h,'source published seen'),title=h['title'][:240]))
        if len(news)==5:
            break
    reason,asset=candidate(x['symbol'],at,root) if group=='Crypto' else ('Crypto lookup skipped',None)
    if group!='Crypto':
        metrics['btc_relative']=None
        news=[]
        pulse=None
    prior=None
    if previous and previous.get('as_of',at)<at and all(
        previous.get('instrument',{}).get(k)==x[k] for k in ('symbol','kind','venue')):
        prior=select(previous,'as_of score risk completeness direction')
    packet=dict(schema=1,asset_class=group,scan=select(report,'as_of event config version status direction score risk completeness missing support contrary rejected invalidation'),
        market=select(x,'symbol venue kind source received last turnover oi funding interval corroboration'),
        metrics=metrics,technical=frames,previous=prior,review=review(metrics,frames),
        hype=select(report.get('hype') or {},'level score available'),
        unverified_headlines=news,unverified_coingecko=asset,identity=reason,
        discussion=select(pulse,'count authors tone opposed concentrated rising prior') if pulse and pulse.get('label')=='$'+x['symbol'][:-4].rstrip('_') else None)
    raw=json.dumps(packet,sort_keys=True,separators=(',',':'),allow_nan=False)
    return dict(data=packet, fingerprint=hashlib.sha256(raw.encode()).hexdigest(),blockers=blockers)


def confirmed(points, end):
    eligible = [p for p in points or [] if isinstance(p,dict)
                and type(p.get('confirmed_close')) is int
                and 0 < p['confirmed_close'] <= end and positive(p.get('price'))]
    return [select(p,'price confirmed_close') for p in
            sorted(eligible,key=lambda p:p['confirmed_close'])[-2:]]


def number(value):
    try:
        x=Decimal(str(value))
        return x if x.is_finite() and abs(x)<Decimal('1e12') else None
    except InvalidOperation:
        return None


def review(metrics, frames):
    rows=[]
    for name in ('5m','1h'):
        f=frames.get(name)
        if not f:
            continue
        rg=f['regime']
        trend=f.get('trend') or 'unknown'
        swings=rg.get('structure') or 'unknown'
        distance=number(f.get('distance'))
        detail=f"{name} closed bars · EMA order {trend} · swings {swings}"
        if distance is not None:
            detail+=f" · EMA 21 distance {distance:.2f} ATR"
        if rg.get('conflict') is True:
            detail+=" · conflicting trend and swings"
        rows.append(detail)
    h,q=(number(metrics.get(k)) for k in ('return_1h','return_4h'))
    if h is not None and q is not None:
        rows.append(f"Closed returns · 1h {h:+.2f}% · 4h {q:+.2f}%"+
                    (" · opposite directions across overlapping windows" if h*q<0 else ""))
    a,b=(number(metrics.get(k)) for k in ('sampled_move','oi_change'))
    if a is not None and b is not None:
        rows.append(f"Same quote interval · price {a:+.2f}% · open interest {b:+.2f}%. Position direction is unknown.")
    rv=number(metrics.get('relative_volume'))
    move=number(metrics.get('return_5m'))
    if rv is not None and rv>=10 and move is not None and abs(move)<=Decimal('0.25'):
        rows.append("Volume anomaly · at least 10× median with a 5m move within ±0.25%. Check the baseline and turnover before inferring participation.")
    if a is not None and b is not None and b<=-3 and a>0:
        rows.append("Rising sampled price with falling open interest is compatible with position closures. Short covering is unconfirmed.")
    high,low=metrics.get('ceiling'),metrics.get('floor')
    state=metrics.get('structure')
    rule="No precise range failure test is supported. Reassess on the next completed 5m candle."
    if ('5m' in frames and state in ('breakout','breakdown') and positive(high)
            and positive(low) and Decimal(str(high))>Decimal(str(low))):
        up=state=='breakout'
        level=high if up else low
        side='at or below' if up else 'at or above'
        rule=(f"The {state} fails on a subsequent completed 5m close {side} {level} USDT "
              f"(prior 20-bar {'high' if up else 'low'}). A wick or live quote alone does not qualify. "
              "This tests the original range break only.")
    return dict(observations=rows,rule=rule)
