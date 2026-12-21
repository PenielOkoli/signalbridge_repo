"""Owner-only, read-only discovery projections. No scanner import or job creation."""
from contextlib import closing
import json
import re
import sqlite3
from urllib.parse import urlencode

from .market_store import APP_ID, ROOT, MarketStore
from .research import Research, ACTIVE, STEP

TABS = {"all":"Shortlist","active":"Active","pending":"Pending close","emerging":"Emerging","bullish":"Bullish",
        "bearish":"Bearish","volume":"Unusual volume","position":"Positioning",
        "breaks":"Range breaks","hype":"Hype watch","risk":"Risk warnings","rejected":"Rejected","day":"Last 24h","history":"History"}
SORTS = {"score":"Interest","risk":"Risk","coverage":"Completeness","time":"Most recent"}
METRICS = {
    "return_5m":"5m change (%)","return_15m":"15m change (%)","return_1h":"1h change (%)",
    "return_4h":"4h change (%)","return_24h":"Aligned 24h (%)","btc_relative":"1h vs BTC (pp)",
    "momentum_acceleration":"15m acceleration (pp)","relative_volume":"Volume / median (×)",
    "percentile":"Volume percentile","acceleration":"Volume / previous (×)",
    "turnover_ratio":"Turnover / median (×)","turnover_acceleration":"Turnover / previous (×)",
    "range_ratio":"Range / median (×)","ceiling":"Prior high","floor":"Prior low",
    "wick":"Wick fraction","spread_bps":"Spread (bp)","spread_improvement":"Spread narrowing (%)",
    "depth":"Smaller side depth (USDT)","sampled_move":"Sampled move (%)",
    "oi_change":"Open interest change (%)","rate":"Funding per 8h (%)",
    "funding_change":"Funding change (pp)","basis":"Perpetual vs spot (%)",
    "price_gap":"Other venue price gap (%)","funding_gap":"Other funding gap (pp)",
    "volume_gap":"Relative volume gap (×)","activity_gap":"Turnover ratio gap (×)"}


def chart(x,when):
    if not (ROOT/"markets.sqlite3").exists():
        return []
    MarketStore.check(ROOT)
    with closing(sqlite3.connect((ROOT/"markets.sqlite3").as_uri()+"?mode=ro",uri=True)) as market:
        market.execute("PRAGMA trusted_schema=OFF")
        if (market.execute("PRAGMA user_version").fetchone()[0]!=3 or
                market.execute("PRAGMA application_id").fetchone()[0]!=APP_ID):
            return []
        return [list(r) for r in market.execute("""SELECT t,o,h,l,c,v,complete FROM candles
              JOIN instruments USING(id) WHERE symbol=? AND venue=? AND kind=? AND frame='5m'
              AND complete AND available<=? AND t+?<=? ORDER BY t DESC LIMIT 60""",
              (x["symbol"],x["venue"],x["kind"],when,STEP,when))][::-1]


CURRENT = """ FROM events JOIN instruments USING(id)
    WHERE status!='Expired' AND expires>? AND json_extract(report,'$.instrument.source')>=?"""
ACTIVE_SQL = "status IN (?,?,?)"


from .asset_class import classify

def context(params,now):
    asset=params.get("asset","Crypto")
    if asset not in ("Crypto","Unverified","All"):
        raise ValueError
    tab = params.get("tab","all")
    history = tab in ("history","day")
    sort = params.get("sort","hype" if tab=="hype" else "time" if history else "score")
    q = params.get("q","").strip().upper()
    venue,kind = params.get("venue",""),params.get("kind","")
    page = params.get("page","1")
    uid = params.get("uid","")
    if (tab not in TABS or sort not in ({"hype",*SORTS} if tab=="hype" else SORTS) or venue not in ("Bybit","MEXC","")
            or kind not in ("perp","spot","") or not re.fullmatch("[A-Z0-9_]{0,40}",q)
            or not re.fullmatch("[1-9][0-9]{0,5}",page)
            or (uid and not re.fullmatch("[0-9a-f]{32}",uid))):
        raise ValueError
    def link(**extra):
        values = dict(asset=asset,q=q,tab=tab,venue=venue,kind=kind,sort=sort,page=page)
        values.update(extra)
        return "/discovery?"+urlencode(values)

    ctx = dict(asset=asset,classify=classify,summary=None,tabs=TABS,tab=tab,sort=sort,sorts=dict(SORTS,hype="Hype flags") if tab=="hype" else SORTS,kind=kind,venue=venue,
               q=q,now=now,history=history,link=link,page=int(page),labels=METRICS,detail=None)
    with Research.reader() as db:
        if db is None:
            return ctx
        db.execute("BEGIN")
        last = db.execute("SELECT summary FROM runs ORDER BY t DESC LIMIT 1").fetchone()
        if not last:
            return ctx
        summary = json.loads(last[0])
        from .readiness import rolling
        ctx["rolling"] = rolling(db,now)
        live_args = [now,now-75000]
        filters = ""
        values = []
        db.create_function("sb_group",3,classify,deterministic=True)
        group="coalesce(json_extract(report,'$.classification'),sb_group(venue,kind,symbol))"
        if asset!="All":
            filters=" AND "+group+"=?"
            values.append(asset)
        for field,value in (("kind",kind),("venue",venue)):
            if value:
                filters += " AND "+field+"=?"
                values.append(value)
        if q:
            filters += " AND instr(upper(symbol),?)>0"
            values.append(q)
        summary["scan_active"] = summary["active"]
        summary["active"] = db.execute("SELECT count(*)"+CURRENT+filters+" AND "+ACTIVE_SQL,
                                       [*live_args,*values,*ACTIVE]).fetchone()[0]
        ctx["hidden"] = db.execute("""SELECT symbol,venue,kind,expires,
            json_extract(report,'$.instrument.source') AS source
            FROM events JOIN instruments USING(id) WHERE """+ACTIVE_SQL+filters+
            """ AND (expires<=? OR json_extract(report,'$.instrument.source')<?)
            ORDER BY latest DESC LIMIT 5""",[*ACTIVE,*values,*live_args]).fetchall()
        ctx["trend"] = [json.loads(r[0]) for r in db.execute(
            "SELECT summary FROM runs ORDER BY t DESC LIMIT 5")][::-1]
        ctx.update(summary=summary,late=now-summary["completed"]>summary.get("interval",60)*2000+15000)
        if not uid:
            ctx['fresh_total']=db.execute("SELECT count(*)"+CURRENT+" AND "+ACTIVE_SQL,[*live_args,*ACTIVE]).fetchone()[0]
            ctx['fresh_crypto']=db.execute("SELECT count(*)"+CURRENT+" AND "+ACTIVE_SQL+" AND "+group+"='Crypto'",[*live_args,*ACTIVE]).fetchone()[0]
            ctx['daily']=db.execute("""SELECT count(distinct event),max(t) FROM snapshots
                WHERE cohort='discovery' AND t BETWEEN ? AND ?""",(now-86400000,now)).fetchone()
        if uid:
            row = db.execute("SELECT body FROM snapshots WHERE uid=?" if history else
                             "SELECT report,expires FROM events WHERE uid=?",(uid,)).fetchone()
            if not row:
                raise ValueError
            body = json.loads(row[0])
            previous = db.execute("""SELECT t,body FROM snapshots WHERE id=(
                SELECT id FROM """+("snapshots" if history else "events")+""" WHERE uid=?)
                AND t<? AND cohort!='baseline' ORDER BY t DESC LIMIT 1""",(uid,body["as_of"])).fetchone()
            ctx["previous"] = json.loads(previous["body"]) if previous else None
            point = uid if history else db.execute(
                "SELECT uid FROM snapshots WHERE event=? ORDER BY t DESC LIMIT 1",(uid,)).fetchone()
            point = point if history else point[0] if point else None
            outcomes = db.execute("SELECT * FROM outcomes WHERE snapshot=? ORDER BY minutes",(point,)).fetchall()
            return dict(ctx,detail=body,expires=None if history else row[1],outcomes=outcomes,bars=chart(body["instrument"],body["as_of"]))

        if history:
            # Keep archived bodies out of the listing. Fetch full evidence only for a selected point.
            sql = """SELECT uid,t AS moment,cohort AS state,symbol,kind,venue,
                   coalesce(json_extract(body,'$.classification'),sb_group(venue,kind,symbol)) AS class_label,
                   json_extract(body,'$.direction') AS direction,
                   CAST(json_extract(body,'$.score') AS REAL) AS interest,
                   json_extract(body,'$.risk') AS risk,json_extract(body,'$.completeness') AS coverage
                   FROM snapshots JOIN instruments USING(id) WHERE 1"""
        else:
            sql = """SELECT uid,latest AS moment,status AS state,symbol,kind,venue,direction,
                   coalesce(json_extract(report,'$.classification'),sb_group(venue,kind,symbol)) AS class_label,
                   score/100.0 AS interest,risk,json_extract(report,'$.hype.score') AS hype,json_extract(report,'$.completeness') AS coverage
                   """ + CURRENT
        if history:
            filters=filters.replace("json_extract(report,", "json_extract(body,")
            if tab=="day":
                filters+=""" AND snapshots.rowid IN (SELECT rid FROM (SELECT rowid AS rid, row_number() OVER (PARTITION BY event ORDER BY t DESC,rowid DESC) AS rn FROM snapshots WHERE cohort='discovery' AND t BETWEEN ? AND ?) WHERE rn=1)"""
                values.extend([now-86400000,now])
        sql += filters
        args = values if history else [*live_args,*values]
        criteria = {
            "active":ACTIVE_SQL,
            "hype":"json_extract(report,'$.hype.score')>0",
            "pending":"status='Pending close'",
            "emerging":"""(json_extract(report,'$.metrics.recent') OR json_extract(report,'$.metrics.first_seen')
                        OR json_extract(report,'$.metrics.new_venue') OR json_extract(report,'$.early'))""",
            "bullish":"direction='bullish'","bearish":"direction='bearish'",
            "volume":"CAST(json_extract(report,'$.metrics.relative_volume') AS REAL)>=2",
            "position":"kind='perp'","breaks":"json_extract(report,'$.metrics.structure')!='inside range'",
            "risk":"risk>=45","rejected":"status='Rejected'"}
        if tab in criteria:
            sql += " AND "+criteria[tab]
        if tab=="active":
            args.extend(ACTIVE)
        order = {"hype":"hype","time":"moment","score":"interest","risk":"risk","coverage":"coverage"}[sort]
        rows = db.execute(sql+" ORDER BY "+order+" DESC,uid LIMIT 31 OFFSET ?",
                          [*args,(int(page)-1)*30]).fetchall()
        return dict(ctx,rows=rows[:30],more=len(rows)>30)
