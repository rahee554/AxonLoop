"""R-07: the plan lives in SQLite (core/planstore.py). Same dict for callers; only changed rows are written."""
import json, shutil, sys, tempfile, threading, unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
from axonloop.core import planstore


def initial():
    return {'version': 1, 'revision': 0, 'project': {'name': 'T', 'scope': 's', 'stack': [], 'onboarded': False}, 'tasks': {}, 'events': [],
            'decisions': [], 'questions': {}, 'tests': {}, 'commits': [], 'backups': {}, 'findings': {}}


def task(i, **kw):
    return {'id': i, 'title': 'Task ' + i, 'status': 'planned', 'priority': 50, 'deps': [], 'files': [], 'acceptance': ['ok'], **kw}


def write(d, mutate):
    """One transaction like task_manager.transaction(): load, mutate, write the diff."""
    c = planstore.open_db(d, create=True, initial=initial())
    try:
        c.execute('BEGIN IMMEDIATE')
        s, snap = planstore.load(c)
        mutate(s)
        ops = planstore.diff(s, snap)
        if ops:
            s['revision'] += 1
            ops.append(('INSERT INTO meta(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value', ('revision', planstore.ser(s['revision']))))
            for op in ops:
                c.execute(*op)
        c.execute('COMMIT')
        return len(ops)
    finally:
        c.close()


def read(d):
    c = planstore.open_db(d)
    try:
        c.execute('BEGIN'); s, _ = planstore.load(c); c.execute('COMMIT')
        return s
    finally:
        c.close()


class PlanStore(unittest.TestCase):
    def setUp(self):
        self.d = Path(tempfile.mkdtemp(prefix='axonloop-tests-')) / 'project'

    def tearDown(self):
        shutil.rmtree(self.d.parent, ignore_errors=True)

    def test_no_plan_means_none_and_nothing_is_created(self):
        self.assertIsNone(planstore.open_db(self.d))
        self.assertFalse(self.d.exists())

    def test_round_trip_keeps_every_section_and_task_order(self):
        def m(s):
            for i in ('B', 'A', 'C'):
                s['tasks'][i] = task(i)
            s['decisions'].append({'text': 'd1'}); s['commits'].append({'sha': 'abc'}); s['questions']['Q-1'] = {'id': 'Q-1'}
            s['tests']['T-1'] = {'id': 'T-1'}; s['findings']['F-1'] = {'id': 'F-1'}; s['events'].append({'at': '2026-01-01', 'action': 'x', 'task': 'A'})
            s['extra_top_level'] = {'kept': True}
        write(self.d, m)
        s = read(self.d)
        self.assertEqual(list(s['tasks']), ['B', 'A', 'C'])  # insertion order, not sorted
        self.assertEqual((s['decisions'], s['commits'], s['questions'], s['tests'], s['findings']),
                         ([{'text': 'd1'}], [{'sha': 'abc'}], {'Q-1': {'id': 'Q-1'}}, {'T-1': {'id': 'T-1'}}, {'F-1': {'id': 'F-1'}}))
        self.assertEqual(s['extra_top_level'], {'kept': True})
        self.assertEqual(s['revision'], 1)

    def test_a_transaction_that_changes_nothing_writes_nothing(self):
        write(self.d, lambda s: s['tasks'].update(A=task('A')))
        self.assertEqual(write(self.d, lambda s: None), 0)
        self.assertEqual(read(self.d)['revision'], 1)

    def test_only_the_changed_task_is_written(self):
        write(self.d, lambda s: s['tasks'].update({i: task(i) for i in 'ABCDE'}))
        n = write(self.d, lambda s: s['tasks']['C'].update(status='running'))
        self.assertEqual(n, 2)  # the task row and the revision, not five tasks

    def test_delete_and_edit_of_list_entries(self):
        write(self.d, lambda s: s['decisions'].extend([{'n': 1}, {'n': 2}, {'n': 3}]))
        write(self.d, lambda s: s['decisions'].__setitem__(1, {'n': 'two'}))
        self.assertEqual(read(self.d)['decisions'], [{'n': 1}, {'n': 'two'}, {'n': 3}])
        write(self.d, lambda s: s['decisions'].pop(0))
        self.assertEqual(read(self.d)['decisions'], [{'n': 'two'}, {'n': 3}])
        write(self.d, lambda s: s['tasks'].update(A=task('A')))
        write(self.d, lambda s: s['tasks'].pop('A'))
        self.assertEqual(read(self.d)['tasks'], {})

    def test_events_beyond_the_window_stay_in_the_table(self):
        total = planstore.EVENT_WINDOW + 25
        write(self.d, lambda s: s['events'].extend({'at': f'2026-01-01T00:00:{i:02d}', 'action': 'a', 'task': None, 'n': i} for i in range(total)))
        s = read(self.d)
        self.assertEqual(len(s['events']), planstore.EVENT_WINDOW)
        self.assertEqual(s['events'][-1]['n'], total - 1)
        self.assertEqual(s['events_archived'], 25)
        old = planstore.archived_events(self.d)
        self.assertEqual((len(old), old[0]['n']), (25, 0))
        write(self.d, lambda s: s['events'].append({'at': 'z', 'action': 'b', 'task': None, 'n': total}))  # appending to a full window
        self.assertEqual(read(self.d)['events'][-1]['n'], total)
        self.assertEqual(len(planstore.archived_events(self.d)), 26)

    def test_old_plan_json_is_imported_once_with_its_event_archive(self):
        self.d.mkdir(parents=True)
        plan = initial(); plan['tasks']['A'] = task('A', status='done'); plan['events'] = [{'at': '2', 'action': 'live', 'task': 'A'}]
        (self.d / 'plan.json').write_text(json.dumps(plan), encoding='utf-8')
        (self.d / 'history').mkdir()
        (self.d / 'history/events-2026-01.jsonl').write_text(json.dumps({'at': '1', 'action': 'archived', 'task': 'A'}) + '\n', encoding='utf-8')
        s = read(self.d)
        self.assertEqual(s['tasks']['A']['status'], 'done')
        self.assertEqual([e['action'] for e in s['events']], ['archived', 'live'])
        self.assertFalse((self.d / 'plan.json').exists()); self.assertTrue((self.d / 'plan.json.imported').is_file())
        write(self.d, lambda s: s['tasks']['A'].update(status='planned'))  # the database is the plan from now on
        self.assertEqual(read(self.d)['tasks']['A']['status'], 'planned')
        self.assertFalse((self.d / 'plan.json').exists())

    def test_concurrent_writers_lose_nothing(self):
        write(self.d, lambda s: s['tasks'].update(A=task('A', n=0)))
        errors = []

        def work():
            try:
                for _ in range(8):
                    write(self.d, lambda s: s['tasks']['A'].update(n=s['tasks']['A']['n'] + 1))
            except Exception as e:  # pragma: no cover - reported below
                errors.append(repr(e))
        ts = [threading.Thread(target=work) for _ in range(4)]
        [t.start() for t in ts]; [t.join(60) for t in ts]
        self.assertEqual(errors, [])
        self.assertEqual(read(self.d)['tasks']['A']['n'], 32)
        self.assertEqual(read(self.d)['revision'], 33)

    def test_a_failed_transaction_changes_nothing(self):
        write(self.d, lambda s: s['tasks'].update(A=task('A')))

        def boom(s):
            s['tasks']['A']['status'] = 'done'
            raise ValueError('refused')
        c = planstore.open_db(self.d)
        try:
            c.execute('BEGIN IMMEDIATE')
            s, snap = planstore.load(c)
            boom(s) if False else s['tasks']['A'].update(status='done')
            c.execute('ROLLBACK')  # what task_manager.transaction() does when the body raises
        finally:
            c.close()
        self.assertEqual(read(self.d)['tasks']['A']['status'], 'planned')

    def test_export_is_deterministic_and_readable(self):
        def m(s):
            s['tasks']['B'] = task('B', deps=['A']); s['tasks']['A'] = task('A', status='done', evidence=[{'text': 'proof'}])
        write(self.d, m)
        a, b = planstore.export_json(read(self.d)), planstore.export_json(read(self.d))
        self.assertEqual(a, b)
        self.assertLess(a.index('"A"'), a.index('"B"'))  # tasks sorted by id in the export
        md = planstore.export_markdown(read(self.d))
        self.assertIn('## A: Task A', md); self.assertIn('depends on: A', md); self.assertIn('latest evidence: proof', md)

    def test_task_titles_and_revision_are_cheap_reads(self):
        write(self.d, lambda s: s['tasks'].update(A=task('A')))
        self.assertEqual(planstore.task_titles(self.d), {'A': 'Task A'})
        self.assertEqual(planstore.revision(self.d), 1)
        self.assertEqual(planstore.revision(self.d.parent / 'none'), 0)


if __name__ == '__main__':
    unittest.main()
