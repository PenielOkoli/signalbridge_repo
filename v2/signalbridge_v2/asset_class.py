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
