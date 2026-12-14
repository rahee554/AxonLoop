"""The version is written in four places (VERSION, pyproject, README badge, CHANGELOG); they must always agree."""
import importlib.util, unittest
from pathlib import Path

TOOL = Path(__file__).resolve().parents[1] / 'tools' / 'bump_version.py'


def load():
    spec = importlib.util.spec_from_file_location('bump_version', TOOL)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class VersionSync(unittest.TestCase):
    def test_every_place_carries_the_same_version(self):
        ok, places = load().check()
        self.assertTrue(ok, f'run `python tools/bump_version.py` : {places}')

    def test_bump_rejects_a_bad_version(self):
        with self.assertRaises(SystemExit):
            load().bump('0.7')


if __name__ == '__main__':
    unittest.main()
