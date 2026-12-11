"""Release manifest regression tests without modifying the working tree."""
from pathlib import Path
import tempfile
import unittest
from scripts.set_version import set_version


class ReleaseTest(unittest.TestCase):
    def test_validate_both_before_writing(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            first = root / 'plugin.yaml'
            second = root / 'skills/gifgrep/SKILL.md'
            second.parent.mkdir(parents=True)
            first.write_text('name: gifgrep\nversion: 1.2.3\n')
            for invalid in ('name: gifgrep\n', 'version: 1.2.4\n', 'version: 1.2.3\nversion: 1.2.3\n'):
                second.write_text(invalid)
                with self.assertRaises(ValueError):
                    set_version('1.3.0', root)
                self.assertEqual(first.read_text(), 'name: gifgrep\nversion: 1.2.3\n')
                self.assertEqual(second.read_text(), invalid)
            second.write_text('---\nversion: 1.2.3\n---\n')
            with self.assertRaises(ValueError):
                set_version('1.3.0-rc.1', root)
            set_version('1.3.0', root)
            self.assertEqual(first.read_text(), 'name: gifgrep\nversion: 1.3.0\n')
            self.assertEqual(second.read_text(), '---\nversion: 1.3.0\n---\n')
