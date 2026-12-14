"""The /hub/new workspace: static files, token checks, and the read-only AxonLoop/git allowlists.

Temp folders only (AXONLOOP_HOME); no project is run, no session is written, no process is started.
"""
import json
import os
import shutil
import sys
import tempfile
import unittest
import unittest.mock
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
from axonloop.dashboard import newui  # noqa: E402
from axonloop.dashboard import workspace  # noqa: E402
from axonloop.dashboard import workspace_ops  # noqa: E402
sys.path.insert(0, str(ROOT / 'tests'))
from test_workspace import FakeHandler  # noqa: E402


class NewUiTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix='axonloop-tests-newui-'))
        self.old_home = os.environ.get('AXONLOOP_HOME')
        os.environ['AXONLOOP_HOME'] = str(self.tmp / 'home')

    def tearDown(self):
        if self.old_home is None:
            os.environ.pop('AXONLOOP_HOME', None)
        else:
            os.environ['AXONLOOP_HOME'] = self.old_home
        shutil.rmtree(self.tmp, ignore_errors=True)

    def call(self, path, method='GET', token=True):
        h = FakeHandler(path, method, token=workspace.TOKEN if token else None)
        newui.route(h, path.split('?')[0])
        return h

    def test_index_is_served_with_the_hub_csp(self):
        h = self.call('/hub/new/')
        self.assertEqual(h.status, 200)
        self.assertIn("script-src 'self'", h.sent.get('Content-Security-Policy', ''))
        self.assertIn(b'<div id="root">', h.wfile.getvalue())

    def test_unknown_static_file_is_not_served(self):
        h = self.call('/hub/new/../workspace.py')
        self.assertEqual(h.status, 404)

    def test_api_refuses_missing_token(self):
        h = self.call('/hub/new/api/runtime', token=False)
        self.assertEqual(h.status, 403)

    def test_plan_rejects_unknown_views_and_bad_task_ids(self):
        # Validation runs before any project lookup, so no project needs to exist.
        with self.assertRaises(workspace_ops.Refused) as bad_kind:
            newui._plan({'kind': ['run-anything'], 'projectId': ['x']})
        self.assertEqual(bad_kind.exception.code, 400)
        root = self.tmp / 'proj'
        root.mkdir()
        (root / '.axonloop').mkdir()
        (root / '.axonloop' / 'axonloop.py').write_text('print("[]")', encoding='utf8')
        with unittest.mock.patch.object(workspace_ops, '_project', return_value={'path': str(root)}):
            with self.assertRaises(workspace_ops.Refused) as bad_id:
                newui._plan({'kind': ['task'], 'id': ['../plan'], 'projectId': ['x']})
        self.assertEqual(bad_id.exception.code, 400)

    def test_git_diff_refuses_paths_outside_the_project(self):
        root = self.tmp / 'proj'
        root.mkdir()
        with unittest.mock.patch.object(workspace_ops, '_project', return_value={'path': str(root)}), \
                unittest.mock.patch.object(newui, '_git', return_value=(0, 'true', '')):
            for bad in ['../secret.txt', '/etc/passwd', 'a/../../b']:
                with self.assertRaises(workspace_ops.Refused) as hit:
                    newui._git_view({'projectId': ['x'], 'op': ['diff'], 'path': [bad]})
                self.assertEqual(hit.exception.code, 400, bad)

    def test_trash_lists_names_only(self):
        trash = self.tmp / 'home' / 'workspace-trash' / '20261210T000000000000Z'
        trash.mkdir(parents=True)
        (trash / 'session.jsonl').write_text('{}', encoding='utf8')
        listing = newui._trash()
        self.assertEqual(listing['items'][0]['name'], '20261210T000000000000Z')
        self.assertEqual(listing['items'][0]['files'], ['session.jsonl'])
        self.assertNotIn('text', json.dumps(listing))


if __name__ == '__main__':
    unittest.main()
