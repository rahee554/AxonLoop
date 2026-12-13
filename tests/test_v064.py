"""0.6.4: task-based agent names (implementer*), update renames the old workers, labels fall back to the task title."""
import json, sys, tempfile, unittest
from pathlib import Path
import support
support.require_full()  # slow end-to-end: set AXONLOOP_FULL_TESTS=1 to run

sys.path[:0] = [str(support.SRC), str(support.ENGINE / 'core')]
import agent_manager


class V064(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.root = Path(self.tmp.name) / 'p'; self.root.mkdir()
        support.install(self.root)

    def tearDown(self): self.tmp.cleanup()

    def agents(self): return self.root / '.claude/agents'

    def test_catalog_ships_role_names_only(self):
        for n in ('implementer-quick', 'implementer', 'implementer-deep'):
            self.assertTrue((self.agents() / f'{n}.md').is_file(), n)
            self.assertIn('model: opus' if n == 'implementer-deep' else 'model: sonnet', (self.agents() / f'{n}.md').read_text())
        self.assertFalse(list(self.agents().glob('worker-*.md')))

    def test_update_renames_unedited_and_archives_edited_workers(self):
        rec_path = self.root / '.axonloop/installed.json'; rec = json.loads(rec_path.read_text())
        import hashlib
        sha = lambda p: hashlib.sha256(p.read_bytes()).hexdigest()
        clean, edited = self.agents() / 'worker-sonnet-medium.md', self.agents() / 'worker-opus-low.md'
        clean.write_text('---\nname: worker-sonnet-medium\nmodel: sonnet\n---\nold\n'); edited.write_text('---\nname: worker-opus-low\nmodel: opus\n---\nold\n')
        rec['files']['.claude/agents/worker-sonnet-medium.md'] = sha(clean); rec['files']['.claude/agents/worker-opus-low.md'] = sha(edited)
        rec_path.write_text(json.dumps(rec))
        edited.write_text(edited.read_text() + 'my own rule\n')
        (self.agents() / 'implementer.md').unlink()
        out = json.loads(support.fl(self.root, 'update', 'apply').stdout)
        self.assertFalse(clean.exists()); self.assertFalse(edited.exists())
        self.assertTrue((self.agents() / 'implementer.md').is_file())
        r = out['renamed_agents']
        self.assertEqual([x['old'] for x in r['removed']], ['.claude/agents/worker-sonnet-medium.md'])
        self.assertEqual([x['new'] for x in r['archived']], ['.claude/agents/implementer-deep.md'])
        kept = list((self.root / '.axonloop').glob('archive/renamed-agents-*/worker-opus-low.md'))
        self.assertTrue(kept and 'my own rule' in kept[0].read_text())
        self.assertNotIn('.claude/agents/worker-sonnet-medium.md', json.loads(rec_path.read_text())['files'])

    def test_label_falls_back_to_task_title(self):
        t = {'SNX-BE-022': 'Add invoice export to the billing module now'}
        self.assertEqual(agent_manager.display_label('Work AxonLoop task SNX-BE-022', t, 'implementer'), 'SNX-BE-022 Add invoice export to the')
        self.assertEqual(agent_manager.display_label('Work AxonLoop task', t, 'implementer'), 'implementer')
        self.assertEqual(agent_manager.display_label('SNX-BE-022 Add export', t, 'implementer'), 'SNX-BE-022 Add export')
        self.assertEqual(agent_manager.display_label('Fix login bug', t), 'Fix login bug')


if __name__ == '__main__':
    unittest.main()
