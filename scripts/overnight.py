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

import gate
import scope_lock

HERE = Path(__file__).resolve().parent


def clean_env():
    return {k: v for k, v in os.environ.items() if not k.startswith('GIT_')}


def inspect_run(run, pin, *, minimum_leaves=3):
    state = json.loads((run / 'state.json').read_text())
    isolation = state['isolation']
    root = Path.cwd()
    if (state['slug'] != run.name or state['contract_version'] != 2 or
            isolation['mode'] != 'worktree' or Path(isolation['worktree']).resolve() != root or
            not (root / '.git').is_file() or run.resolve() != run):
        raise ValueError('Worktree or contract mismatch')
    def git(*args):
        return subprocess.check_output(['git', *args], text=True, timeout=10, env=clean_env()).strip()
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
                subprocess.run(['git', 'merge-base', '--is-ancestor', sha, 'HEAD'], timeout=10, env=clean_env()).returncode):
            raise ValueError('Milestone commit missing from this branch')
    reasons = []
    gate.check_questions(state, reasons, strict=False)
    if reasons or any(not isinstance(q['text'], str) or
                      not isinstance(q['answer'], (str, type(None))) for q in state.get('open_questions', [])):
        return dict(status='blocked', reason='Malformed question. Repair the run state.', questions=[])
    questions = [q for q in state.get('open_questions', []) if not str(q['answer'] or '').strip()]
    receipt = dict(head=git('rev-parse', 'HEAD'), phase=phase, next=nxt,
                   done=sum(m['status'] == 'done' for m in milestones), total=len(milestones),
                   questions=[q['text'] for q in questions])
    def result(status, reason):
        return dict(receipt, status=status, reason=reason)
    # A worker-written verified receipt cannot authorize a preview.
    if re.search(r'^[ \t]+checkpoint:[ \t]*target:[ \t]*preview\b',
                 (run / 'agent-plan.md').read_text(), re.MULTILINE):
        return result('decision', 'Preview plan requires attended verification. Resume in Factory.')
    if state.get('terminal') or state.get('checkpoint_pending') or any(q['blocking'] for q in questions):
        return result('decision', 'Review terminal, checkpoint or unanswered question in Factory.')
    if (phase, nxt) not in [('3','4'), ('4','4'), ('4','5'), ('5','6')]:
        return result('decision', 'Resume this phase with a human in Factory.')
    checked = subprocess.run([sys.executable, HERE / 'gate.py', run, '--phase', phase],
                          stdout=sys.stderr, timeout=60, env=clean_env())
    if checked.returncode:
        return result('blocked', 'Inspect the failed Factory phase gate.')
    if phase == '5':
        return result('review', 'Phase 5 passed. Review ac-matrix.md and receipts.md in Phase 6.')
    budget = state['budget']
    for kind in ('sessions', 'leaves'):
        used, limit = budget[kind + '_used'], budget[kind + '_max']
        if type(used) is not int or type(limit) is not int or not 0 <= used < limit:
            return result('blocked', 'Factory budget unavailable or exhausted.')
    if budget['leaves_max'] - budget['leaves_used'] < minimum_leaves:
        return result('blocked', 'Insufficient leaf budget for this phase.')
    return result('ready', 'Continue phase ' + nxt)


def git_write_roots(slug):
    """Allow local checkpoint writes only in a dedicated linked worktree."""
    def path(flag):
        return Path(subprocess.check_output(['git', 'rev-parse', flag], text=True, timeout=10, env=clean_env()).strip()).absolute()
    common = path('--git-common-dir')
    linked = path('--git-dir')
    branch = subprocess.check_output(['git', 'branch', '--show-current'], text=True, timeout=10, env=clean_env()).strip()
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
    with (run / '.overnight.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        common = subprocess.check_output(['git', 'rev-parse', '--git-common-dir'],
                                         text=True, timeout=10, env=clean_env()).strip()
        pending = Path(common) / ('factory-night-' + slug + '.pending')
        if pending.exists():
            return dict(status='blocked', reason='Reconcile interrupted step and pending marker.', questions=[])
        before = inspect_run(run, pin)
        if not step or before['status'] != 'ready':
            return before
        command = ['bash', HERE / 'run.sh', slug, '--runner', 'codex', '--max', '1',
                   '--', '--ignore-user-config', '--sandbox', 'workspace-write', '--ephemeral']
        for root in git_write_roots(slug):
            command.extend(['--add-dir', str(root)])
        with pending.open('x') as marker:
            json.dump(before, marker)
            marker.flush()
            os.fsync(marker.fileno())
        child = subprocess.run(command, env=dict(clean_env(), FACTORY_OVERNIGHT='1'),
                               stdin=subprocess.DEVNULL, stdout=sys.stderr, pass_fds=(lock.fileno(),))
        after = inspect_run(run, pin)
        if before['head'] != after.get('head') and before['next'] == '4':
            state = json.loads((run / 'state.json').read_text())
            closed = any(m['status'] == 'done' and after.get('head', '').startswith(m['sha'])
                         for m in state['milestones'])
            if not closed or after['status'] == 'blocked':
                return dict(after, status='blocked', reason='Reconcile unrecorded milestone commit.')
        if child.returncode:
            after.update(status='blocked', reason='Runner failed. Reconcile worktree before retry.')
        else:
            pending.unlink()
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
