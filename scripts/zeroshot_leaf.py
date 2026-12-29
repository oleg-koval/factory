"""Run one local phase 4 implementation brief through Zeroshot 19 and Pi."""
import json
import os
from pathlib import Path
import re
import shlex
import shutil
import subprocess
import sys
import tempfile

import overnight
import scope_lock


def configure(graph, model):
    steps = []

    def visit(value):
        if isinstance(value, dict):
            if value.get('kind') in ('loop', 'step', 'verifier'):
                steps.append(value)
            for child in value.values():
                visit(child)
        elif isinstance(value, list):
            for child in value:
                visit(child)

    visit(graph)
    expected = {'change_loop': 'loop', 'worker': 'step', 'acceptance': 'verifier', 'code': 'verifier'}
    if len(steps) != len(expected) or {s['name']: s['kind'] for s in steps} != expected:
        raise ValueError('Unexpected Zeroshot software-change template')
    next(s for s in steps if s['kind'] == 'loop')['maxIterations'] = 3
    agent = dict(kind='agent', model=model, effort='medium')
    return dict(harness='pi', provider='openai', activeMemory=dict(repository=False, graph=False),
                globalAgents=dict(postmortem=dict(enabled=False)),
                nodes={name: agent for name in ('worker', 'acceptance', 'code')})


def execute(slug, brief):
    model = os.environ.get('FACTORY_ZEROSHOT_MODEL', '').strip()
    if not model or not brief.strip() or os.environ.get('FACTORY_OVERNIGHT') == '1':
        raise ValueError('Requires an attended run, FACTORY_ZEROSHOT_MODEL and a brief on stdin')
    if not re.fullmatch('[a-z0-9][a-z0-9._-]{0,79}', slug) or '..' in slug:
        raise ValueError('Invalid slug')
    run = Path.cwd() / '.factory' / slug
    pin = scope_lock.digest(run / 'scope-lock.json')
    check = overnight.inspect_run(run, pin)
    if check['status'] != 'ready' or check['next'] != '4':
        raise ValueError('Expected a ready phase 4 milestone. ' + check['reason'])
    state = run / 'state.json'
    before = json.loads(state.read_text())
    pi = shutil.which('pi')
    if not pi:
        raise ValueError('Pi unavailable')
    graph = json.loads(subprocess.check_output(
        ['zeroshot', 'template', 'show', 'software-change', '--delivery', 'none', '--json']))
    runtime = configure(graph, model)
    task = ('Local implementation only. Keep Git hooks enabled. No commits, publication, '
            'deployment, other agents or edits to .factory. Follow this milestone brief:\n' + brief)
    with tempfile.TemporaryDirectory() as tmp:
        # Charge actual launches, including repairs, before the model can run.
        launcher = Path(tmp) / 'pi'
        charge = shlex.join([sys.executable, str(Path(__file__).with_name('charge.py')), str(state), 'leaves'])
        launcher.write_text('#!/bin/sh\nset -e\nif [ "$#" != 1 ] || [ "$1" != --version ]; then\n  ' + charge +
                            '\n  echo "| leaf | zeroshot-pi | - |" >> ' + shlex.quote(str(run / 'receipts.md')) +
                            '\nfi\nexec ' + shlex.quote(os.path.abspath(pi)) + ' "$@"\n')
        launcher.chmod(0o700)
        cmd = ['zeroshot', 'run', '--cwd', str(Path.cwd()), '--title', 'factory-' + slug]
        for flag, value in [('graph', graph), ('runtime-config', runtime), ('input', {'task': task})]:
            path = Path(tmp) / (flag + '.json')
            path.write_text(json.dumps(value))
            cmd.extend(['--' + flag, path])
        env = overnight.clean_env()
        env['PATH'] = tmp + os.pathsep + env['PATH']
        result = subprocess.run(cmd, env=env, check=False)
    after = json.loads(state.read_text())
    used = after['budget']['leaves_used']
    initial = before['budget']['leaves_used']
    if type(used) is not int or not initial <= used <= before['budget']['leaves_max']:
        raise ValueError('Unexpected Pi leaf accounting')
    before['budget']['leaves_used'] = used
    # Compare typed JSON values, not Python equality (False == 0 == 0.0).
    # Sorting ignores object key order; parsing above already ignores formatting.
    if (json.dumps(before, sort_keys=True) != json.dumps(after, sort_keys=True) or
            scope_lock.verify(run) or scope_lock.digest(run / 'scope-lock.json') != pin or
            subprocess.check_output(['git', 'rev-parse', 'HEAD'], text=True, env=env).strip() != check['head'] or
            subprocess.check_output(['git', 'branch', '--show-current'], text=True, env=env).strip()
            != before['isolation']['branch']):
        raise ValueError('Factory state, scope, branch or HEAD changed during implementation')
    result.check_returncode()
    if used - initial < 3:
        raise ValueError('Missing Pi launches')


if __name__ == '__main__':
    if len(sys.argv) != 2:
        sys.exit('usage: zeroshot_leaf.py SLUG < brief')
    try:
        execute(sys.argv[1], sys.stdin.read())
    except (OSError, KeyError, ValueError, TypeError, subprocess.SubprocessError) as error:
        sys.exit(f'Zeroshot blocked: {error}')
