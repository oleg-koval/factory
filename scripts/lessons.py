"""Find review follow-ups in trusted Factory run receipts. Never execute receipt text."""
from collections import defaultdict
import json
from pathlib import Path
import re
import sys


def follow_ups(runs, *, eligible=None):
    evidence = defaultdict(dict)
    escaped = set()
    for run in runs:
        if not re.fullmatch(r'[a-z0-9][a-z0-9._-]{0,79}', run.name) or '..' in run.name:
            raise ValueError(f'Invalid run slug: {run.name}')
        for number, line in enumerate((run / 'receipts.md').read_text().splitlines(), 1):
            cells = line.strip().split('|')
            if len(cells) != 9 or cells[0] or cells[-1]:
                continue
            result = cells[-2].strip()
            if not result.startswith('cause='):
                continue
            fields = {}
            for part in result.split(';'):
                key, sep, value = part.strip().partition('=')
                if sep:
                    if key in fields:
                        raise ValueError(f'Duplicate {key} in {run.name}:{number}')
                    fields[key] = value.strip()
            cause = fields['cause']
            if (not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9._-]{0,79}', cause)
                    or cause in ('none', 'unknown') or fields.get('occurrence') != '1'
                    or fields.get('evidence', '').lower() in ('', 'unknown', 'none', 'n/a', '-')):
                continue
            if eligible is not None and not eligible(run, fields):
                continue
            evidence[cause].setdefault(run.name, number)
            if fields.get('escaped_after_pass') == 'yes':
                escaped.add(cause)
    return [dict(cause=cause, sources=sorted(f'{slug}:{line}' for slug, line in sources.items()),
                 escaped=cause in escaped)
            for cause, sources in sorted(evidence.items()) if len(sources) >= 2 or cause in escaped]


if __name__ == '__main__':
    if len(sys.argv) < 2:
        sys.exit('usage: lessons.py RUN_DIR [RUN_DIR ...]')
    try:
        print(json.dumps(follow_ups(map(Path, sys.argv[1:])), indent=2))
    except (OSError, ValueError) as error:
        sys.exit(str(error))
