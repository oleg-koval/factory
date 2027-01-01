"""Export Factory tasks for Zeroshot bench or grade a disposable result checkout."""
import argparse
import json
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import replay


def scenario(case):
    revision, name, request = replay.CASES[case]
    path = name if name == 'SKILL.md' else 'scripts/' + name
    # The excerpt replay gives the worker the literal answer for this wording test.
    if case == 'budget':
        request = ('In the Per leaf spawn bullet, keep ordinary leaf accounting. '
                   'Explain how overnight workers reserve a leaf before launch without counting it twice.')
    parent = subprocess.check_output(
        ['git', 'rev-parse', '--verify', revision + '^'], cwd=replay.HERE, text=True
    ).strip()
    return {
        'schema': 'zeroshot.benchmark-scenario/v1',
        'startCommit': parent,
        'input': {'task': f'Edit only {path}. {request}'},
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('case', choices=replay.CASES)
    parser.add_argument('--grade', type=Path, metavar='CHECKOUT',
                        help='execute the focused probe in an isolated, reviewed result checkout')
    args = parser.parse_args()
    if args.grade is None:
        print(json.dumps(scenario(args.case), indent=2))
        return
    root = args.grade.resolve(strict=True)
    directory = root if args.case == 'budget' else root / 'scripts'
    if directory.is_symlink():
        parser.error('refusing redirected scripts directory')
    subprocess.run(replay.proof(args.case), cwd=directory, check=True)


if __name__ == '__main__':
    main()
