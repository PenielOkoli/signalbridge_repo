"""Read-only, provider-ID based asset review."""
import re
import sqlite3
from .fundamentals import ROOT, DAY, connect, number, CATEGORIES


def ratio(a,b):
    return a/b if a is not None and b else None


def context(params,now,root=ROOT):
    q = params.get("q","").strip().upper()
    order = params.get("order","cap")
    page = params.get("page","1")
    if (not re.fullmatch(r"[A-Z0-9 ._-]{0,100}",q) or order not in ("cap","small","volume","fdv")
            or not re.fullmatch("[1-9][0-9]?",page)):
        raise ValueError
    page = int(page)
    result = dict(q=q,order=order,page=page,more=False,assets=[],run=None,seen=None,
                  now=now,unavailable=False,unlocks=[],total=0)
    try:
        with connect(root) as db:
            if db is None:
                return result
            result["run"] = db.execute("SELECT * FROM runs WHERE t<=? ORDER BY t DESC LIMIT 1",(now,)).fetchone()
            seen = db.execute("SELECT max(seen) FROM assets WHERE seen<=?",(now,)).fetchone()[0]
            result["seen"] = seen
            if not seen:
                return result
            result["unlocks"] = db.execute("SELECT * FROM unlocks WHERE due>? AND added<=? ORDER BY due LIMIT 30",
                                           (now,now)).fetchall()
            prior = db.execute("SELECT max(seen) FROM assets WHERE seen BETWEEN ? AND ?",
                               (seen-7*DAY-7200000,seen-7*DAY)).fetchone()[0]
            history = dict(db.execute("SELECT id,circ FROM assets WHERE seen=?",(prior,)))
            assets = []
            for row in db.execute("SELECT * FROM assets WHERE seen=?",(seen,)):
                x = dict(row)
                x["category"] = CATEGORIES.get(x["id"],"Unclassified")
                if q and not any(q in x[k].upper() for k in ("name","symbol","id","category")):
                    continue
                for k in ("cap","fdv","volume","circ","supply","maximum"):
                    x[k] = number(x[k]) if x[k] is not None else None
                x["multiple"] = ratio(x["fdv"],x["cap"])
                x["turnover"] = ratio(x["volume"],x["cap"])
                prev = history.get(x["id"])
                growth = ratio(x["circ"],number(prev)) if prev else None
                x["growth"] = growth-1 if growth is not None else None
                x["float_share"] = ratio(x["circ"],x["maximum"])
                x["flags"] = []
                if x["multiple"] is not None and x["multiple"]>=2:
                    x["flags"].append("FDV ≥ 2× cap")
                if x["float_share"] is not None and x["float_share"]<number("0.5"):
                    x["flags"].append("Below 50% of maximum circulating")
                if x["float_share"] is not None and x["float_share"]>1:
                    x["flags"].append("Supply conflict")
                if not x["maximum"]:
                    x["flags"].append("Maximum unknown")
                assets.append(x)
            field = {"small":"cap","cap":"cap","fdv":"multiple","volume":"turnover"}[order]
            assets.sort(key=lambda x:(x[field] is None,(x[field] or 0)*(1 if order=="small" else -1),x["id"]))
            result.update(total=len(assets),more=len(assets)>25*page,assets=assets[(page-1)*25:page*25])
    except (OSError,sqlite3.Error,ValueError):
        result["unavailable"] = True
    return result
