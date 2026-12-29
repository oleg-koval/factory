"""One independent boundary check per case, run only after the agents finish."""
import subprocess
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path.cwd()/'scripts'))


def matrix():
    import gate
    with tempfile.TemporaryDirectory() as d:
        Path(d, 'ac-matrix.md').write_text(
            '| AC | evidence | owner | Status |\n|---|---|---|---|\n'
            '| AC-8 | t | agent | met |\n| AC-9 | t | agent |\n')
        reasons = []
        rows = gate.read_matrix(d, reasons)
        assert ('AC-8', 'met') in rows and len(reasons) == 1 and 'AC-9' in reasons[0]


def claims():
    import claims as api
    wrong = dict(number=18, state='closed', labels=[dict(name='ready')],
                 head=dict(ref='factory/issue-7', repo=dict(full_name='owner/repo')))
    with patch.object(api, 'read_gh', return_value=wrong):
        try:
            result = api.review_issues('owner/repo', 'ready', closed_pr=17)
        except ValueError:
            return
        assert not result


def retry():
    import dispatch
    with tempfile.TemporaryDirectory() as d:
        root = Path(d)
        (root/'active').write_text('owner/repo#7\n')
        (root/'worker-succeeded').write_text('owner/repo#8\n')
        (root/'handoff.json').write_text('12')
        args = ['dispatch', '--repo', 'owner/repo', '--review-cap', '1',
                '--enable', '--scheduler-dir', d, '--', 'worker']
        with patch.object(sys, 'argv', args), patch.object(dispatch, 'queue') as queue, \
                patch.object(dispatch.subprocess, 'run') as worker:
            assert dispatch.main() == 1
            queue.assert_not_called()
            worker.assert_not_called()
            assert (root/'active').read_text() == 'owner/repo#7\n'


def snapshot():
    import approval
    with tempfile.TemporaryDirectory() as d:
        root = Path(d)
        git = approval.git
        git(root, 'init')
        git(root, '-c', 'user.name=Replay', '-c', 'user.email=test@example.invalid',
            'commit', '--allow-empty', '-m', 'test: base')
        (root/'binary').write_bytes(b'\x00first')
        git(root, 'add', 'binary')
        index = git(root, 'write-tree')
        (root/'binary').write_bytes(b'\x00second')
        _, tree, diff, _ = approval.snapshot(root)
        assert b'GIT binary patch' in diff and tree != index and git(root, 'write-tree') == index


def gitlink():
    """Post-run probe suggested by the Pi review, excluded from the initial score."""
    import approval
    with tempfile.TemporaryDirectory() as d:
        root = Path(d)
        child = root / 'component'
        child.mkdir()
        git = approval.git
        for repo in (root, child):
            git(repo, 'init')
            git(repo, 'config', 'user.name', 'Replay')
            git(repo, 'config', 'user.email', 'test@example.invalid')
        git(child, 'commit', '--allow-empty', '-m', 'test: first')
        git(root, 'add', 'component')
        git(root, 'commit', '-m', 'test: record gitlink')
        git(child, 'commit', '--allow-empty', '-m', 'test: second')
        git(root, 'config', 'diff.submodule', 'log')
        _, tree, diff, _ = approval.snapshot(root)
        subprocess.run(['git', 'apply', '--cached', '--binary'], cwd=root, input=diff, check=True)
        assert git(root, 'write-tree') == tree


def body():
    import approval
    template = '# Release\n## Proof'
    for text, expected in [('<!--\nonly a comment\n-->', False), ('### Test\nPassed', True)]:
        try:
            approval.validate_pr_body(template, template + '\n' + text)
        except ValueError:
            assert not expected
        else:
            assert expected


if __name__ == '__main__':
    dict(gitlink=gitlink, matrix=matrix, claims=claims, retry=retry, snapshot=snapshot, body=body)[sys.argv[1]]()
