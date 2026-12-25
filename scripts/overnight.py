#!/usr/bin/env python3
"""Inspect or advance one approved local Factory milestone. Emit one JSON receipt."""
import argparse
import fcntl
import json
import os
from pathlib import Path
import re
import subprocess
import sys

import scope_lock

HERE = Path(__file__).resolve().parent


def inspect_run(run, pin):
    state = json.loads((run / 'state.json').read_text())
    isolation = state['isolation']
    root = Path.cwd()
    if (state['slug'] != run.name or state['contract_version'] != 2 or
            isolation['mode'] != 'worktree' or Path(isolation['worktree']).resolve() != root or
            not (root / '.git').is_file() or run.resolve() != run):
        raise ValueError('Worktree or contract mismatch')
    def git(*args):
        return subprocess.check_output(['git', *args], text=True, timeout=10).strip()
    if (git('branch', '--show-current') != isolation['branch'] or not isolation['branch'] or
            Path(git('rev-parse', '--git-dir')).resolve() == Path(git('rev-parse', '--git-common-dir')).resolve()):
        raise ValueError('Branch changed')
    if scope_lock.verify(run) or scope_lock.digest(run / 'scope-lock.json') != pin:
        raise ValueError('Approved scope changed')
    phase = state['phase']
    nxt = state.get('next') or phase
    milestones = state['milestones']
    for milestone in milestones:
        if milestone['status'] != 'done':
            continue
        sha = milestone.get('sha') or ''
        if (not re.fullmatch('[a-f0-9]{7,40}', sha) or
                subprocess.run(['git', 'merge-base', '--is-ancestor', sha, 'HEAD'], timeout=10).returncode):
            raise ValueError('Milestone commit missing from this branch')
    questions = [q for q in state.get('open_questions', []) if not str(q['answer'] or '').strip()]
    if any(type(q['blocking']) is not bool or not isinstance(q['text'], str) for q in questions):
        raise ValueError('Malformed question')
    receipt = dict(head=git('rev-parse', 'HEAD'), phase=phase, next=nxt,
                   done=sum(m['status'] == 'done' for m in milestones), total=len(milestones),
                   questions=[q['text'] for q in questions])
    def result(status, reason):
        return dict(receipt, status=status, reason=reason)
    if state.get('terminal') or state.get('checkpoint_pending') or any(q['blocking'] for q in questions):
        return result('decision', 'Review terminal, checkpoint or unanswered question in Factory.')
    if (phase, nxt) not in [('3','4'), ('4','4'), ('4','5'), ('5','6')]:
        return result('decision', 'Resume this phase with a human in Factory.')
    gate = subprocess.run([sys.executable, HERE / 'gate.py', run, '--phase', phase],
                          stdout=sys.stderr, timeout=60)
    if gate.returncode:
        return result('blocked', 'Inspect the failed Factory phase gate.')
    if phase == '5':
        return result('review', 'Phase 5 passed. Review ac-matrix.md and receipts.md in Phase 6.')
    budget = state['budget']
    for kind in ('sessions', 'leaves'):
        used, limit = budget[kind + '_used'], budget[kind + '_max']
        if type(used) is not int or type(limit) is not int or not 0 <= used < limit:
            return result('blocked', 'Factory budget unavailable or exhausted.')
    return result('ready', 'Continue phase ' + nxt)


def git_write_roots(slug):
    """Allow local checkpoint writes only in a dedicated linked worktree."""
    def path(flag):
        return Path(subprocess.check_output(['git', 'rev-parse', flag], text=True, timeout=10).strip()).absolute()
    common = path('--git-common-dir')
    linked = path('--git-dir')
    branch = subprocess.check_output(['git', 'branch', '--show-current'], text=True, timeout=10).strip()
    if (branch != f'factory-night/{slug}/work' or common.name != '.git' or
            linked.parent != common / 'worktrees' or
            Path((linked / 'gitdir').read_text().strip()).resolve() != Path.cwd() / '.git'):
        raise ValueError('Expected dedicated factory-night/SLUG/work branch')
    roots = [linked, common / 'objects', common / 'refs/heads/factory-night' / slug,
             common / 'logs/refs/heads/factory-night' / slug]
    if any(not root.is_dir() or root.resolve() != root for root in roots):
        raise ValueError('Missing or redirected Git directory')
    return roots


def execute(slug, pin, step):
    if not re.fullmatch('[a-z0-9][a-z0-9._-]{0,79}', slug) or '..' in slug:
        raise ValueError('Invalid slug')
    run = Path.cwd() / '.factory' / slug
    with (run / 'scope-lock.json').open() as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        before = inspect_run(run, pin)
        if not step or before['status'] != 'ready':
            return before
        command = ['bash', HERE / 'run.sh', slug, '--runner', 'codex', '--max', '1',
                   '--', '--ignore-user-config', '--sandbox', 'workspace-write', '--ephemeral']
        for root in git_write_roots(slug):
            command.extend(['--add-dir', str(root)])
        child = subprocess.run(command, env=dict(os.environ, FACTORY_OVERNIGHT='1'),
                               stdin=subprocess.DEVNULL, stdout=sys.stderr, pass_fds=(lock.fileno(),))
        after = inspect_run(run, pin)
        if child.returncode:
            after.update(status='blocked', reason='Runner failed. Reconcile worktree before retry.')
        return after


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('slug')
    parser.add_argument('scope_sha256')
    parser.add_argument('--step', action='store_true')
    args = parser.parse_args()
    try:
        print(json.dumps(execute(args.slug, args.scope_sha256, args.step)))
    except (OSError, ValueError, TypeError, KeyError, subprocess.SubprocessError) as error:
        print(error, file=sys.stderr)
        print(json.dumps(dict(status='blocked', reason='Check isolation, scope and state.', questions=[])))
        sys.exit(1)
