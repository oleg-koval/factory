"""Atomically charge one Factory session or reserve one overnight leaf."""
import fcntl
import json
import os
from pathlib import Path
import sys
import tempfile


def charge(path, kind):
    with (path.parent / '.budget.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        state = json.loads(path.read_text())
        budget = state.setdefault('budget', {})
        used = budget.get(kind + '_used', 0)
        if type(used) is not int or used < 0:
            raise ValueError('Invalid budget counter')
        if kind == 'leaves' or os.environ.get('FACTORY_OVERNIGHT') == '1':
            limit = budget.get(kind + '_max')
            if type(limit) is not int or used >= limit:
                raise ValueError('Factory budget exhausted')
        budget[kind + '_used'] = used + 1
        with tempfile.NamedTemporaryFile('w', dir=path.parent, delete=False) as out:
            try:
                json.dump(state, out, indent=2)
                out.write('\n')
                out.flush()
                os.fsync(out.fileno())
                os.replace(out.name, path)
            finally:
                Path(out.name).unlink(missing_ok=True)


if __name__ == '__main__':
    if len(sys.argv) != 3 or sys.argv[2] not in ('sessions', 'leaves'):
        sys.exit('usage: charge.py STATE_FILE sessions|leaves')
    charge(Path(sys.argv[1]), sys.argv[2])
