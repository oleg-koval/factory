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


class OvernightTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.addCleanup(os.chdir, Path.cwd())
        os.chdir(tmp.name)
        subprocess.run(['git', 'init', '-qb', 'main'], check=True)
        subprocess.run(['git', '-c', 'user.name=Test', '-c', 'user.email=test@example.com',
                        'commit', '-qm', 'base', '--allow-empty'], check=True)
        subprocess.run(['git', 'worktree', 'add', '-q', '-b', 'factory-night/demo/work', 'night'], check=True)
        os.chdir('night')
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
