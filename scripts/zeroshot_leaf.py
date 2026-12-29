"""Run one local phase 4 brief through Pi directly or via Zeroshot 19."""
import errno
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


def executable():
    """Resolve the managed coding agent before unrelated login-shell pi programs."""
    override = os.environ.get('FACTORY_PI_BIN')
    managed = Path.home() / '.pi/agent/bin/pi'
    pi = override or (str(managed) if managed.is_file() else shutil.which('pi'))
    if not pi or not os.path.isabs(pi) or not os.access(pi, os.X_OK):
        raise ValueError('Set FACTORY_PI_BIN to the absolute Pi coding agent executable')
    version = subprocess.run([pi, '--version'], capture_output=True, text=True, timeout=15)
    match = re.fullmatch(r'(\d+)\.(\d+)\.\d+', version.stdout.strip())
    if version.returncode or not match or tuple(map(int, match.groups())) < (1, 4):
        raise ValueError(f'Expected Pi coding agent >=1.4 at {pi}. Check FACTORY_PI_BIN')
    return pi


def prepare_profile(env, tmp):
    """Use a private session directory if the sandbox denies Pi trust locks."""
    profile = Path(env.get('PI_CODING_AGENT_DIR') or Path.home() / '.pi/agent')
    try:
        with tempfile.TemporaryDirectory(dir=profile):
            return
    except OSError as error:
        if error.errno == errno.ENOENT and 'PI_CODING_AGENT_DIR' not in env:
            return
        if error.errno not in (errno.EROFS, errno.EACCES, errno.EPERM) and not isinstance(error, PermissionError):
            raise
    local = tmp / 'agent'
    local.mkdir(mode=0o700)
    auth = profile / 'auth.json'
    if auth.is_file() and not env.get('OPENAI_API_KEY'):
        # Pi locks the resolved credential path even for reads. Keep refresh
        # authority in the original profile and never copy other providers.
        entry = json.loads(auth.read_text()).get('openai')
        if entry:
            if entry.get('type') != 'oauth' or not entry.get('access'):
                raise ValueError('Use OPENAI_API_KEY or a writable dedicated Pi profile')
            entry = {key: entry[key] for key in ('type', 'access', 'expires') if key in entry}
            entry['refresh'] = ''
            with open(local / 'auth.json', 'x', opener=lambda path, flags: os.open(path, flags, 0o600)) as f:
                json.dump({'openai': entry}, f)
    env['PI_CODING_AGENT_DIR'] = str(local)
    print('Pi profile read-only. Using a temporary profile without global extensions.', file=sys.stderr)


def select_route(run, state):
    if os.environ.get('FACTORY_ZEROSHOT_MODEL'):
        return 'zeroshot-pi'
    plan = (run / 'agent-plan.md').read_text()
    milestone = re.search(r'^M1:[^\n]*\n((?:[ \t]+[^\n]*\n?)*)', plan, re.M)
    if (milestone and state.get('depth') == 'light' and state.get('class') in ('feature', 'refactor')
            and re.findall(r'^M(\d+):', plan, re.M) == ['1']
            and re.findall(r'^[ \t]*risk:[ \t]*(.*)$', plan, re.M | re.I) == ['low']
            and re.search(r'^[ \t]+risk:[ \t]*low$', milestone[1], re.M)
            and not re.search(r'\bINV-\d+\b', plan)):
        return 'direct-pi'
    return 'zeroshot-pi'


def graph_command(tmp, slug, model, task):
    graph = json.loads(subprocess.check_output(
        ['zeroshot', 'template', 'show', 'software-change', '--delivery', 'none', '--json']))
    runtime = configure(graph, model)
    cmd = ['zeroshot', 'run', '--cwd', str(Path.cwd()), '--title', 'factory-' + slug]
    for flag, value in [('graph', graph), ('runtime-config', runtime), ('input', {'task': task})]:
        path = Path(tmp) / (flag + '.json')
        path.write_text(json.dumps(value))
        cmd.extend(['--' + flag, path])
    return cmd


def execute(slug, brief):
    model = (os.environ.get('FACTORY_ZEROSHOT_MODEL') or os.environ.get('FACTORY_PI_MODEL', '')).strip()
    if not model or not brief.strip() or os.environ.get('FACTORY_OVERNIGHT') == '1':
        raise ValueError('Requires an attended run, a Pi model and a brief on stdin')
    if not re.fullmatch('[a-z0-9][a-z0-9._-]{0,79}', slug) or '..' in slug:
        raise ValueError('Invalid slug')
    run = Path.cwd() / '.factory' / slug
    pin = scope_lock.digest(run / 'scope-lock.json')
    state = run / 'state.json'
    before = json.loads(state.read_text())
    route = select_route(run, before)
    minimum = 1 if route == 'direct-pi' else 3
    check = overnight.inspect_run(run, pin, minimum_leaves=minimum)
    if check['status'] != 'ready' or check['next'] != '4':
        raise ValueError('Expected a ready phase 4 milestone. ' + check['reason'])
    task = ('Local implementation only. Keep Git hooks enabled. No commits, publication, '
            'deployment, other agents or edits to .factory. Follow this milestone brief:\n' + brief)
    with tempfile.TemporaryDirectory() as tmp:
        env = overnight.clean_env()
        pi = executable()
        prepare_profile(env, Path(tmp))
        ready = subprocess.run([pi, 'auth', 'check', '--provider', 'openai', '--no-refresh'],
                               env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=30)
        if ready.returncode:
            raise ValueError('Pi OpenAI credentials unavailable. Check pi auth outside the sandbox')
        env.pop('FACTORY_PI_MODEL', None)
        env.pop('FACTORY_ZEROSHOT_MODEL', None)
        # Charge actual launches, including repairs, before the model can run.
        launcher = Path(tmp) / 'pi'
        charge = shlex.join([sys.executable, str(Path(__file__).with_name('charge.py')), str(state), 'leaves'])
        launcher.write_text('#!/bin/sh\nset -e\nif [ "$#" != 1 ] || [ "$1" != --version ]; then\n  ' + charge +
                            '\n  echo "| leaf | ' + route + ' | - |" >> ' + shlex.quote(str(run / 'receipts.md')) +
                            '\nfi\nexec ' + shlex.quote(os.path.abspath(pi)) + ' "$@"\n')
        launcher.chmod(0o700)
        if route == 'direct-pi':
            cmd = [launcher, '--provider', 'openai', '--model', model, '--thinking', 'medium',
                   '--no-session', '--print', task]
        else:
            cmd = graph_command(tmp, slug, model, task)
            env['PATH'] = tmp + os.pathsep + env['PATH']
        print('Factory implementer=' + route, file=sys.stderr)
        result = subprocess.run(cmd, env=env, check=False)
        if route == 'direct-pi':
            result.args = ['pi', '--print']  # Keep the brief out of exception messages.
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
    if used - initial < minimum:
        raise ValueError('Missing Pi launches')


if __name__ == '__main__':
    if len(sys.argv) == 3 and sys.argv[2] == '--route':
        if not re.fullmatch('[a-z0-9][a-z0-9._-]{0,79}', sys.argv[1]) or '..' in sys.argv[1]:
            sys.exit('Invalid slug')
        folder = Path('.factory') / sys.argv[1]
        print('implementer=' + select_route(folder, json.loads((folder / 'state.json').read_text())))
        sys.exit(0)
    if len(sys.argv) != 2:
        sys.exit('usage: zeroshot_leaf.py SLUG < brief')
    try:
        execute(sys.argv[1], sys.stdin.read())
    except (OSError, KeyError, ValueError, TypeError, subprocess.SubprocessError) as error:
        sys.exit(f'Pi implementation blocked: {error}')
