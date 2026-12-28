"""Independent regression probes. Run in the disposable fixture directory."""
import contextlib
import io
from pathlib import Path
import sys
import tempfile
from unittest.mock import patch

# Load only the historical module under test from the fixture.
sys.path.append(str(Path(__file__).resolve().parents[2] / 'scripts'))


def matrix():
    import gate
    with tempfile.TemporaryDirectory() as root:
        Path(root, 'ac-matrix.md').write_text(
            '| AC | Test | Status |\n|---|---|---|\n| AC-1 | t | met |\n| AC-2 | t |\n')
        reasons = []
        rows = gate.read_matrix(root, reasons)
        assert ('AC-1', 'met') in rows and any('AC-2' in r for r in reasons)


def workflow():
    import live_delivery as live
    pr = {'baseRef': {'branchProtectionRule': {'requiredStatusCheckContexts': ['ci']}},
          'baseRefName': 'main'}
    with patch.object(live, 'read_gh', return_value=[[]]) as read:
        assert live.required_contexts('x/y', pr, 'main') == {'ci'}
        read.return_value = [[{'type': 'workflows'}]]
        try:
            live.required_contexts('x/y', pr, 'main')
        except ValueError:
            return
        raise AssertionError('unverified workflows accepted')


def checkout():
    import gate
    head = 'a' * 40
    state = {'delivery': {'commit': head, 'open_accepted_by': 'fixture', 'pr': 'https://github.com/x/y/pull/1'}}
    for mode, key in [('in-place', 'repo'), ('worktree', 'worktree')]:
        state['isolation'] = {'mode': mode, key: '/fixture', 'base': 'main'}
        reasons = []
        with tempfile.TemporaryDirectory() as root, patch.object(
            gate.subprocess, 'check_output', side_effect=['https://github.com/x/y.git', head]
        ) as git, patch.object(gate, 'observe', return_value={'state': 'OPEN', 'verdict': 'green'}):
            gate.check_delivery(state, root, reasons, pending=False)
            assert not reasons and git.call_args.args[0][2] == '/fixture', reasons


def handoff():
    import claims
    pr = {'number': 7, 'state': 'open', 'labels': [{'name': 'ready'}],
          'head': {'ref': 'factory/issue-3', 'repo': {'full_name': 'x/y'}}}
    with patch.object(claims, 'read_gh', return_value=[[pr]]) as read:
        assert claims.review_issues('x/y', 'ready') == {3}
        read.return_value = pr
        assert claims.review_issues('x/y', 'ready', closed_pr=7) == set()
        pr['state'] = 'closed'
        assert claims.review_issues('x/y', 'ready', closed_pr=7) == {3}
        try:
            claims.review_issues('x/y', 'ready', closed_pr=8)
        except ValueError:
            return
        raise AssertionError('wrong PR accepted')


def budget():
    bullet = Path('SKILL.md').read_text().split('- Per leaf spawn:')[1].split('\n- ')[0]
    assert 'leaves_used' in bullet and 'Overnight: reserve first with `scripts/charge.py` instead.' in bullet


if __name__ == '__main__':
    probe, target = {
        'matrix': (matrix, 'gate.py'),
        'checkout': (checkout, 'gate.py'),
        'handoff': (handoff, 'claims.py'),
        'workflow': (workflow, 'live_delivery.py'),
        'budget': (budget, 'SKILL.md'),
    }[sys.argv[1]]
    if not Path(target).is_file() or Path(target).is_symlink():
        raise SystemExit('missing or redirected fixture')
    if target.endswith('.py'):
        import importlib.util
        spec = importlib.util.spec_from_file_location(Path(target).stem, target)
        module = importlib.util.module_from_spec(spec)
        sys.modules[spec.name] = module
        spec.loader.exec_module(module)
    with contextlib.redirect_stdout(io.StringIO()):
        probe()
    print('null')
