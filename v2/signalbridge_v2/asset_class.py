"""Local instrument policy. A ticker match never verifies a token contract."""
from .discovery import ASSETS

GROUPS=('Crypto','Equity','ETF','Commodity','Index','FX','Unverified')
TRAD={
    'ETF':set('IVV XLF NVDL AMDL CLOU SPY QQQ IWM VOO TQQQ SOXL'.split()),
    'Equity':set('NVO NOW ORCL PG NVDA MRNA AAPL AMZN MSFT TSLA GOOGL META'.split()),
    'Commodity':set('NATGAS XAU XAG XPT XPD WTI BRENT COPPER'.split()),
    'Index':set('US500 US30 US100 NAS100 SP500 GER40 UK100'.split()),
    'FX':set('EURUSD GBPUSD USDJPY USDCHF USDCAD AUDUSD NZDUSD'.split()),
}


def classify(venue,kind,symbol):
    if venue not in ('MEXC','Bybit') or kind not in ('perp','spot') or not isinstance(symbol,str):
        return 'Unverified'
    suffix='_USDT' if (venue,kind)==('MEXC','perp') else 'USDT'
    if not symbol.endswith(suffix):
        return 'Unverified'
    if (venue,kind,symbol) in REVIEWED:
        return "Crypto"
    base=symbol[:-len(suffix)]
    if kind=='perp':
        stock=venue=='MEXC' and base.endswith('STOCK') and len(base)>5
        key=base[:-5] if stock else base
        for group,names in TRAD.items():
            if venue=="MEXC" and not stock and group in ("ETF","Equity"):
                continue
            if key in names:
                return group
        if stock:
            return 'Equity'
    return 'Crypto' if base in ASSETS else 'Unverified'


def category(x):
    return classify(x['venue'],x['kind'],x.get('symbol'))


REVIEWED={('MEXC','perp','IOTX_USDT'),('Bybit','spot','VERONAUSDT')}


def supported(x,at):
    """Market classification only. No claim of verified underlying token identity."""
    from decimal import Decimal, InvalidOperation
    import re
    group=category(x)
    if group!='Unverified':
        return group
    try:
        p=x['corroboration']
        base=p['base']
        suffix='_USDT' if (x['venue'],x['kind'])==('MEXC','perp') else 'USDT'
        if (not re.fullmatch('[A-Z][A-Z0-9]{1,19}',base) or base.endswith(('STOCK','ETF'))
            or any(base in names for names in TRAD.values())
            or x['venue'] not in ('Bybit','MEXC') or x['kind'] not in ('spot','perp')
            or x['symbol']!=base+suffix or not p['id']
            or not at-86400000<=p['updated']<=p['seen']<=at):
            return group
        prices=[Decimal(str(x['last']))]
        for venue in ('Bybit','MEXC'):
            row=p[venue]
            if row['symbol']!=base+'USDT' or not at-75000<=row['source']<=row['received']<=at:
                return group
            prices.append(Decimal(str(row['last'])))
        if all(v.is_finite() and 0<v<Decimal('1e12') for v in prices) and max(prices)<=min(prices)*Decimal('1.03'):
            return 'Crypto'
    except (KeyError,TypeError,ValueError,InvalidOperation):
        pass
    return group
