"""Point-in-time corroboration from retained public records only."""
import sqlite3
from .asset_class import supported,category
from . import fundamentals


def matches(root,now):
    try:
        with fundamentals.connect(root) as db:
            if db is None:
                return {}
            rows=db.execute("""SELECT symbol,id,seen,updated FROM assets WHERE seen=(
                SELECT max(seen) FROM assets WHERE seen BETWEEN ? AND ?)""",(now-86400000,now))
            found={}
            for r in rows:
                key=r['symbol']
                found[key]=None if key in found else dict(r)
            return found
    except (sqlite3.Error,OSError,ValueError):
        return {}


def tag(items,now,root):
    index=matches(root,now)
    spots={(x['venue'],x['base']):{k:x.get(k) for k in ('symbol','source','received','last')}
           for x in items if x['kind']=='spot' and not x['invalid'] and x['active']}
    for x in items:
        x.pop("corroboration",None)
        base=x['base']
        record=index.get(base)
        if category(x)=='Unverified' and record and all((v,base) in spots for v in ('Bybit','MEXC')):
            x['corroboration']=dict(base=base,id=record['id'],seen=record['seen'],updated=record['updated'],
                                    Bybit=spots['Bybit',base],MEXC=spots['MEXC',base])
            if supported(x,now)!='Crypto':
                x.pop('corroboration')
        x['classification']=supported(x,now)
