"""Read local snapshots. Only explicit owner actions update watchlist or detail demand."""
from decimal import Decimal
import json
import re
import sqlite3
from urllib.parse import urlencode

from .market_store import ROOT, MarketStore, FRAMES, clock, compare, quality

VIEWS = {"social":"Social pulse","fundamentals":"Token fundamentals","news":"News and events","discovery":"Opportunity discovery","markets":"Markets","watchlist":"Watchlist","comparison":"Exchange comparison",
         "quality":"Data quality","instrument":"Instrument"}
SORTS = {"turnover":"Highest turnover","native_pct":"Top gainers","losers":"Top losers",
         "listed":"Recently listed","last":"Last price","funding":"Funding","oi":"Open interest",
         "pair":"Symbol","received":"Last refresh","rolling":"Aligned 24h"}
VENUES = ("Bybit","MEXC")
KINDS = ("perp","spot")


def identifier(value):
    if not re.fullmatch("[1-9][0-9]{0,14}",value):
        raise ValueError
    return int(value)


def action(data):
    if set(data) != {"id","action","frame"}:
        raise ValueError
    ident = identifier(data["id"])
    MarketStore().action(ident,data["action"],data["frame"],clock())
    return f"/instrument?id={ident}&frame={data['frame']}"


def health(db,now):
    jobs = {(r["venue"],r["kind"],r["job"]):dict(r) for r in db.execute("SELECT * FROM health")}
    counts = {(v,k):(n,stale,partial) for v,k,n,stale,partial in db.execute("""
        SELECT venue,kind,count(*),sum(received<? OR source<?),
               sum(payload IS NULL OR error IS NOT NULL OR json_array_length(payload,'$.missing')>0)
        FROM instruments LEFT JOIN latest USING(id) WHERE active GROUP BY venue,kind""",
        (now-75000,now-75000))}
    stop = jobs.get(("Local","all","stopped"),{}).get("attempt",0)
    feeds = []
    for venue in VENUES:
        for kind in KINDS:
            tick = jobs.get((venue,kind,"ticks"),{})
            meta = jobs.get((venue,kind,"meta"),{})
            last = tick.get("success")
            total,stale,partial = counts.get((venue,kind),(0,0,0))
            stale = stale or 0
            if not tick or tick["attempt"]<=stop or now-tick["attempt"]>300000:
                state = "offline"
            elif not last:
                state = "unavailable"
            elif now-last>75000 or (total and stale==total):
                state = "stale"
            elif tick["error"] or meta.get("error") or stale or partial:
                state = "partial"
            else:
                state = "fresh"
            feeds.append(dict(venue=venue,kind=kind,state=state,success=last,
                              latency=tick.get("latency"),error=tick.get("error") or meta.get("error"),
                              metadata=meta.get("success"),total=total,stale=stale,partial=partial))
    return feeds,jobs


def summary():
    try:
        return cache_status()
    except (sqlite3.Error,OSError):
        # A refused or unavailable cache must not block owner recovery or settings.
        return dict(exchanges={v:"unavailable" for v in VENUES},data_source="unavailable")


def cache_status():
    if not (ROOT/"markets.sqlite3").exists():
        return {}
    with MarketStore().db() as db:
        feeds,_ = health(db,clock())
        exchanges = {}
        for v in VENUES:
            states = {f["state"] for f in feeds if f["venue"]==v}
            exchanges[v] = states.pop() if len(states)==1 else "partial"
        return dict(exchanges=exchanges,data_source="public cache" if db.execute(
            "SELECT 1 FROM latest WHERE payload IS NOT NULL LIMIT 1").fetchone() else "unavailable")


def fmt(value, scale=1, digits=10):
    if value is None:
        return "—"
    d = Decimal(value)*scale
    if d and abs(d)<Decimal(10)**-digits:
        return f"{d:.3E}"
    return f"{d:,.{digits}f}".rstrip("0").rstrip(".")


def read(db,now,ident=None):
    sql = """SELECT i.id,i.active,meta,payload,received,latency,error,w.id IS NOT NULL AS watched
             FROM instruments i LEFT JOIN latest USING(id) LEFT JOIN watchlist w USING(id)"""
    returns = MarketStore.rolling(db,now)
    for row in db.execute(sql+(" WHERE i.id=?" if ident else ""), (ident,) if ident else ()):
        item = json.loads(row["meta"])
        tick = json.loads(row["payload"]) if row["payload"] else {}
        item.update(tick)
        for k in ("last","source","native_pct","turnover","funding","oi","next_funding"):
            item.setdefault(k,None)
        item.update({k:row[k] for k in ("id","active","received","latency","error","watched")})
        item.update(rolling=returns.get(item["id"]),state=quality(item,now))
        item["age"] = max(0,(now-min(item["received"],item["source"] or now))//1000) if item["received"] else None
        yield item


def chart(db, ident, frame, now):
    item = next(read(db,now,ident),None)
    if not item:
        raise ValueError
    rows = db.execute("""SELECT t,o,h,l,c,v,complete FROM candles WHERE id=? AND frame=?
                        ORDER BY t DESC LIMIT 300""",(ident,frame)).fetchall()[::-1]
    step = FRAMES[frame][0]
    bars = [list(row) for row in rows]
    gaps = sum((b[0]-a[0])//step-1 for a,b in zip(bars,bars[1:]))
    if bars:
        gaps += max(0,now//step-bars[-1][0]//step-1)
    details = {job:dict(json.loads(payload),received=t) for job,payload,t in db.execute(
        "SELECT job,payload,received FROM details WHERE id=?",(ident,))}
    if "funding" in details:
        for k in ("interval","next_funding"):
            item[k] = details["funding"][k]
    return dict(item=item,bars=bars,step=step,gaps=gaps,details=details,frame=frame,frames=FRAMES)


def comparison(items):
    pairs = {}
    for row in items:
        if row["active"] and row["last"]:
            pairs.setdefault((row["pair"],row["kind"]),{})[row["venue"]] = row
    result = []
    for group in pairs.values():
        if len(group)==2:
            a,b = group["Bybit"],group["MEXC"]
            flags = compare(a,b)
            if "stale" in (a["state"],b["state"]):
                flags.append("stale")
            result.append((a,b,flags))
    return sorted(result,key=lambda x:(x[0]["rolling"] is None or x[1]["rolling"] is None,
                                      not x[2],-Decimal(x[0]["turnover"] or 0)))


from .asset_class import category, GROUPS

def context(view, params):
    if view=="social":
        from .social_store import context as social_context
        return social_context(params,clock())
    if view=="fundamentals":
        from .fundamental_views import context as fundamentals_context
        return dict(fundamentals_context(params,clock()),fmt=fmt)
    if view=="news":
        from .news_store import context as news_context
        return news_context(params,clock())
    if view=="discovery":
        from .discovery_views import context as discovery_context
        page = dict(discovery_context(params,clock()),fmt=fmt)
        if page.get("detail"):
            from .news_store import related
            detail = page["detail"]
            page["headlines"] = related(detail["instrument"]["symbol"],detail["as_of"])
            from .social_store import related as social_match
            page["pulse"] = social_match(detail["instrument"]["symbol"], detail["as_of"],
                                         (detail.get("metrics") or {}).get("return_1h"))
            from .evidence_pack import build
            page["packet"] = build(detail,page["headlines"],page["pulse"],page.get("previous"),
                                   page["now"],page["history"],page.get("expires"))
        return page
    store = MarketStore()
    now = clock()
    with store.db() as db:
        db.execute("BEGIN")
        feeds,jobs = health(db,now)
        result = dict(now=now,feeds=feeds,jobs=jobs,fmt=fmt,edge=now//3600000*3600000)
        if view=="instrument":
            frame = params.get("frame","1h")
            if frame not in FRAMES:
                raise ValueError
            return dict(result,**chart(db,identifier(params.get("id","")),frame,now))
        items = list(read(db,now))
    q = params.get("q","").strip()[:40]
    kind = params.get("kind","perp" if view in ("markets","comparison") else "")
    venue = params.get("venue","") if view!="comparison" else ""
    sort = params.get("sort","turnover")
    if (kind not in (*KINDS,"") or venue not in (*VENUES,"") or sort not in SORTS or
            not re.fullmatch("[a-zA-Z0-9_/.-]*",q)):
        raise ValueError
    if sort in ("native_pct","losers"):
        venue,kind = venue or "Bybit",kind or "perp"
    items = [i for i in items if (not venue or i["venue"]==venue) and (not kind or i["kind"]==kind)
             and (view!="watchlist" or i["watched"]) and (i["active"] or view in ("watchlist","quality"))
             and (q.upper().replace("_","").replace("/","") in (i["base"]+i["quote"]).upper())]
    asset=params.get("asset","")
    if asset and asset not in GROUPS:
        raise ValueError
    for item in items:
        item['asset_class']=category(item)
    if asset:
        items=[i for i in items if i['asset_class']==asset]
    key = "native_pct" if sort=="losers" else sort
    ascending = params.get("dir","asc" if sort in ("losers","pair") else "desc")=="asc"
    if view=="comparison":
        items = comparison(items)
    else:
        available = [i for i in items if i[key] is not None]
        missing = [i for i in items if i[key] is None]
        if key=="native_pct":
            available = [i for i in available if i["state"] in ("fresh","partial")
                         and not i["error"] and "inconsistent return" not in i["missing"]]
            missing = []
        items = sorted(available,key=lambda i:i[key] if key=="pair" else Decimal(i[key]),
                       reverse=not ascending)+missing
    total = len(items)
    page = min(identifier(params.get("page","1")),max(1,(total+29)//30))
    def link(**options):
        values=dict(asset=asset,q=q,kind=kind,venue=venue,sort=sort,dir="asc" if ascending else "desc")
        if "sort" in options:
            values["dir"] = "asc" if options["sort"]==sort and not ascending else "desc"
        values.update(options)
        return "/"+view+"?"+urlencode(values)
    return dict(result,items=items[30*(page-1):30*page],total=total,page=page,link=link,
                asset=asset,groups=GROUPS,q=q,kind=kind,venue=venue,sort=sort,sorts=SORTS)
