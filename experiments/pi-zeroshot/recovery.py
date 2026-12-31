"""Exercise the actual graph with deterministic substitutes for both Pi nodes."""
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import tempfile

import milestone as bench


def simulate(role):
    json.load(sys.stdin)
    marker = Path('.factory') / role
    count = int(marker.read_text()) + 1 if marker.exists() else 1
    marker.write_text(str(count))
    if role == 'worker':
        if count == 2:
            fixed = bench.fixture('matrix', True)[0]
            Path('scripts/gate.py').write_text(fixed['scripts/gate.py'])
            Path(bench.TEST).write_text(bench.MATRIX.replace('AC-2', 'AC-42'))
        print(json.dumps(dict(reviewContext='fixture', reviewResponses=[])))
    else:
        if count in (2, 3):
            os.kill(os.getpid(), signal.SIGKILL)
        print(json.dumps(dict(output=None, signals=dict(verdict='accepted'), diagnostic=dict(message='ok'))))


def interrupted_cli(mode):
    # Same command paths, with a crashing stand-in in place of the model CLI.
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp).resolve()/'matrix'
        work, task = bench.setup(folder, 'matrix')
        cli = folder / ('pi' if mode is bench.direct else 'codex')
        cli.write_text('#!/bin/sh\necho start >> .factory/attempts\nkill -KILL $$\n')
        cli.chmod(0o700)
        env = dict(os.environ, PATH=str(folder) + os.pathsep + os.environ['PATH'])
        for _ in range(2):
            proc = subprocess.run(mode(work, task, 'offline'), cwd=work, env=env, capture_output=True)
            assert proc.returncode != 0
        assert (work/'.factory/attempts').read_text().splitlines() == ['start', 'start']
        state = json.loads((work/'.factory/demo/state.json').read_text())
        assert state['phase'] == '3' and state['next'] == '4'
        assert state['budget']['sessions_used'] == (2 if mode is bench.factory else 0)
        print(mode.__name__, 'interrupted twice, no milestone advancement')


def run():
    interrupted_cli(bench.direct)
    interrupted_cli(bench.factory)
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp).resolve() / 'matrix'
        work, task = bench.setup(folder, 'matrix')
        cmd = bench.graph(work, task, 'offline')
        gp, rp = folder/'graph.json', folder/'runtime-config.json'
        spec, runtime = json.loads(gp.read_text()), json.loads(rp.read_text())
        for node in bench.nodes(spec):
            if 'worker' in node and node['name'] in ('worker', 'code'):
                name = node['name']
                del node['instructions']
                node['worker'] = 'fixture.' + name + '@1'
                runtime['nodes'][name] = dict(kind='script', command=[
                    sys.executable, '-B', str(Path(__file__).resolve()), name])
        gp.write_text(json.dumps(spec))
        rp.write_text(json.dumps(runtime))
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=90)
        events = [json.loads(line) for line in result.stdout.splitlines()]
        assert events and result.returncode == 1, (result.stderr, result.stdout[-500:])
        run_id = events[0]['runId']
        assert events[-1]['status']['terminalResult']['reason'] == 'review_failed'
        print('interrupted', run_id)
        counts = [work/'.factory'/node for node in ('worker', 'code')]
        assert [p.read_text() for p in counts] == ['2', '3']
        subprocess.run(['zeroshot', 'resume', run_id], check=True)
        status = json.loads(subprocess.check_output(['zeroshot', 'watch', run_id], timeout=90).splitlines()[-1])
        print('resumed', status['status']['terminalResult'], [p.read_text() for p in counts])
        assert status['status']['terminalResult']['status'] == 'succeeded'
        assert [p.read_text() for p in counts] == ['2', '4']


if __name__ == '__main__':
    simulate(sys.argv[1]) if len(sys.argv) > 1 else run()
