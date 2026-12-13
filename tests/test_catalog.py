import json
import unittest
from pathlib import Path

ENGINE = Path(__file__).resolve().parents[1] / 'src' / 'axonloop'


class CatalogTest(unittest.TestCase):
    def test_catalog_references_existing_assets(self):
        cat = json.loads((ENGINE / 'templates' / 'catalog.json').read_text(encoding='utf-8'))
        for tag, names in cat['skills'].items():
            for n in names:
                self.assertTrue((ENGINE / 'catalog' / 'skills' / n / 'SKILL.md').is_file(), f'{tag}: skill {n}')
        for tag, names in cat['agents'].items():
            for n in names:
                self.assertTrue((ENGINE / 'catalog' / 'agents' / f'{n}.md').is_file() or (ENGINE / 'catalog' / 'library' / 'agents' / f'{n}.md').is_file(),
                                f'{tag}: agent {n}')

    def test_superpower_skills_are_core(self):
        core = json.loads((ENGINE / 'templates' / 'catalog.json').read_text(encoding='utf-8'))['skills']['core']
        for n in ('project-architect', 'project-ponytail', 'project-docs'):
            self.assertIn(n, core)


if __name__ == '__main__':
    unittest.main()
