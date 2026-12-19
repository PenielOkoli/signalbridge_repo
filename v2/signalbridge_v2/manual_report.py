"""Owner-authorized queue. The web app has no network client or provider key."""
import json
import os
from pathlib import Path
import re
import tempfile
import time

INBOX=Path('/var/lib/signalbridge-inbox')
ARCHIVE=Path('/var/lib/signalbridge-report/manual.json')
PAUSE=Path('/etc/signalbridge-probe/paused')


def ready():
    return INBOX.is_dir() and not PAUSE.exists()


def recent():
    try:
        with ARCHIVE.open('rb') as f:
            rows=json.loads(f.read(1000000))
        return rows if isinstance(rows,list) else []
    except (OSError,ValueError):
        return []


def pending():
    return (INBOX/'request.json').exists()


def submit(form, lookup):
    if set(form)!={'uid','fingerprint','consent'} or form['consent']!='once':
        raise ValueError
    uid=form['uid']
    if not re.fullmatch('[a-f0-9]{32}',uid) or not ready():
        raise ValueError
    page=lookup('discovery',{'uid':uid,'tab':'active'})
    packet=page.get('packet')
    if not packet or page.get('history') or packet['blockers'] or packet['fingerprint']!=form['fingerprint']:
        raise ValueError
    data=packet['data']
    if data['scan']['event']!=uid:
        raise ValueError
    now=int(time.time()*1000)
    until=min(page['expires'],data['market']['source']+75000,now+30000)
    if until<=now:
        raise ValueError
    payload=json.dumps(dict(data=data,digest=packet['fingerprint'],until=until),
                       allow_nan=False,separators=(',',':')).encode()
    if len(payload)>12000:
        raise ValueError
    tmp=tempfile.NamedTemporaryFile(dir=INBOX,delete=False)
    try:
        with tmp:
            tmp.write(payload)
            tmp.flush()
            os.fsync(tmp.fileno())
        os.chmod(tmp.name,0o640)
        os.link(tmp.name,INBOX/'request.json')
    finally:
        os.unlink(tmp.name)
