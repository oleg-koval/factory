import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from lessons import follow_ups


class LessonsTest(unittest.TestCase):
    def test_only_evidenced_recurrences_or_escapes(self):
        with tempfile.TemporaryDirectory() as tmp:
            a, b = [Path(tmp) / name for name in ('alpha', 'beta')]
            a.mkdir()
            b.mkdir()
            row = '| now | 6 | reviewer | check | - | - | cause=C-1; occurrence=1; evidence=phase 4 row 2; escaped_after_pass=no; follow_up=none; owner=n/a; replay=pending |\n'
            (a / 'receipts.md').write_text(row * 2)
            self.assertEqual(follow_ups([a, a]), [])
            for invalid in [row.replace('phase 4 row 2', 'unknown'), row.replace('C-1', 'C-2'),
                            row.replace('occurrence=1', 'occurrence=0'), 'similar error text']:
                (b / 'receipts.md').write_text(invalid)
                self.assertEqual(follow_ups([a, b]), [])
            (b / 'receipts.md').write_text(row)
            self.assertEqual(follow_ups([b, a]), [dict(cause='C-1', sources=['alpha:1', 'beta:1'], escaped=False)])
            (b / 'receipts.md').write_text(row.replace('pass=no', 'pass=yes'))
            self.assertEqual(follow_ups([b]), [dict(cause='C-1', sources=['beta:1'], escaped=True)])


if __name__ == '__main__':
    unittest.main()
