"""Pure adapters. All timestamps are milliseconds UTC, all market values Decimal."""
from decimal import Decimal, InvalidOperation

from .public_http import FRAMES, valid_symbol


def number(x, *, positive=False, signed=False):
    if x is None or isinstance(x, (float, bool)) or len(str(x)) > 64:
        return None
    try:
        value = Decimal(x)
    except (TypeError, InvalidOperation, ValueError):
        return None
    if (not value.is_finite() or abs(value.as_tuple().exponent) > 32
            or value.adjusted() > 30 or (not signed and value < 0) or (positive and value == 0)):
        return None
    return value


def price(x):
    return number(x, positive=True)


def stamp(x):
    value = number(x)
    if value and 946684800000 <= value < 4102444800000 and value == int(value):
        return int(value)


def multiply(a, b):
    if a is not None and b is not None:
        return a * Decimal(b)


def instrument(venue, kind, row):
    symbol = row.get("symbol")
    if not valid_symbol(venue, kind, symbol):
        return
    by = venue == "Bybit"
    perp = kind == "perp"
    base = row.get("baseCoin" if by or perp else "baseAsset")
    quote = row.get("quoteCoin" if by or perp else "quoteAsset")
    if not isinstance(base,str) or not base or quote != "USDT" or symbol != base + ("_" if perp and not by else "") + quote:
        return
    if perp and row.get("settleCoin") != "USDT":
        return
    multiplier = interval = None
    if by:
        if perp and row.get("contractType") != "LinearPerpetual":
            return
        active = row.get("status") == "Trading"
        lot = row.get("lotSizeFilter") or {}
        tick = price((row.get("priceFilter") or {}).get("tickSize"))
        step = price(lot.get("qtyStep" if perp else "basePrecision"))
        minimum = price(lot.get("minOrderQty"))
        listed = stamp(row.get("launchTime"))
        interval = price(row.get("fundingInterval")) if perp else None
    elif perp:
        if str(row.get("futureType")) != "1":
            return
        active = str(row.get("state")) == "0"
        multiplier = price(row.get("contractSize"))
        tick = price(row.get("priceUnit"))
        step = multiply(price(row.get("volUnit")), multiplier)
        minimum = multiply(price(row.get("minVol")), multiplier)
        listed = stamp(row.get("openingTime"))
    else:
        active = str(row.get("status")) == "1" and row.get("isSpotTradingAllowed") is not False
        tick = step = None
        minimum = price(row.get("baseSizePrecision"))
        listed = stamp(row.get("firstOpenTime"))
    return dict(venue=venue, kind=kind, symbol=symbol, base=base, quote=quote,
                pair=f"{base}/{quote}", active=active, status=str(row.get("state",row.get("status","")))[:32] or None,
                multiplier=multiplier, tick=tick, step=step, minimum=minimum,
                listed=listed, interval=interval)


def ticker(meta, row, timestamp):
    by = meta["venue"] == "Bybit"
    perp = meta["kind"] == "perp"
    contracts = perp and not by

    def field(bybit, mexc, spot):
        return row.get(bybit if by else mexc if perp else spot)

    def base(x):
        return multiply(number(x), meta["multiplier"]) if contracts else number(x)

    bid = price(field("bid1Price","bid1","bidPrice"))
    ask = price(field("ask1Price","ask1","askPrice"))
    native = number(field("price24hPcnt","riseFallRate","priceChangePercent"), signed=True)
    last = price(row.get("lastPrice"))
    opening = price(field("prevPrice24h",None,"openPrice"))
    interval = multiply(price(row.get("fundingIntervalHour")), 60) or meta["interval"]
    data = dict(last=last, mark=price(field("markPrice","fairPrice",None)),
                index=price(row.get("indexPrice")) if perp else None, bid=bid, ask=ask,
                spread=ask-bid if ask and bid and ask >= bid else None,
                open=opening, high=price(field("highPrice24h","high24Price","highPrice")),
                low=price(field("lowPrice24h","lower24Price","lowPrice")),
                native=native, native_pct=multiply(native,100),
                change=last-opening if by and last and opening else
                    number(field(None,"riseFallValue","priceChange"),signed=True),
                volume=base(field("volume24h","volume24","volume")),
                turnover=number(field("turnover24h","amount24","quoteVolume")),
                oi=base(field("openInterest","holdVol",None)) if perp else None,
                oi_value=number(row.get("openInterestValue")) if by and perp else None,
                funding=number(row.get("fundingRate"),signed=True) if perp else None,
                interval=interval, next_funding=stamp(row.get("nextFundingTime")),
                source=stamp(timestamp if by else field(None,"timestamp","closeTime")),
                window_start=stamp(row.get("openTime")))
    expected = "last bid ask spread high low native volume turnover source".split()
    if not contracts:
        expected.append("open")
    if perp:
        expected.extend("mark index oi funding".split())
        if by:
            expected.extend("interval next_funding oi_value".split())
    data["missing"] = [k for k in expected if data[k] is None]
    if last and opening and native is not None and abs(last/opening - 1 - native) > Decimal(".001"):
        data["missing"].append("inconsistent return")
    return data


def unwrap(venue, kind, op, body, symbol=None):
    if venue == "Bybit":
        if body["retCode"] != 0:
            raise ValueError
        result = body["result"]
        if result.get("category") != ("linear" if kind == "perp" else "spot") and op != "book":
            raise ValueError
        if symbol and result.get("symbol",result.get("s")) != symbol:
            raise ValueError
        return result if op == "book" else result["list"]
    if kind == "perp":
        if body["success"] is not True or body["code"] != 0:
            raise ValueError
        return body["data"]
    return body["symbols"] if op == "meta" else body


def catalog(fetch, venue, kind):
    cursor = None
    seen = set()
    found = {}
    for _ in range(20):
        body = fetch("meta", **({"cursor":cursor} if cursor else {}))
        rows = unwrap(venue, kind, "meta", body)
        if not isinstance(rows,list) or not rows:
            raise ValueError
        for row in rows:
            item = instrument(venue, kind, row)
            if item:
                found[item["symbol"]] = item
        cursor = body["result"].get("nextPageCursor") if (venue,kind)==("Bybit","perp") else None
        if not cursor:
            if not found:
                raise ValueError
            return found
        if cursor in seen:
            raise ValueError
        seen.add(cursor)
    raise ValueError


def candles(meta, data, step, start, end, observed):
    contract = (meta["venue"], meta["kind"]) == ("MEXC","perp")
    if contract:
        amounts = data.get("amount") or [None]*len(data["time"])
        data = list(zip(*(data[k] for k in ("time","open","high","low","close","vol")),
                        amounts,strict=True))
    if not isinstance(data, list):
        raise ValueError
    parsed = {}
    for row in data:
        if not isinstance(row,(tuple,list)) or len(row)<6:
            continue
        t = stamp(multiply(number(row[0]),1000) if contract else row[0])
        o,h,l,c = map(price, row[1:5])
        if (not t or t % step or not start <= t <= end or t > observed
                or not all((o,h,l,c)) or not l <= min(o,c) <= max(o,c) <= h):
            continue
        volume = number(row[5])
        if contract:
            volume = multiply(volume, meta["multiplier"])
        index = 7 if meta["venue"]=="MEXC" and not contract else 6
        turnover = number(row[index]) if len(row)>index else None
        parsed[t] = (t,o,h,l,c,volume,turnover,t+step <= observed)
    return parsed


def history(fetch, meta, frame, start, end, now):
    step = FRAMES[frame][0]
    if start % step or end % step or not 0 < end-start <= step*1000:
        raise ValueError
    rows = {}
    while start < end:
        until = min(end, start+step*200)
        body = fetch("bars",symbol=meta["symbol"],frame=frame,start=start,end=until-1)
        data = unwrap(meta["venue"], meta["kind"], "bars", body, meta["symbol"])
        observed = stamp(body.get("time")) if meta["venue"] == "Bybit" else None
        rows.update(candles(meta,data,step,start,until-1,min(now,observed or now)))
        start = until
    return [rows[t] for t in sorted(rows)]


def detail(meta, op, body):
    data = unwrap(meta["venue"],meta["kind"],op,body,meta["symbol"])
    if op == "funding":
        if data["symbol"] != meta["symbol"]:
            raise ValueError
        return dict(interval=multiply(price(data.get("collectCycle")),60),
                    next_funding=stamp(data.get("nextSettleTime")),
                    funding=number(data.get("fundingRate"),signed=True), source=stamp(data.get("timestamp")))
    by = meta["venue"] == "Bybit"
    def levels(key):
        result = []
        for row in data[key][:20]:
            p, size = price(row[0]), number(row[1])
            if meta["venue"] == "MEXC" and meta["kind"] == "perp":
                size = multiply(size, meta["multiplier"])
            if p and size is not None:
                result.append([p,size])
        return result
    result = dict(bids=levels("b" if by else "bids"), asks=levels("a" if by else "asks"),
                  source=stamp(data.get("ts" if by else "timestamp")))
    if not result["bids"] or not result["asks"]:
        raise ValueError
    return result
