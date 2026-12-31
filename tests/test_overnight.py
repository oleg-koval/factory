import fcntl
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
import charge
import overnight
import scope_lock
import zeroshot_leaf


class OvernightTest(unittest.TestCase):
    def setUp(self):
        # An attended parent may be using Pi while these fixtures exercise overnight mode.
        self.enterContext(patch.dict(os.environ, FACTORY_ZEROSHOT_MODEL='', FACTORY_PI_MODEL=''))
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.addCleanup(os.chdir, Path.cwd())
        os.chdir(tmp.name)
        subprocess.run(['git', 'init', '-qb', 'main'], check=True)
        subprocess.run(['git', '-c', 'user.name=Test', '-c', 'user.email=test@example.com',
                        'commit', '-qm', 'base', '--allow-empty'], check=True)
        subprocess.run(['git', 'worktree', 'add', '-q', '-b', 'factory-night/demo/work', 'night'], check=True)
        os.chdir('night')
        os.environ['FACTORY_PI_BIN'] = str(Path.cwd() / 'pi')
        os.environ['PI_CODING_AGENT_DIR'] = str(Path.cwd())
        self.run = Path.cwd() / '.factory' / 'demo'
        self.run.mkdir(parents=True)
        (self.run / 'human-plan.md').write_text('## Milestones\nM1: approved slice\nFlag key: none\n')
        (self.run / 'agent-plan.md').write_text('## Invariants\nnone\nM1: approved slice\n  tracer: end to end\n  checkpoint: target: none; demo: local demo\n')
        scope_lock.seal(self.run)
        self.pin = scope_lock.digest(self.run / 'scope-lock.json')
        self.state = dict(slug='demo', source='text', input='demo', depth='light', phase='3', next='4',
                          milestone='M1', bindings_file='roles.json', contract_version=2, terminal=None,
                          loops=dict(reproduce=0, plan_equivalence=0, fixer={}), milestones=[],
                          isolation=dict(mode='worktree', worktree=str(Path.cwd()), branch='factory-night/demo/work'),
                          budget=dict(sessions_used=0, sessions_max=2, leaves_used=0, leaves_max=10))
        self.state['class'] = 'feature'

    def check_run(self, step=False):
        (self.run / 'state.json').write_text(json.dumps(self.state))
        return overnight.execute('demo', self.pin, step)

    def test_zeroshot_routing(self):
        self.check_run()
        for runner in ('claude', 'codex'):
            stub = Path.cwd() / runner
            stub.write_text('#!/bin/sh\necho "$@"\n')
            stub.chmod(0o700)
            for model, auto in [('', ''), ('example', ''), ('', 'example')]:
                self.check_run()
                env = dict(os.environ, FACTORY_ZEROSHOT_MODEL=model, FACTORY_PI_MODEL=auto, FACTORY_OVERNIGHT='0',
                           PATH=str(Path.cwd()) + os.pathsep + os.environ['PATH'])
                result = subprocess.run(['bash', ROOT / 'scripts/run.sh', 'demo', '--runner', runner,
                                         '--max', '1'], env=env, text=True, capture_output=True, check=True)
                self.assertEqual('zeroshot_leaf.py' in result.stdout, bool(model or auto))

    def test_pi_route(self):
        plan = self.run / 'agent-plan.md'
        original = plan.read_text()
        for risk in ('', '## Reuse index\n  risk: low', '  risk: high', '  risk: low\n  risk: high', '  risk: low\nM2: another',
                     '  risk: low\nINV-1: shared counter'):
            plan.write_text(original + risk + '\n')
            self.assertEqual(zeroshot_leaf.select_route(self.run, self.state), 'zeroshot-pi')
        plan.write_text(original + '  risk: low\n')
        for change in (dict(depth='full'), {'class': 'incident'}, {'class': 'bug'}):
            self.assertEqual(zeroshot_leaf.select_route(self.run, self.state | change), 'zeroshot-pi')
        with patch.dict(os.environ, FACTORY_ZEROSHOT_MODEL='pinned'):
            self.assertEqual(zeroshot_leaf.select_route(self.run, self.state), 'zeroshot-pi')

    @patch.dict(os.environ, FACTORY_OVERNIGHT='0')
    def test_direct_pi(self):
        plan = self.run / 'agent-plan.md'
        plan.write_text(plan.read_text() + '  risk: low\n')
        scope_lock.seal(self.run)
        self.state['budget']['leaves_max'] = 1
        state = self.run / 'state.json'
        state.write_text(json.dumps(self.state))
        pi = Path(os.environ['FACTORY_PI_BIN'])
        pi.write_text('#!/bin/sh\necho wrong-cli\n')
        pi.chmod(0o700)
        os.environ['FACTORY_PI_MODEL'] = 'example'
        with self.assertRaisesRegex(ValueError, 'coding agent'):
            zeroshot_leaf.execute('demo', 'apply')
        self.assertEqual(json.loads(state.read_text()), self.state)
        pi.write_text('#!/bin/sh\nif [ "$1" = --version ]; then echo 1.12.0; exit; fi\nexit 2\n')
        with self.assertRaisesRegex(ValueError, 'credentials unavailable'):
            zeroshot_leaf.execute('demo', 'apply')
        self.assertEqual(json.loads(state.read_text()), self.state)
        pi.write_text('#!/bin/sh\nif [ "$1" = --version ]; then echo 1.12.0; exit; fi\nif [ "$1" = auth ]; then exit 0; fi\necho "$@" > called\n')
        zeroshot_leaf.execute('demo', 'apply')
        self.assertIn('--model example', Path('called').read_text())
        self.assertIn('direct-pi', (self.run / 'receipts.md').read_text())
        self.assertEqual(json.loads(state.read_text())['budget']['leaves_used'], 1)
        with self.assertRaisesRegex(ValueError, 'budget'):
            zeroshot_leaf.execute('demo', 'apply')

    def test_pi_managed_binary_and_read_only_profile(self):
        home = Path.cwd()
        agent = home / '.pi/agent'
        (agent / 'bin').mkdir(parents=True)
        managed = agent / 'bin/pi'
        managed.write_text('#!/bin/sh\necho 1.12.0\n')
        managed.chmod(0o700)
        (agent / 'auth.json').write_text('{"openai":{"type":"oauth","access":"test","refresh":"private"},"other":{}}')
        with patch.dict(os.environ, HOME=str(home), FACTORY_PI_BIN=''):
            self.assertEqual(zeroshot_leaf.executable(), str(managed))
        env = {'PI_CODING_AGENT_DIR': str(agent)}
        with patch.object(tempfile, 'TemporaryDirectory', side_effect=PermissionError):
            zeroshot_leaf.prepare_profile(env, home)
        local = Path(env['PI_CODING_AGENT_DIR'])
        self.assertNotEqual(local, agent)
        self.assertEqual(json.loads((local / 'auth.json').read_text()), {'openai': {'type': 'oauth', 'access': 'test', 'refresh': ''}})
        self.assertEqual((local / 'auth.json').stat().st_mode & 0o777, 0o600)

    def test_zeroshot_refuses_unknown_template(self):
        with self.assertRaisesRegex(ValueError, 'template'):
            zeroshot_leaf.configure({'kind': 'loop', 'name': 'change_loop'}, 'example')

    def test_zeroshot_leaf(self):
        self.state['budget']['leaves_max'] = 3
        self.check_run()
        pi = Path.cwd() / 'pi'
        pi.write_text('#!/bin/sh\nif [ "$1" = --version ]; then echo 1.12.0; exit; fi\nif [ "$1" = auth ]; then exit 0; fi\necho called >> calls\n')
        pi.chmod(0o700)
        zs = Path.cwd() / 'zeroshot'
        zs.write_text("""#!/bin/sh
set -e
if [ "$1" = template ]; then
  echo '{"kind":"loop","name":"change_loop","steps":[
    {"kind":"step","name":"worker"},{"kind":"verifier","name":"acceptance"},
    {"kind":"verifier","name":"code"}]}'
  exit
fi
grep -q '"maxIterations": 3' "$7" || exit 1
pi worker
pi acceptance &
reviewer=$!
pi code
wait "$reviewer"
if pi extra 2>/dev/null; then exit 1; fi
""")
        zs.chmod(0o700)
        with patch.dict(os.environ, FACTORY_ZEROSHOT_MODEL='example', FACTORY_OVERNIGHT='0',
                        PATH=str(Path.cwd()) + os.pathsep + os.environ['PATH']):
            zeroshot_leaf.execute('demo', 'apply the approved fix')
            self.assertEqual(Path('calls').read_text().splitlines(), ['called'] * 3)
            self.assertEqual((self.run / 'receipts.md').read_text().count('zeroshot-pi'), 3)
            self.state['budget']['leaves_used'] = 3
            self.assertEqual(json.loads((self.run / 'state.json').read_text()), self.state)
            with self.assertRaisesRegex(ValueError, 'budget'):
                zeroshot_leaf.execute('demo', 'retry')
            self.state['budget']['leaves_used'] = 0
            self.check_run()
            zs.write_text(zs.read_text().replace('pi worker', 'exit 9'))
            with self.assertRaises(subprocess.CalledProcessError):
                zeroshot_leaf.execute('demo', 'failed graph')
            (self.run / 'agent-plan.md').write_text('drift')
            with self.assertRaisesRegex(ValueError, 'scope'):
                zeroshot_leaf.execute('demo', 'retry')

    def test_zeroshot_post_run_guards(self):
        pi = Path.cwd() / 'pi'
        pi.write_text('#!/bin/sh\nif [ "$1" = --version ]; then echo 1.12.0; exit; fi\nif [ "$1" = auth ]; then exit 0; fi\nexit 0\n')
        pi.chmod(0o700)
        zs = Path.cwd() / 'zeroshot'
        zs.write_text("""#!/bin/sh
set -e
if [ "$1" = template ]; then echo '{}'; exit; fi
pi worker
pi acceptance
pi code
case "$DRIFT" in
  boolean) sed 's/"sessions_used": 0/"sessions_used": false/' .factory/demo/state.json > changed
           mv changed .factory/demo/state.json ;;
  numeric) sed 's/"sessions_used": 0/"sessions_used": 0.0/' .factory/demo/state.json > changed
           mv changed .factory/demo/state.json ;;
  state) sed 's/"phase": "3"/"phase": "4"/' .factory/demo/state.json > changed
         mv changed .factory/demo/state.json ;;
  scope) echo drift >> .factory/demo/agent-plan.md ;;
  branch) git checkout -qb other ;;
  head) git -c user.name=Test -c user.email=test@example.com commit -qm drift --allow-empty ;;
esac
exit "$EXIT_CODE"
""")
        zs.chmod(0o700)
        plan = self.run / 'agent-plan.md'
        original = plan.read_text()
        with patch.object(zeroshot_leaf, 'configure', return_value={}), patch.dict(
                os.environ, FACTORY_ZEROSHOT_MODEL='example', FACTORY_OVERNIGHT='0',
                PATH=str(Path.cwd()) + os.pathsep + os.environ['PATH']):
            for drift in ('boolean', 'numeric', 'state', 'scope', 'branch', 'head'):
                for code in ('0', '9'):
                    with self.subTest(drift=drift, code=code):
                        self.check_run()
                        os.environ.update(DRIFT=drift, EXIT_CODE=code)
                        with self.assertRaisesRegex(ValueError, 'changed during implementation'):
                            zeroshot_leaf.execute('demo', 'apply the approved fix')
                        if drift == 'scope':
                            plan.write_text(original)
                        if drift == 'branch':
                            subprocess.run(['git', 'checkout', '-q', self.state['isolation']['branch']], check=True)
                            subprocess.run(['git', 'branch', '-d', 'other'], check=True)

    def test_zeroshot_state_serialization(self):
        pi = Path.cwd() / 'pi'
        pi.write_text('#!/bin/sh\nif [ "$1" = --version ]; then echo 1.12.0; exit; fi\nif [ "$1" = auth ]; then exit 0; fi\nexit 0\n')
        pi.chmod(0o700)
        zs = Path.cwd() / 'zeroshot'
        zs.write_text(f'#!{sys.executable}\n' + """import json
import os
from pathlib import Path
import subprocess
import sys

if sys.argv[1] == 'template':
    print('{}')
else:
    for role in ('worker', 'acceptance', 'code'):
        subprocess.run(['pi', role], check=True)
    state = Path('.factory/demo/state.json')
    state.write_text(json.dumps(json.loads(state.read_text()), sort_keys=True, indent=2))
    sys.exit(int(os.environ['EXIT_CODE']))
""")
        zs.chmod(0o700)
        with patch.object(zeroshot_leaf, 'configure', return_value={}), patch.dict(
                os.environ, FACTORY_ZEROSHOT_MODEL='example', FACTORY_OVERNIGHT='0',
                PATH=str(Path.cwd()) + os.pathsep + os.environ['PATH']):
            for code in ('0', '9'):
                with self.subTest(code=code):
                    self.check_run()
                    os.environ['EXIT_CODE'] = code
                    if code == '0':
                        zeroshot_leaf.execute('demo', 'apply the approved fix')
                    else:
                        with self.assertRaises(subprocess.CalledProcessError) as raised:
                            zeroshot_leaf.execute('demo', 'failed graph')
                        self.assertEqual(raised.exception.returncode, 9)
                    after = json.loads((self.run / 'state.json').read_text())
                    self.assertEqual(after['budget']['leaves_used'], 3)
                    after['budget']['leaves_used'] = 0
                    self.assertEqual(after, self.state)

    def test_refuses_drift_and_reseal(self):
        (self.run / 'agent-plan.md').write_text('replacement')
        scope_lock.seal(self.run)
        with self.assertRaises(ValueError):
            self.check_run(True)

    def test_rejects_legacy_contract_version(self):
        self.state['contract_version'] = 1
        with self.assertRaisesRegex(ValueError, 'Worktree or contract mismatch'):
            self.check_run()

    def test_rejects_mismatched_worktree(self):
        self.state['isolation']['worktree'] = str(Path.cwd().parent)
        with self.assertRaisesRegex(ValueError, 'Worktree or contract mismatch'):
            self.check_run()

    def test_rejects_mismatched_branch(self):
        self.state['isolation']['branch'] = 'main'
        with self.assertRaisesRegex(ValueError, 'Branch changed'):
            self.check_run()

    def test_rejects_missing_commit(self):
        self.state['milestones'] = [dict(status='done', sha='0'*40)]
        with self.assertRaisesRegex(ValueError, 'Milestone commit'):
            self.check_run(True)

    def test_repository_selection_is_not_inherited(self):
        with patch.dict(os.environ, GIT_DIR='/missing', GIT_COMMON_DIR='/wrong', GIT_WORK_TREE='/wrong'):
            self.assertEqual(self.check_run()['status'], 'ready')
            self.assertEqual(len(overnight.git_write_roots('demo')), 4)

    def test_malformed_answered_question_blocks(self):
        for bad in [None, 'bad', dict(id='B', text='why?', owner='user', answer='yes')]:
            self.state['open_questions'] = [bad]
            self.assertEqual(self.check_run(True)['status'], 'blocked')

    def test_lock_survives_reseal(self):
        with (self.run / '.overnight.lock').open('a') as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            scope_lock.seal(self.run)
            with self.assertRaises(BlockingIOError):
                self.check_run(True)

    def test_interrupted_charge_preserves_state_and_leaf_limit(self):
        state = self.run / 'state.json'
        self.check_run()
        with patch('charge.os.replace', side_effect=OSError('interrupted')):
            with self.assertRaises(OSError):
                charge.charge(state, 'sessions')
        self.assertEqual(json.loads(state.read_text()), self.state)
        self.state['budget']['leaves_used'] = self.state['budget']['leaves_max'] - 1
        self.assertEqual(self.check_run(True)['status'], 'blocked')
        charge.charge(state, 'leaves')
        with self.assertRaises(ValueError):
            charge.charge(state, 'leaves')

    def test_preview_cannot_be_self_verified(self):
        plan = self.run / 'agent-plan.md'
        plan.write_text(plan.read_text().replace('target: none', 'target: preview'))
        scope_lock.seal(self.run)
        self.pin = scope_lock.digest(self.run / 'scope-lock.json')
        self.state['milestones'] = [dict(status='done', sha=subprocess.check_output(
            ['git','rev-parse','HEAD'], text=True).strip(), checkpoint=dict(target='preview',status='verified'))]
        self.assertEqual(self.check_run(True)['status'], 'decision')

    def test_unrecorded_commit_stays_blocked(self):
        cli = Path.cwd().parent / 'codex'
        cli.write_text('#!/bin/sh\ngit -c user.name=Test -c user.email=test@example.com commit --allow-empty -qm change\n')
        cli.chmod(0o700)
        with patch.dict(os.environ, PATH=str(cli.parent) + ':' + os.environ['PATH']):
            self.assertIn('unrecorded', self.check_run(True)['reason'])
        self.assertIn('pending', overnight.execute('demo', self.pin, False)['reason'])

    def test_stops(self):
        self.state['budget']['sessions_used'] = 2
        self.assertEqual(self.check_run(True)['status'], 'blocked')
        self.state['checkpoint_pending'] = 'M1'
        self.assertEqual(self.check_run(True)['status'], 'decision')
        self.state['checkpoint_pending'] = None
        self.state['open_questions'] = [dict(id='B', owner='user', blocking=True, text='Choose A?', answer=None)]
        self.assertEqual(self.check_run(True)['questions'], ['Choose A?'])

    def test_git_write_scope(self):
        roots = overnight.git_write_roots('demo')
        self.assertEqual(len(roots), 4)
        self.assertTrue(str(roots[2]).endswith('/refs/heads/factory-night/demo'))
        with self.assertRaises(ValueError):
            overnight.git_write_roots('different')

    def test_failed_session_is_charged(self):
        cli = Path.cwd().parent / 'codex'
        cli.write_text('#!/bin/sh\nexit 1\n')
        cli.chmod(0o700)
        with patch.dict(os.environ, PATH=str(cli.parent) + ':' + os.environ['PATH']):
            self.assertEqual(self.check_run(True)['status'], 'blocked')
        self.assertEqual(json.loads((self.run / 'state.json').read_text())['budget']['sessions_used'], 1)

    def test_one_session(self):
        cli = Path.cwd().parent / 'codex'
        cli.write_text('#!/bin/sh\ncase "$*" in *"Unattended local work only"*) exit 0;; *) exit 1;; esac\n')
        cli.chmod(0o700)
        with patch.dict(os.environ, PATH=str(cli.parent) + ':' + os.environ['PATH']):
            self.assertEqual(self.check_run(True)['status'], 'ready')
        self.assertEqual(json.loads((self.run / 'state.json').read_text())['budget']['sessions_used'], 1)
