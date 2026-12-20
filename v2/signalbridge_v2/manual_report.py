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


MESSAGES = {
    'form': 'Approval missing or invalid. Review the evidence again.',
    'paused': 'Research is paused. No request was queued.',
    'offline': 'The research inbox is unavailable. Check the worker installation.',
    'busy': 'Another report is pending. Check its status below before requesting another.',
    'changed': 'The scan or supporting evidence changed. Review the latest observation before approving.',
    'expired': 'The quote or assessment expired. Select a fresh active observation.',
    'blocked': 'This observation no longer passes the core checks. Review its evidence gaps.',
    'large': 'The evidence exceeds the pilot size limit.',
    'storage': 'The dashboard could not write to the research inbox. Check Azure service permissions and disk space.',
    'checked': 'Free check passed. The dashboard can publish a test file in the inbox. No AI call was made.',
}


class Declined(ValueError):
    pass


def submit(form, lookup):
    if set(form)!={'uid','fingerprint','consent'} or form['consent']!='once':
        raise Declined('form')
    uid=form['uid']
    if not re.fullmatch('[a-f0-9]{32}',uid):
        raise Declined('form')
    if PAUSE.exists():
        raise Declined('paused')
    if not INBOX.is_dir():
        raise Declined('offline')
    page=lookup('discovery',{'uid':uid,'tab':'active'})
    packet=page.get('packet')
    if not packet or page.get('history'):
        raise Declined('blocked')
    data=packet['data']
    if data['scan']['event']!=uid or packet['fingerprint']!=form['fingerprint']:
        raise Declined('changed')
    now=int(time.time()*1000)
    source=data['market'].get('source')
    if not isinstance(source,int) or not isinstance(page.get('expires'),int):
        raise Declined('expired')
    until=min(page['expires'],source+75000,now+30000)
    if until<=now:
        raise Declined('expired')
    if packet['blockers']:
        raise Declined('blocked')
    payload=json.dumps(dict(data=data,digest=packet['fingerprint'],until=until),
                       allow_nan=False,separators=(',',':')).encode()
    if len(payload)>12000:
        raise Declined('large')
    publish(payload)


def publish(payload=None):
    check=payload is None
    tmp=tempfile.NamedTemporaryFile(dir=INBOX,delete=False)
    dest=INBOX/(Path(tmp.name).name+'.check' if check else 'request.json')
    try:
        with tmp:
            tmp.write(b'check' if check else payload)
            tmp.flush()
            os.fsync(tmp.fileno())
        os.chmod(tmp.name,0o640)
        os.link(tmp.name,dest)
        if check:
            dest.unlink()
    finally:
        try:
            os.unlink(tmp.name)
        except OSError:
            # A successful publication must never be reported as a declined request.
            import logging
            logging.getLogger(__name__).warning('Inbox temporary file cleanup failed')
