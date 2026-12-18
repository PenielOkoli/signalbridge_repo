"""The only collector network boundary. No URL, header or method supplied by callers."""
import http.client
import ipaddress
import json
import os
import re
import socket
import ssl
import threading
import time
from decimal import Decimal
from urllib.parse import urlencode

from .offline import _offline
from .intervals import FRAMES

HOSTS = {"Bybit": "api.bybit.com", "MEXC": "api.mexc.com"}
PATHS = {
    "Bybit": dict(meta="/v5/market/instruments-info", ticks="/v5/market/tickers",
                  bars="/v5/market/kline", book="/v5/market/orderbook"),
    "perp": dict(meta="/api/v1/contract/detail/country", ticks="/api/v1/contract/ticker",
                 bars="/api/v1/contract/kline/", book="/api/v1/contract/depth/",
                 funding="/api/v1/contract/funding_rate/"),
    "spot": dict(meta="/api/v3/exchangeInfo", ticks="/api/v3/ticker/24hr",
                 bars="/api/v3/klines", book="/api/v3/depth"),
}
_local = threading.local()


def valid_symbol(venue, kind, symbol):
    suffix = "_USDT" if (venue, kind) == ("MEXC", "perp") else "USDT"
    return isinstance(symbol, str) and re.fullmatch(r"[A-Za-z0-9]{1,36}" + suffix, symbol)


def target(venue, kind, op, *, symbol=None, frame=None, start=None, end=None, cursor=None):
    if venue not in HOSTS or kind not in ("spot", "perp"):
        raise ValueError
    by = venue == "Bybit"
    contract = not by and kind == "perp"
    path = PATHS["Bybit" if by else kind].get(op)
    if not path:
        raise ValueError
    q = {"category": "linear" if kind == "perp" else "spot"} if by else {}
    if op == "meta" and by and kind == "perp":
        q["limit"] = 1000
        if cursor is not None:
            if not re.fullmatch(r"[A-Za-z0-9_%=.+:-]{1,512}", cursor):
                raise ValueError
            q["cursor"] = cursor
    elif cursor is not None:
        raise ValueError
    if op in ("bars", "book", "funding"):
        if not valid_symbol(venue, kind, symbol):
            raise ValueError
        if contract:
            path += symbol
        else:
            q["symbol"] = symbol
    elif symbol is not None:
        raise ValueError
    if op == "book":
        q["limit"] = 20
    if op == "bars":
        if (frame not in FRAMES or type(start) is not int or type(end) is not int
                or not 0 < start < end < 4102444800000
                or end - start > FRAMES[frame][0] * 500):
            raise ValueError
        q["interval"] = FRAMES[frame][1 if by else 2 if contract else 3]
        if contract:
            q.update(start=start // 1000, end=end // 1000)
        elif by:
            q.update(start=start, end=end, limit=500)
        else:
            q.update(startTime=start, endTime=end, limit=500)
    elif any(x is not None for x in (frame, start, end)):
        raise ValueError
    return HOSTS[venue], path + ("?" + urlencode(q) if q else "")


def guard(event, args):
    if event in ("open", "sqlite3.connect") and not isinstance(args[0], int):
        parts = os.fsdecode(args[0]).lower().replace("\\", "/").split("/")
        if (".state" in parts or parts[-1].startswith(".env") or ".session" in parts[-1]
                or parts[-1] in {"config.json", "users.json", "master.key"}):
            raise PermissionError
    if event == "socket.bind":
        raise PermissionError
    if event == "socket.getaddrinfo" and args[:2] == getattr(_local, "dns", None):
        return
    if event == "socket.connect" and args == getattr(_local, "connection", None):
        return
    _offline(event, args)


def connect(address, timeout, source_address):
    host, port = address
    if host not in (*HOSTS.values(), "stream.bybit.com") or port != 443 or source_address:
        raise PermissionError
    try:
        _local.dns = address
        entries = socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)
    finally:
        _local.dns = None
    for family, kind, proto, _, addr in entries[:4]:
        ip = ipaddress.ip_address(addr[0])
        if not ip.is_global or ip.is_multicast or addr[1] != 443:
            raise PermissionError
        sock = socket.socket(family, kind, proto)
        try:
            sock.settimeout(timeout)
            _local.connection = (sock, addr)
            sock.connect(addr)
            return sock
        except OSError:
            sock.close()
        finally:
            _local.connection = None
    raise ConnectionError


class Rejected(Exception):
    def __init__(self, status):
        self.status = status


def get(venue, kind, op, **options):
    host, path = target(venue, kind, op, **options)
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    context.load_default_certs()
    client = http.client.HTTPSConnection(host, timeout=6, context=context)
    client._create_connection = connect
    try:
        client.request("GET", path, headers={"Accept": "application/json"})
        response = client.getresponse()
        if response.status != 200:  # includes every redirect
            raise Rejected(response.status)
        deadline = time.monotonic() + 12
        body = bytearray()
        while chunk := response.read1(65536):
            body.extend(chunk)
            if len(body) > 16777216 or time.monotonic() > deadline:
                raise ValueError
        return json.loads(body, parse_float=Decimal, parse_constant=lambda _: None)
    finally:
        client.close()
