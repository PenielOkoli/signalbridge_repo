"""Deterministic point-in-time research metrics. All returns are percentage points."""
from dataclasses import dataclass, asdict
from decimal import Decimal as D
from hashlib import sha256
from statistics import median
import json

MINUTE = 60000
STEP = 5 * MINUTE
HOUR = 60 * MINUTE
DAY = 24 * HOUR
VERSION = "3.0"
GROUPS = ("Participation", "Momentum", "Structure", "Positioning",
          "Liquidity", "Confirmation", "Emerging")
DEFAULT = (25, 20, 15, 15, 10, 10, 5)


@dataclass(frozen=True)
class Policy:
    limit: int = 60
    floor: int = 1000000
    emerging_floor: int = 50000
    spread: int = 20
    emerging_spread: int = 60
    threshold: int = 55
    cooldown: int = 60
    expiry: int = 20
    weights: tuple = DEFAULT

    def __post_init__(self):
        if (not 1 <= self.limit <= 100 or not 1 <= self.threshold <= 100
                or not 1 <= self.emerging_floor <= self.floor <= 10**12
                or not 1 <= self.spread <= self.emerging_spread <= 500
                or not 1 <= self.cooldown <= 1440 or not 5 <= self.expiry <= 1440
                or len(self.weights)!=7 or sum(self.weights)!=100 or min(self.weights)<0
                or self.weights[3]==100):
            raise ValueError("Invalid scanner policy")

    @property
    def version(self):
        return "p1-" + sha256(json.dumps(asdict(self),sort_keys=True).encode()).hexdigest()[:12]


def dec(x):
    return D(x) if x is not None else None


def ratio(a,b):
    return a/b if a is not None and b else None


def change(a,b):
    return (a-b)/b*100 if a is not None and b else None


def funding(rate,minutes):
    return ratio(dec(rate)*48000,dec(minutes)) if rate is not None else None


def features(bars, edge):
    # bars keyed by UTC opening time. No positional shifts across missing observations.
    b = [bars.get(edge-i*STEP) for i in range(1,50)]
    def col(i,k):
        return b[i][k] if b[i] else None

    m = {}
    for n,k in ((1,"5m"),(3,"15m"),(12,"1h"),(48,"4h")):
        m["return_"+k] = change(col(0,"c"),col(n,"c"))
    previous = change(col(3,"c"),col(6,"c"))
    r = m["return_15m"]
    m["momentum_acceleration"] = r-previous if previous is not None and r is not None else None
    for k,key in (("v","relative_volume"),("q","turnover_ratio")):
        past = [col(i,k) for i in range(1,21)]
        complete = col(0,k) is not None and None not in past
        m[key] = ratio(col(0,k),median(past)) if complete else None
        prefix="volume" if k=="v" else "turnover"
        m[prefix+"_5m"]=col(0,k)
        m[prefix+"_median20"]=median(past) if complete else None
        if k=="v":
            m["percentile"] = sum(x<col(0,k) for x in past)*5 if complete else None
            m["acceleration"] = ratio(col(0,k),col(1,k))
            m["sustained"] = (all(col(i,k)>=median(past)*D("1.5") for i in range(3))
                              if m[key] is not None else None)
        else:
            m["turnover_acceleration"] = ratio(col(0,k),col(1,k))
    m.update(structure=None, compression=None, consolidation=None, range_ratio=None,
             ceiling=None, floor=None, wick=None)
    if all(b[:21]):
        x = b[0]
        sizes = [r["h"]-r["l"] for r in b[:21]]
        high = max(r["h"] for r in b[1:21])
        low = min(r["l"] for r in b[1:21])
        m.update(ceiling=high, floor=low, range_ratio=ratio(sizes[0],median(sizes[1:])),
                 consolidation=high<=low*D("1.03"),
                 compression=median(sizes[1:6])<median(sizes[6:])*D(".7"),
                 wick=ratio(sizes[0]-abs(x["c"]-x["o"]),sizes[0]))
        state = "inside range"
        if x["c"]>high:
            state = "breakout"
        elif x["c"]<low:
            state = "breakdown"
        elif x["h"]>high or x["l"]<low:
            state = "wick only"
        if b[21]:
            old_high = max(r["h"] for r in b[2:22])
            old_low = min(r["l"] for r in b[2:22])
            if b[1]["c"]>old_high:
                if x["c"]<=old_high:
                    state = "failed breakout"
                elif x["l"]<=old_high*D("1.003"):
                    state = "potential bullish retest"
            elif b[1]["c"]<old_low:
                if x["c"]>=old_low:
                    state = "failed breakdown"
                elif x["h"]>=old_low*D(".997"):
                    state = "potential bearish retest"
        m["structure"] = state
    return m


# Explicit, reviewable identity assumptions. No generic prefix stripping or ticker fallback.
ASSETS = {base:(base,1) for base in ("BTC","ETH","SOL","XRP","DOGE","ADA","AVAX",
                                     "LINK","LTC","BCH","BNB","DOT","PEPE","SHIB","SUI")}
ASSETS.update({"1000PEPE":("PEPE",1000),"1000SHIB":("SHIB",1000)})


def identity(row):
    if row["venue"] not in ("Bybit","MEXC") or row["quote"]!="USDT":
        return None
    suffix = "_USDT" if (row["venue"],row["kind"])==("MEXC","perp") else "USDT"
    if row["symbol"] != row["base"]+suffix:
        return None
    return ASSETS.get(row["base"])


def gap(a,b,basis=False):
    if not b or not identity(a) or not identity(b) or identity(a)[0]!=identity(b)[0]:
        return None
    if basis:
        if a["venue"]!=b["venue"] or (a["kind"],b["kind"])!=("perp","spot"):
            return None
    elif a["venue"]==b["venue"] or a["kind"]!=b["kind"]:
        return None
    if any(not x.get("source") or not x.get("last") or x.get("invalid") for x in (a,b)):
        return None
    if any(abs(a[k]-b[k])>30000 for k in ("source","received")):
        return None
    return change(D(a["last"])/identity(a)[1],D(b["last"])/identity(b)[1])


def screen(x,now,p):
    reasons = []
    def invalid(reason):
        reasons.append(reason)
    if not x["active"]:
        invalid("Inactive or delisted")
    if (x["venue"] not in ("Bybit","MEXC") or x["kind"] not in ("perp","spot")
            or x["quote"]!="USDT"):
        invalid("Unsupported product")
    if (x["venue"],x["kind"])==("MEXC","perp") and not (dec(x.get("multiplier")) or 0)>0:
        invalid("Unknown contract size")
    if x.get("error") or not x.get("last") or D(x["last"])<=0:
        invalid("Invalid last observation")
    if x.get("listed") and x["listed"]>now:
        invalid("Listing time in the future")
    if not x.get("source") or not x.get("received"):
        invalid("Timestamp missing")
    elif (not 0<=now-x["source"]<=75000 or not 0<=now-x["received"]<=75000
          or x["source"]>x["received"]+10000):
        invalid("Stale or misaligned quote")
    x["invalid"] = reasons
    x["recent"] = None if not x.get("listed") else 0<=now-x["listed"]<=30*DAY
    x["first"] = 0<=now-x["seen"]<=DAY
    amount = dec(x.get("turnover"))
    early = x["recent"] or (x["recent"] is None and amount is not None and amount<p.floor)
    x["emerging"] = bool(early)
    x["bps"] = ratio(dec(x.get("spread")),dec(x.get("last")))
    if x["bps"] is not None:
        x["bps"] *= 10000
    flags = []
    if amount is None:
        flags.append("Turnover missing")
    elif amount < (p.emerging_floor if early else p.floor):
        flags.append("Low liquidity")
    if (x["bps"] is None or x["bps"]<0 or not x.get("bid") or not x.get("ask")
            or D(x["bid"])<=0 or D(x["ask"])<D(x["bid"])):
        flags.append("Invalid spread")
    elif x["bps"]>(p.emerging_spread if early else p.spread):
        flags.append("Excessive spread")
    x["limits"] = flags
    x["rate"] = funding(x.get("funding"),x.get("interval")) if x["kind"]=="perp" else None
    return x


def unit(x):
    return min(D(1),max(D(0),x))


def model(m,kind,p):
    rv,r,rs = m["relative_volume"],m["return_1h"],m["btc_relative"]
    structure = m["structure"]
    components = {
        "Participation": unit((rv-1)/3) if rv is not None else None,
        "Momentum": (unit(abs(r)/4)*D(".75") +
                     (unit(abs(rs)/3)*D(".25") if rs is not None and rs*r>0 else D(0))
                     if r is not None else None),
        "Structure": (D(1) if structure in ("breakout","breakdown") else
                      D(".6") if "retest" in structure else D(".25") if m["compression"] else D(0))
                     if structure else None,
        "Positioning": unit(abs(m["oi_change"])/10) if m["oi_change"] is not None else None,
        "Liquidity": unit(m["spread_improvement"]/50) if m["spread_improvement"] is not None else None,
        "Confirmation": m["confirmation"],
        "Emerging": D(bool(m["recent"] or m["new_venue"])) if
                     m["recent"] is not None or m["new_venue"] else None,
    }
    weights = dict(zip(GROUPS,p.weights))
    if kind=="spot":
        del weights["Positioning"]
    total = sum(weights.values())
    scores = {k: (components[k]*v*100/total).quantize(D(".01"))
              if components[k] is not None else None for k,v in weights.items()}
    score = min(D(100),sum((v for v in scores.values() if v is not None),D(0)))
    return scores,score


def evaluate(x,now,p,other=None,spot=None,btc=None):
    m = dict(x["metrics"])
    pro, con, risks = [], [], {}
    missing = list(x.get("missing",[]))
    def flag(reason,level):
        risks[reason] = level

    for reason in x["invalid"] + x["limits"]:
        flag(reason,90)
    old = x.get("prior") or {}
    prior_price = dec(old.get("price"))
    move = change(dec(x.get("last")),prior_price)
    m.update(recent=x["recent"],first_seen=x["first"],new_venue=x.get("new_venue"),
             spread_bps=x["bps"],depth=dec(x.get("depth")),rate=x["rate"],
             oi_change=change(dec(x.get("oi")),dec(old.get("oi"))),
             funding_change=x["rate"]-dec(old["rate"]) if x["rate"] is not None
                            and old.get("rate") is not None else None,
             spread_improvement=change(x["bps"],dec(old.get("spread"))),
             sampled_move=move,price_gap=gap(x,other),basis=gap(x,spot,True),
             btc_relative=None,activity_gap=None,funding_gap=None,volume_gap=None,
             confirmation=None)
    if m["spread_improvement"] is not None:
        m["spread_improvement"] *= -1
        if m["spread_improvement"]>=20:
            pro.append("Quoted spread narrowed over the sample window")
    r = m["return_1h"]
    direction = "neutral" if r is None or not r else "bullish" if r>0 else "bearish"
    if r:
        pro.append(f"Closed hourly move {r:+.2f}%")
        if m["return_15m"] is not None and m["return_15m"]*r<0:
            con.append("The last 15 minutes run against the hourly move")
    if btc and r is not None and btc["metrics"]["return_1h"] is not None:
        m["btc_relative"] = r-btc["metrics"]["return_1h"]
        if m["btc_relative"]*r<0:
            con.append("Relative strength versus BTC opposes the hourly move")
    rv = m["relative_volume"]
    if m["price_gap"] is not None:
        peer = other["metrics"]
        if abs(m["price_gap"])>=2:
            flag("Large venue price difference",80)
        if x["rate"] is not None and other["rate"] is not None:
            m["funding_gap"] = x["rate"]-other["rate"]
        if rv is not None and peer["relative_volume"] is not None:
            m["volume_gap"] = rv-peer["relative_volume"]
        if m["turnover_ratio"] is not None and peer["turnover_ratio"] is not None:
            m["activity_gap"] = m["turnover_ratio"]-peer["turnover_ratio"]
        if r is not None and peer["return_1h"] is not None:
            aligned = r*peer["return_1h"]>0
            m["confirmation"] = D(aligned and abs(m["price_gap"])<1)
            if m["confirmation"]:
                pro.append("Aligned hourly direction on the other venue")
            elif not aligned and r:
                con.append("The other venue does not confirm the move")
    if m["basis"] is not None and abs(m["basis"])>=2:
        flag("Large spot–perpetual basis",80)
    if rv is not None and rv>=2:
        pro.append(f"Volume is {rv:.2f}× its prior median")
        if not m["sustained"]:
            flag("Unconfirmed volume spike",45)
        if m["return_5m"] is not None and abs(m["return_5m"])<D(".2"):
            con.append("High participation with little price movement")
    if m["return_5m"] is not None and abs(m["return_5m"])>=2 and rv is not None and rv<1:
        con.append("Price moved on below-median volume")
    if m["turnover_ratio"] is not None and m["turnover_ratio"]>=3:
        pro.append("Completed candle turnover is unusually high")
    if m["turnover_acceleration"] is not None and m["turnover_acceleration"]>=2:
        pro.append("Completed turnover at least doubled from the previous interval")
    if m["structure"] in ("wick only","failed breakout","failed breakdown"):
        con.append("The range move did not hold")
    elif m["structure"] and m["structure"]!="inside range":
        pro.append(m["structure"].capitalize())
        if (r and (("breakout" in m["structure"] and r<0) or
                   ("breakdown" in m["structure"] and r>0))):
            con.append("Closing range signal opposes hourly direction")
    if m["range_ratio"] is not None and m["range_ratio"]>=2:
        pro.append("Volatility expanded versus the prior median")
        if m["wick"] is not None and m["wick"]>=D(".7"):
            flag("Unusually long wick",65)
    if m["recent"]:
        pro.append("Venue listing within 30 days")
    if m["first_seen"]:
        pro.append("First observed locally within one day")
    if m["new_venue"]:
        pro.append("Recently observed on an additional venue")
    if m["depth"] is not None and m["depth"]<1000:
        flag("Limited top-of-book liquidity",75)
    if m["return_5m"] is not None and abs(m["return_5m"])>=5:
        flag("Sudden extreme move",85)
    if (r and abs(r)>=10) or (m["return_4h"] and abs(m["return_4h"])>=20):
        flag("Excessive extension",80)
    if x["rate"] is not None and abs(x["rate"])>=D(".1"):
        flag("Extreme normalized funding",65)
        if move and move*x["rate"]<0 and abs(move)>=1:
            flag("Potential long squeeze" if move<0 else "Potential short squeeze",70)
    if m["oi_change"] is not None and move is not None:
        if m["oi_change"]>=3:
            pro.append("Open interest expanded as price " + ("rose" if move>0 else "fell" if move<0 else "held"))
        elif m["oi_change"]<=-3 and move:
            con.append("Open interest fell during the price move")

    required = ["relative_volume","return_1h","structure","return_4h","return_24h",
                "return_5m","return_15m"]
    checks = required+["turnover_ratio","btc_relative","spread_improvement","depth","confirmation",
                       "recent","acceleration","momentum_acceleration","spread_bps"]
    if x["kind"]=="perp":
        checks += ["oi_change","rate","funding_change","basis","funding_gap"]
    absent = [key for key in checks if m[key] is None]
    missing.extend(absent)
    if missing:
        flag("Incomplete data",25)
    warm = any(key in absent for key in required)
    risk = max(risks.values(),default=0)
    reject = [key for key,val in risks.items() if val>=65]
    scores,score = model(m,x["kind"],p)
    if reject:
        status = "Rejected"
    elif warm:
        status = "Warming up"
    elif score>=p.threshold and direction!="neutral":
        status = "Newly detected"
    else:
        status = "Watching"
    priority = {"Rejected":"Risk review","Warming up":"Await history","Watching":"Monitor",
                "Newly detected":"High" if score>=75 else "Review"}[status]
    return dict(metrics=m,score=score,components=scores,priority=priority,risk=risk,
                completeness=round(100*(len(checks)-len(absent))/len(checks)),
                direction=direction,support=pro,contrary=con,risks=risks,missing=missing,
                rejected=reject,status=status,warm=warm,
                invalidation=["Recheck after the next close or a liquidity deterioration.",
                              "A close back inside the prior range invalidates a range break.",
                              "Stale quotes remove this instrument from current rankings."])
