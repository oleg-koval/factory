"""Replay a Factory implementation leaf against a historical regression."""
import argparse
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import time

HERE = Path(__file__).resolve().parent
CASES = {
    'matrix': ('a39b418', 'gate.py', 'In read_matrix, report a truncated AC row missing its status column in reasons by AC ID instead of skipping it. Preserve valid rows.'),
    'workflow': ('0f2d4fc', 'live_delivery.py', 'In required_contexts raise ValueError for workflows rules because status checks cannot prove coverage. Remove obsolete sentinel handling. Preserve required status checks.'),
    'checkout': ('0f2d4fc', 'gate.py', 'In check_delivery use isolation.repo for in-place mode and isolation.worktree otherwise. Preserve all verification checks.'),
    'handoff': ('0f2d4fc', 'claims.py', 'Add optional keyword closed_pr to review_issues. Fetch just that PR, reject mismatched number with ValueError, return empty set if open, apply existing label and branch checks if closed. Preserve normal pagination.'),
    'budget': ('487be93', 'SKILL.md', 'In the Per leaf spawn bullet preserve regular accounting and include the exact sentence on the next line: Overnight: reserve first with `scripts/charge.py` instead.'),
}


def prepare(case, workspace, fixed=False):
    revision, name, request = CASES[case]
    path = name if name == 'SKILL.md' else 'scripts/' + name
    ref = revision if fixed else revision + '^'
    source = subprocess.check_output(['git', 'show', f'{ref}:{path}'], cwd=HERE)
    (workspace / name).write_bytes(source)
    return f'Edit only {name}. {request} This is an isolated source excerpt. Do not commit, access other directories or use the network. External tests run after you finish.'


def direct(task, workspace, model):
    return subprocess.run(['pi', '--provider', 'openai', '--model', model, '--thinking', 'medium',
                           '--no-session', '--no-extensions', '--no-skills', '-p', task],
                          cwd=workspace, stdout=subprocess.DEVNULL).returncode


def proof(case):
    return [sys.executable, '-I', '-B', str(HERE / 'proof.py'), case]


def graph_run(case, task, workspace, model, validate=False):
    graph = json.loads(subprocess.check_output(['zeroshot', 'template', 'show', 'single-worker', '--json']))
    worker, result = graph['root']['children']
    check = dict(worker, name='proof', worker='factory.proof@1')
    del check['instructions']
    branch = result['branches'][0]
    error = branch['when']['value']
    result['branches'].append({
        'when': dict(branch['when'], value=dict(error, name='proof')),
        'node': dict(branch['node'], name='proof_failed', reason='proof_failed')})
    graph['root']['children'].insert(1, check)
    runtime = {'harness': 'pi', 'provider': 'openai',
               'activeMemory': {'repository': False, 'graph': False},
               'globalAgents': {'postmortem': {'enabled': False}},
               'nodes': {'worker': {'kind': 'agent', 'model': model, 'effort': 'medium'},
                         'proof': {'kind': 'script', 'command': proof(case)}}}
    cmd = ['zeroshot', 'run', '--workspace', '--cwd', str(workspace), '--title', 'factory-' + case]
    for flag, data in [('graph', graph), ('runtime-config', runtime), ('input', {'task': task})]:
        path = workspace.parent / (flag + '.json')
        path.write_text(json.dumps(data))
        cmd.extend(['--' + flag, str(path)])
    if validate:
        cmd.append('--validate-only')
    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.stderr:
        print(result.stderr, file=sys.stderr)
    events = [json.loads(line) for line in result.stdout.splitlines()]
    if validate:
        return 0 if result.returncode == 0 and events == [{'valid': True}] else 1
    for event in events:
        if 'runId' in event:
            print('run', event['runId'], flush=True)
            break
    # A suspended run can exit zero without a terminal result.
    status = events[-1].get('status', {}) if events else {}
    return 0 if (result.returncode == 0 and
                 status.get('terminalResult', {}).get('status') == 'succeeded') else 1


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('mode', choices=['check', 'validate', 'direct', 'graph'])
    parser.add_argument('--case', choices=CASES)
    parser.add_argument('--model', help='Pi OpenAI model ID. Required for live runs.')
    args = parser.parse_args()
    if args.mode in ('direct', 'graph') and not args.model:
        parser.error('live runs require --model')
    for case in [args.case] if args.case else CASES:
        with tempfile.TemporaryDirectory(prefix='factory-replay-') as root:
            workspace = Path(root) / 'work'
            workspace.mkdir()
            task = prepare(case, workspace)
            broken = subprocess.run(proof(case), cwd=workspace, capture_output=True)
            if broken.returncode != 1 or not any(
                error in broken.stderr for error in (b'AssertionError', b"unexpected keyword argument 'closed_pr'")
            ):
                raise SystemExit(f'{case}: expected the historical regression, got {broken.stderr!r}')
            if args.mode == 'check':
                prepare(case, workspace, fixed=True)
            elif args.mode == 'validate':
                if graph_run(case, task, workspace, args.model or 'offline', validate=True):
                    raise SystemExit(f'{case}: invalid graph')
                print(case, 'valid')
                continue
            else:
                start = time.monotonic()
                code = (direct(task, workspace, args.model) if args.mode == 'direct'
                        else graph_run(case, task, workspace, args.model))
                print(case, args.mode, round(time.monotonic() - start, 1), 'seconds')
                if code:
                    raise SystemExit(f'{case}: {args.mode} failed')
            subprocess.run(proof(case), cwd=workspace, check=True, stdout=subprocess.DEVNULL)
            print(case, 'passed')


if __name__ == '__main__':
    main()
