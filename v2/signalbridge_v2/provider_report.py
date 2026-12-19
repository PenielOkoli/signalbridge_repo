"""Read the sanitized summary only. No network calls or keys."""
import json
import sys
import time
from pathlib import Path

REPORT = Path('/var/lib/signalbridge-report/status.json')


def load_report(path=REPORT):
    if sys.platform != 'linux' and path == REPORT:
        return None
    try:
        with path.open('rb') as f:
            data = json.loads(f.read(16384))
        if data['version'] != 1 or type(data['paused']) != bool:
            return None
        now = int(time.time())
        def valid(stamp):
            return type(stamp) is int and 0 < stamp <= now+60
        for key in ('openai','deepseek'):
            p = data['providers'][key]
            if not valid(p['checked']) or not all(k in p for k in ('latency','listed','total','state')):
                return None
            p['stale'] = now-p['checked'] > 2400
        if not valid(data['issued']):
            return None
        data['days'] = 30 - ((now-data['issued'])//86400)
        t = data['test']
        if t is not None and (not valid(t['started']) or not all(k in t for k in
                ('outcome','state','inputs','outputs','latency','usd'))):
            return None
        return data
    except (OSError,ValueError,KeyError,TypeError,AttributeError):
        return None
