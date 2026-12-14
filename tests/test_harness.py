import json, os, shutil, socket, subprocess, sys, tempfile, time, unittest, urllib.request, urllib.error
import support  # temp AXONLOOP_HOME with the engine installed
support.require_full()  # slow end-to-end: set AXONLOOP_FULL_TESTS=1 to run
from pathlib import Path
class Harness(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.root=Path(self.tmp.name)/'repo';self.root.mkdir();support.install(self.root)
        self.cli('git','init','-q');self.cli('git','config','user.email','test@example.invalid');self.cli('git','config','user.name','Harness tests');self.write('baseline.txt','old\n');self.write('tracked-empty','');self.cli('git','add','.');self.cli('git','commit','-qm','Initial fixture')
    def tearDown(self):self.tmp.cleanup()
    def cli(self,*argv,ok=True):
        r=subprocess.run(argv,cwd=self.root,capture_output=True,text=True,timeout=20)
        if ok:self.assertEqual(r.returncode,0,r.stdout+r.stderr)
        else:self.assertNotEqual(r.returncode,0,r.stdout+r.stderr)
        return r
    def write(self,name,data):
        p=self.root/name;p.parent.mkdir(parents=True,exist_ok=True);p.write_text(data,encoding='utf-8');return p
    def script(self,n,*args,ok=True):return self.cli(sys.executable,'.axonloop/axonloop.py',n,*args,ok=ok)
    def task(self,*args,ok=True):return self.script('project',*args,ok=ok)
    def q(self,*args,ok=True):return self.script('quality',*args,ok=ok)
    def imports(self,items,ok=True):self.write('.axonloop/input.json',json.dumps(items));return self.task('import','.axonloop/input.json',ok=ok)
    def spec(self,id,files=None,deps=None,model='sonnet'):
        return {'id':id,'title':id,'files':files or ['baseline.txt'],'deps':deps or [],'acceptance':['valid fixture'],'model':model}
    def lease(self,id,agent='worker'):return json.loads(self.task('claim',id,agent).stdout)['lease']
    def test_graph_claim_priority_blocker_and_cycle(self):
        self.imports([self.spec('A'),self.spec('B',['other.txt'],['A']),self.spec('C'),self.spec('D',['fresh.txt'])]);self.task('priority','D','99');self.assertEqual(json.loads(self.task('ready').stdout)[0]['id'],'D');lease=self.lease('A');self.task('claim','C','other',ok=False);self.task('claim','B','other',ok=False);self.task('block','A',lease,'missing contract',ok=False);self.imports([self.spec('FIX',['contract.txt'])]);self.task('block','A',lease,'missing contract','--fix','FIX');self.task('attach-dep','A','FIX');self.task('unblock','A','not yet',ok=False);self.imports([self.spec('E',['e'],['F']),self.spec('F',['f'],['E'])],ok=False);self.task('validate');self.assertNotIn('E',[x['id'] for x in json.loads(self.task('list').stdout)])
    def test_quota(self):
        p=self.root/'.axonloop/config/environment.json';e=json.loads(p.read_text());e['limits'].update(total=1,models={'haiku':0,'sonnet':1,'opus':0});p.write_text(json.dumps(e));self.imports([self.spec('A'),self.spec('B',['b']),self.spec('C',['c'],model='haiku')]);self.task('claim','C','worker',ok=False);self.lease('A');self.task('claim','B','other',ok=False)
    def test_real_test_review_commit_and_backup(self):
        self.imports([self.spec('A')]);lease=self.lease('A');bid=json.loads(self.q('snapshot','A','baseline.txt').stdout)['backup'];self.write('baseline.txt','new\n');self.write('.axonloop/test-input.json',json.dumps({'id':'T','tasks':['A'],'argv':[sys.executable,'-c','from pathlib import Path; assert Path("baseline.txt").read_text()=="new\\n"'],'paths':['baseline.txt'],'required':True}));self.q('register','.axonloop/test-input.json');self.task('submit','A',lease,'test evidence pending');self.task('review','A','worker','pass','not independent',ok=False);self.task('review','A','reviewer','pass','inspected diff baseline.txt:1');self.task('complete','A',ok=False);self.q('run','T');self.write('baseline.txt','bad\n');self.task('complete','A',ok=False);self.q('run','T',ok=False);self.assertTrue((self.root/'.axonloop/backups'/bid).exists());self.write('baseline.txt','new\n');self.q('run','T');fid=next(iter(json.loads(self.script('findings','list').stdout)));self.task('complete','A',ok=False);self.script('findings','triage',fid,'reviewer','confirm','reproduced failure');self.script('findings','verify',fid,'reviewer','passing rerun');self.task('complete','A');self.write('unrelated.txt','preserve\n');self.write('stray','');sha=json.loads(self.q('commit','A','fix: fixture change').stdout)['sha'];self.assertEqual(len(sha),40);self.assertFalse((self.root/'.axonloop/backups'/bid).exists());self.assertEqual((self.root/'unrelated.txt').read_text(),'preserve\n');self.assertTrue((self.root/'stray').exists());self.assertIn('baseline.txt',self.cli('git','show','--format=','--name-only','HEAD').stdout);self.assertNotIn('unrelated',self.cli('git','show','--format=','--name-only','HEAD').stdout)
    def test_stray_cleaner(self):
        for n in ('String','(false','__init__.py','.gitkeep','.hidden','target/ignored','meaningful','active.txt'):
            self.write(n,'text' if n=='meaningful' else '')
        self.write('.gitignore','target/\n');self.imports([self.spec('A',['active.txt'])]);self.lease('A');self.script('clean-stray');self.assertTrue((self.root/'String').exists());self.script('clean-stray','--delete');self.assertFalse((self.root/'String').exists());self.assertFalse((self.root/'(false').exists());
        for n in ('tracked-empty','__init__.py','.gitkeep','.hidden','target/ignored','meaningful','active.txt'):self.assertTrue((self.root/n).exists(),n)
    def test_maintenance_and_log_retention(self):
        epath=self.root/'.axonloop/config/environment.json';e=json.loads(epath.read_text());e['maintenance']['stray_mode']='delete';epath.write_text(json.dumps(e));self.write('stray','');log=self.write('.axonloop/logs/activity-old.json','{}');os.utime(log,(time.time()-30*86400,)*2);self.write('.axonloop/logs/user-notes.txt','keep');self.script('maintenance');self.assertFalse((self.root/'stray').exists());self.assertFalse(log.exists());self.assertTrue((self.root/'.axonloop/logs/user-notes.txt').exists());self.assertTrue((self.root/'.axonloop/runtime/maintenance.json').exists())
    def test_dashboard_api_and_fallback(self):
        self.imports([self.spec('A')]);occupied=socket.socket();occupied.bind(('127.0.0.1',0));occupied.listen();port=occupied.getsockname()[1];p=subprocess.Popen([sys.executable,'.axonloop/axonloop.py','dashboard','--port',str(port),'--no-browser'],cwd=self.root,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True)
        try:
            line=p.stdout.readline().strip();url=line.split()[-1];self.assertTrue(url.startswith('http://127.0.0.1:'));self.assertNotEqual(url,f'http://127.0.0.1:{port}');state=json.load(urllib.request.urlopen(url+'/api/state',timeout=5));self.assertIn('tasks',state);self.assertNotIn('lease',state['tasks'][0]);self.assertIn('AxonLoop',urllib.request.urlopen(url+'/',timeout=5).read().decode());
            body=json.dumps({'id':'A','priority':99}).encode();r=urllib.request.Request(url+'/api/priority',data=body,headers={'Content-Type':'application/json','Origin':url,'X-Project-Token':state['token']});self.assertEqual(urllib.request.urlopen(r,timeout=5).status,200);self.assertEqual(json.loads(self.task('show','A').stdout)['priority'],99)
            with self.assertRaises(urllib.error.HTTPError) as e:urllib.request.urlopen(urllib.request.Request(url+'/api/priority',data=body,headers={'Content-Type':'application/json','Origin':'https://example.com','X-Project-Token':state['token']}),timeout=5)
            self.assertEqual(e.exception.code,403)
        finally:
            p.terminate();p.communicate(timeout=5);occupied.close()
    def test_migration_audit_archive_restore(self):
        import hashlib
        self.write('docs/old.md','obsolete'); self.write('docs/duplicate.md','obsolete')
        audit=json.loads(self.script('migrate','audit').stdout); self.assertIn(['docs/duplicate.md','docs/old.md'],audit['exact_duplicate_groups'])
        self.write('.axonloop/archive/approved.json',json.dumps([{'path':'docs/old.md','sha256':hashlib.sha256(b'obsolete').hexdigest(),'reason':'Replaced by verified current docs'}]))
        m='.axonloop/archive/approved.json';self.script('migrate','archive',m,ok=False)
        aid=json.loads(self.script('migrate','archive',m,'--approved').stdout)['archive'];self.assertFalse((self.root/'docs/old.md').exists());self.assertTrue((self.root/'docs/duplicate.md').exists())
        self.script('migrate','restore',aid,'--approved');self.assertEqual((self.root/'docs/old.md').read_text(),'obsolete')
    def test_config_dev_requires_confirmation(self):
        self.script('configure','--mode','dev','--apply',ok=False);self.script('configure','--mode','dev','--isolated','--apply');self.assertEqual(json.loads((self.root/'.axonloop/config/environment.json').read_text())['mode'],'dev');self.script('configure','--mode','standard','--apply');self.assertEqual(json.loads((self.root/'.axonloop/config/environment.json').read_text())['mode'],'standard')
if __name__=='__main__':unittest.main()
