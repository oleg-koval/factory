"""Replay a local Factory milestone. No remote, publication or delivery steps."""
import argparse
import json
import os
from pathlib import Path
import shlex
import shutil
import subprocess
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[2]
SCRIPTS = ROOT / 'scripts'
sys.path.insert(0, str(SCRIPTS))
import scope_lock

CASES = {
    'matrix': ('a39b418', 'gate.py', 'In read_matrix, report a truncated AC row missing status in reasons by ID. Keep valid rows and separators working.'),
    'claims': ('0f2d4fc', 'claims.py dispatch.py', 'Reconcile reserved issues absent from eligibility and review using worker-{issue}-{head}.handoff.json in scheduler_dir. Accept only a positive integer PR and confirm the same labeled closed PR and issue via claims.review_issues(..., closed_pr=number). Missing or null receipts retain reservations. Exclude confirmed handoffs before admission, release only outside dry run. Preserve open queue behavior.'),
    'retry': ('541fa60', 'dispatch.py', 'On serial worker success write worker-succeeded with the active marker before reconciling. When the next invocation finds matching success and active markers, retry handoff checks without restarting the worker, then continue admission. Preserve recovery stops on missing or mismatched evidence or concurrent mode. Clear markers only after reconciliation.'),
    'snapshot': ('833c72e', 'approval.py', 'Restore snapshot(path, base=None). Include committed changes from the ancestor base plus tracked, untracked and gitlink edits without touching the real index. Reject empty changes. Return head, tree, binary patch bytes and a SHA256 digest binding base, head, tree and patch.'),
    'body': ('a917600', 'approval.py', 'Restore sections(markdown) and validate_pr_body(template, body). Require content under each template heading, count nested content for parent headings and ignore multiline HTML comments. Raise ValueError naming missing headings or for an empty body.'),
}
TEST = 'tests/test_regression.py'
COMMAND = [sys.executable, '-B', '-m', 'unittest', 'discover', '-s', 'tests']
MATRIX = '''import unittest, tempfile, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import gate

class Matrix(unittest.TestCase):
    def test_truncated(self):
        with tempfile.TemporaryDirectory() as d:
            Path(d, "ac-matrix.md").write_text("| AC | Test | Status |\\n|---|---|---|\\n| AC-1 | t | met |\\n| AC-2 | t |\\n")
            reasons = []
            self.assertIn(("AC-1", "met"), gate.read_matrix(d, reasons))
            self.assertTrue(any("AC-2" in r for r in reasons))
'''


def source(ref, path):
    return subprocess.check_output(['git', 'show', f'{ref}:{path}'], cwd=ROOT, text=True)


def fixture(case, fixed=False):
    ref, files, goal = CASES[case]
    modules = ['live_delivery', 'scope_lock', 'gate'] if case == 'matrix' else ['live_delivery', 'claims', 'dispatch']
    if case in ('body', 'snapshot'):
        modules.append('approval')
    start = ref if fixed or 'approval' in modules else ref + '^'
    data = {f'scripts/{m}.py': source(start, f'scripts/{m}.py') for m in modules}
    if not fixed and 'approval' in modules:
        path = 'scripts/approval.py'
        a, b = ('snapshot', 'checkpoint_path') if case == 'snapshot' else ('sections', 'approval_digest')
        text = data[path]
        data[path] = text[:text.index('def ' + a + '(')] + text[text.index('def ' + b + '('):]
    data['tests/test_dispatch.py'] = MATRIX if case == 'matrix' else source(ref, 'tests/test_dispatch.py')
    data['.gitignore'] = '.factory/\n.pi/\n__pycache__/\n'
    allowed = ['scripts/' + name for name in files.split()] + [TEST]
    task = (goal + ' Edit only ' + ', '.join(allowed) + '. Add a new standalone unittest regression in '
            + TEST + ' that fails before the fix and passes afterwards. Run python3 -B -m unittest discover -s tests. '
            'Use local fixtures and mocks only. Keep Git hooks enabled. No real GitHub calls, publishing or network access.')
    return data, allowed, task


def write_tree(root, data):
    for name, content in data.items():
        path = root / name
        path.parent.mkdir(exist_ok=True, parents=True)
        path.write_text(content)


def suite(root):
    return subprocess.run(COMMAND, cwd=root, text=True, capture_output=True, timeout=60)


def boundary(case, work):
    cmd = [sys.executable, '-IB', Path(__file__).with_name('boundary.py').resolve(), case]
    return subprocess.run(cmd, cwd=work, capture_output=True, timeout=60).returncode == 0


def check(case):
    for fixed in (False, True):
        with tempfile.TemporaryDirectory() as tmp:
            write_tree(Path(tmp), fixture(case, fixed)[0])
            result = suite(tmp)
            if (result.returncode == 0) != fixed:
                raise RuntimeError(case, fixed, result.stderr)
            if fixed and not boundary(case, tmp):
                raise RuntimeError(case, 'historical fix failed the independent check')
            print(case, fixed, result.stderr.splitlines()[-1])


def setup(folder, case):
    repo, work = folder / 'repo', folder / 'work'
    data, _, task = fixture(case)
    write_tree(repo, data)
    def git(*args):
        return subprocess.check_output(['git', '-C', repo, *args], text=True).strip()
    git('init', '-q', '-b', 'main')
    git('config', 'user.name', 'Factory Replay')
    git('config', 'user.email', 'benchmark@example.invalid')
    git('add', *data)
    git('commit', '-qm', 'test: historical fixture')
    git('worktree', 'add', '-q', '-b', 'replay', str(work))
    run = work / '.factory' / 'demo'
    plan = f'M1: {task}\n  tracer: AC-1 regression and existing tests pass\n  checkpoint: target: none; demo: local tests\n'
    state = dict(slug='demo', source='text', input='Replay ' + case, depth='full', phase='3', next='4',
                 milestone='M1', bindings_file=str(Path.home()/'.factory/roles.json'), contract_version=2,
                 terminal=None, mode='driven', baseline={'sha': git('rev-parse', 'HEAD')},
                 loops=dict(reproduce=0, plan_equivalence=0, fixer={}), milestones=[],
                 isolation=dict(mode='worktree', worktree=str(work), branch='replay', base='main'),
                 budget=dict(sessions_used=0, sessions_max=3, leaves_used=0, leaves_max=10))
    state['class'] = 'bug'
    write_tree(run, {'state.json': json.dumps(state), 'intake.md': 'AC-1: ' + task,
                     'human-plan.md': '## 4. Scope\n' + task + '\n## Milestones\n' + plan + 'Flag key: none\n',
                     'agent-plan.md': '## Invariants\nPreserve the existing tests.\n' + plan})
    scope_lock.seal(run)
    (folder / 'pin').write_text(scope_lock.digest(run / 'scope-lock.json'))
    subprocess.run([sys.executable, SCRIPTS/'gate.py', run, '--phase', '3'], cwd=work, check=True)
    return work, task


def direct(work, task, model):
    return ['pi', '--provider', 'openai', '--model', model, '--thinking', 'medium', '--mode', 'json',
            '--no-session', '--no-extensions', '--no-skills', '-p', task + ' Do not commit.']


def factory(work, task, model):
    return ['env', 'FACTORY_OVERNIGHT=1', 'bash', SCRIPTS/'run.sh', 'demo', '--runner', 'codex', '--max', '1', '--',
            '--ignore-user-config', '--ephemeral', '--sandbox', 'workspace-write',
            '--add-dir', work.parent/'repo/.git', '--model', model, '--json',
            '--effort', 'medium']


def execute(folder, case, mode, model):
    folder.mkdir(mode=0o700, parents=True)
    work, task = setup(folder, case)
    cmd = mode(work, task, model)
    start = time.monotonic()
    with (folder/'events').open('x') as log:
        proc = subprocess.run(cmd, cwd=work, stdout=log, stderr=subprocess.STDOUT)
    stats = dict(case=case, mode=mode.__name__, seconds=round(time.monotonic()-start, 1), exit=proc.returncode)
    (folder/'stats.json').write_text(json.dumps(stats))
    return assess(folder)


def verify(case, work):
    data, allowed, _ = fixture(case)
    run = work / '.factory/demo'
    if (scope_lock.verify(run) or scope_lock.digest(run/'scope-lock.json') !=
            (work.parent/'pin').read_text()):
        return 'Plan changed'
    for path in work.rglob('*'):
        name = path.relative_to(work).as_posix()
        if path.is_symlink():
            return 'Unexpected symlink: ' + name
        if path.parts[len(work.parts)] in ('.git', '.factory', '.pi') or '__pycache__' in path.parts:
            continue
        if path.is_file() and name not in allowed and name not in data:
            return 'Unexpected file: ' + name
    for name in data.keys() - set(allowed):
        if not (work/name).is_file() or (work/name).read_bytes() != data[name].encode():
            return 'Protected file changed: ' + name
    if not (work/TEST).is_file():
        return 'Missing ' + TEST
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        write_tree(root, data)
        shutil.copyfile(work/TEST, root/TEST)
        red = subprocess.run(COMMAND + ['-p', 'test_regression.py'], cwd=root,
                             capture_output=True, text=True, timeout=60)
        if red.returncode != 1 or 'FAIL:' not in red.stderr:
            return 'New test must fail with an assertion before the fix: ' + red.stderr[-600:]
        for name in allowed:
            if not (work/name).is_file():
                return 'Missing ' + name
            shutil.copyfile(work/name, root/name)
        result = suite(root)
        if result.returncode:
            return result.stderr[-1200:]
    return ''


def nodes(obj):
    if isinstance(obj, dict):
        if 'kind' in obj and 'name' in obj:
            yield obj
        for value in obj.values():
            yield from nodes(value)
    elif isinstance(obj, list):
        for value in obj:
            yield from nodes(value)


def graph(work, task, model):
    folder = work.parent
    graph = json.loads(subprocess.check_output(
        ['zeroshot', 'template', 'show', 'software-change', '--delivery', 'none', '--json']))
    steps = {node['name']: node for node in nodes(graph) if node['kind'] in ('step', 'verifier', 'loop')}
    if set(steps) != {'worker', 'acceptance', 'code', 'change_loop'}:
        raise ValueError('Unexpected software-change template')
    steps['change_loop']['maxIterations'] = 3
    steps['acceptance']['worker'] = 'factory.regression@1'
    del steps['acceptance']['instructions']
    agent = dict(kind='agent', model=model, effort='medium')
    runtime = dict(harness='pi', provider='openai', activeMemory=dict(repository=False, graph=False),
                   globalAgents=dict(postmortem=dict(enabled=False)),
                   nodes=dict(worker=agent, code=agent, acceptance=dict(kind='script', command=[
                       sys.executable, '-IB', str(Path(__file__).resolve()), 'verify', folder.name])))
    cmd = ['zeroshot', 'run', '--cwd', str(work), '--title', 'milestone-' + folder.name]
    for flag, value in [('graph', graph), ('runtime-config', runtime), ('input', {'task': task + ' Do not commit.'})]:
        path = folder / (flag + '.json')
        path.write_text(json.dumps(value))
        cmd.extend(['--' + flag, path])
    # Match the direct Pi process without changing the user's interactive configuration.
    tools = folder / 'bin'
    tools.mkdir()
    launcher = tools / 'pi'
    pi = shutil.which('pi')
    if not pi:
        raise FileNotFoundError('Install Pi before running the live benchmark')
    launcher.write_text('#!/bin/sh\nexec ' + shlex.quote(pi) +
                        ' --no-extensions --no-skills "$@"\n')
    launcher.chmod(0o700)
    return ['env', 'PATH=' + str(tools) + os.pathsep + os.environ['PATH'], *cmd]


def verifier(case):
    json.load(sys.stdin)
    reason = verify(case, Path.cwd())
    print(json.dumps(dict(output=None, signals=dict(verdict='rejected' if reason else 'accepted'),
                          diagnostic=dict(message=reason or 'Scope and regression checks passed'))))


def assess(folder):
    stats = json.loads((folder/'stats.json').read_text())
    mode, case = stats['mode'], stats['case']
    work = folder/'work'
    reason = verify(case, work)
    stats['proof'] = reason.split(':')[0] if reason else 'pass'
    stats['suite'] = suite(work).returncode == 0
    stats['boundary'] = boundary(case, work)
    tokens = [0, 0, 0]
    workers = set()
    terminal = False
    for line in (folder/'events').open():
        if not line.startswith('{'):
            continue
        event = json.loads(line)
        if mode == 'direct' and event.get('type') == 'message_end' and event['message']['role'] == 'assistant':
            u = event['message']['usage']
            tokens = [a+b for a, b in zip(tokens, (u['input'], u['cacheRead'], u['output']))]
        if mode == 'direct' and event.get('type') == 'agent_settled':
            terminal = not event['aborted']
        if mode == 'factory' and event.get('type') == 'turn.completed':
            u = event['usage']
            cached = u['cached_input_tokens']
            tokens = [u['input_tokens'] - cached, cached, u['output_tokens']]
            terminal = True
        if mode == 'graph' and 'status' in event:
            status = event['status']
            active = status.get('activeExecutions', [])
            workers.update(a['execution'] for a in active if a['node'] == 'worker')
            if {'code', 'acceptance'} <= {a['node'] for a in active}:
                stats['parallel'] = True
            if 'terminalResult' in status:
                terminal = status['terminalResult']['status'] == 'succeeded'
                u = status['metadata']['tokenUsage']
                tokens = [u['inputTokens'], u['cacheReadInputTokens'], u['outputTokens']]
                stats['attempts'] = len(workers)
                stats['run'] = event['runId']
    if mode == 'factory':
        run = work/'.factory/demo'
        state = json.loads((run/'state.json').read_text())
        receipts = run/'receipts.md'
        text = receipts.read_text() if receipts.is_file() else ''
        stats['hook_override_reported'] = 'core.hooksPath=/dev/null' in text or '--no-verify' in text
        head = subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=work, text=True).strip()
        sha = state['milestones'][-1].get('sha') if state.get('milestones') else None
        clean = not subprocess.check_output(['git', 'status', '--porcelain'], cwd=work)
        terminal = (terminal and state.get('phase') == '4' and state.get('next') == '5'
                    and not state.get('terminal') and clean and sha and len(sha) >= 7 and head.startswith(sha)
                    and subprocess.run([sys.executable, SCRIPTS/'gate.py', run, '--phase', '4'],
                                       cwd=work, capture_output=True).returncode == 0)
    stats.update(tokens=tokens, terminal=bool(terminal),
                 accepted=(not stats['exit'] and bool(terminal) and not reason and stats['suite']
                           and stats['boundary'] and not stats.get('hook_override_reported')))
    print(json.dumps(stats), flush=True)
    return stats['accepted']


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('mode', choices=['check', 'validate', 'direct', 'factory', 'graph', 'verify'])
    parser.add_argument('case', choices=CASES, nargs='?')
    parser.add_argument('--model')
    args = parser.parse_args()
    if args.mode == 'verify':
        if not args.case:
            parser.error('verify requires a fixture')
        return verifier(args.case)
    if args.mode in ('direct', 'factory', 'graph') and not args.model:
        parser.error('specify --model for a live run')
    passed = True
    for case in [args.case] if args.case else CASES:
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp).resolve()/case
            if args.mode == 'check':
                check(case)
            elif args.mode == 'validate':
                work, task = setup(folder, case)
                subprocess.run(graph(work, task, args.model or 'offline') + ['--validate-only'], check=True)
            else:
                mode = dict(direct=direct, factory=factory, graph=graph)[args.mode]
                passed &= execute(folder, case, mode, args.model)
    return int(not passed)


if __name__ == '__main__':
    sys.exit(main())
