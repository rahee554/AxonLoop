import json, os, shutil, subprocess, sys, tempfile, unittest, urllib.request
import support
support.require_full()  # slow end-to-end: set AXONLOOP_FULL_TESTS=1 to run
from pathlib import Path
class V02(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.root=Path(self.tmp.name)/'project';self.root.mkdir()
        support.install(self.root)
    def tearDown(self):self.tmp.cleanup()
    def run_at(self,root,script,*args,data=None,ok=True):
        r=subprocess.run([sys.executable,str(root/'.axonloop/fl.py'),*support.translate(script),*args],cwd=root,input=json.dumps(data) if data else None,capture_output=True,text=True,timeout=20)
        self.assertEqual(r.returncode==0,ok,r.stdout+r.stderr);return r.stdout
    def hook(self,kind,session='s1',agent=None,typ='rust-engineer',**extra):
        d={'hook_event_name':kind,'session_id':session,'cwd':str(self.root),**extra}
        if agent:d.update(agent_id=agent,agent_type=typ)
        return self.run_at(self.root,'.axonloop/integrations/claude/hooks/lifecycle.py',data=d)
    def agents(self):return json.loads(self.run_at(self.root,'.axonloop/scripts/main.py','answer','agents'))
    def test_native_payload_lifecycle(self):
        self.hook('SessionStart');self.hook('SubagentStart',agent='a1');self.hook('SubagentStart',session='s2',agent='a1');self.hook('PreToolUse',agent='a1',tool_name='Bash',tool_input={'secret':'DO_NOT_STORE'});
        a=self.agents();self.assertEqual(len(a),2);self.assertEqual({x['status'] for x in a},{'running'});self.assertEqual(next(x for x in a if x['session_id']=='s1')['tool'],'Bash');self.hook('SubagentStop',agent='a1');self.hook('SessionEnd',session='s2');a=self.agents();self.assertEqual({x['status'] for x in a},{'stopped','interrupted'});self.assertNotIn(b'DO_NOT_STORE',(self.root/'.axonloop/runtime/state.db').read_bytes())
    def test_install_three_entries_and_conflicts(self):
        self.assertEqual({x.name for x in self.root.iterdir()},{'.axonloop','.claude','axonloop.cmd','AGENTS.md','.mcp.json','CLAUDE.md'});(self.root/'.claude/CLAUDE.md').write_text('custom');self.assertEqual(support.install(self.root,check=False).returncode,0);self.assertEqual((self.root/'.claude/CLAUDE.md').read_text(),'custom');self.assertTrue((self.root/'.axonloop/merge/.claude/CLAUDE.md').is_file())  # 0.7.20: the project's own file is kept, ours is staged for merging
    def test_dashboard_sse_and_live_state(self):
        self.hook('SubagentStart',agent='a1');p=subprocess.Popen([sys.executable,str(self.root/'.axonloop/fl.py'),'dashboard','--port','0','--no-browser'],cwd=self.root,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True)
        try:
            url=p.stdout.readline().strip().split()[-1];self.assertTrue(url.startswith('http://127.0.0.1:'));state=json.load(urllib.request.urlopen(url+'/api/state',timeout=5));self.assertEqual(state['live']['agents'][0]['id'],'a1')
            with urllib.request.urlopen(url+'/api/events',timeout=5) as r:self.assertEqual(r.readline().strip(),b'data: changed')
            self.hook('SubagentStop',agent='a1');state=json.load(urllib.request.urlopen(url+'/api/state',timeout=5));self.assertEqual(state['live']['agents'][0]['status'],'stopped')
        finally:
            # Dispatcher starts child server: terminate server PID from runtime metadata first.
            meta=self.root/'.axonloop/runtime/dashboard.json'
            if meta.exists():
                try:os.kill(json.loads(meta.read_text())['pid'],15)
                except OSError:pass
            p.terminate();p.communicate(timeout=10)
    def test_legacy_upgrade_keeps_state(self):
        dest=Path(self.tmp.name)/'legacy';dest.mkdir();old=dest/'.claude/.project/state';old.mkdir(parents=True)
        plan=json.loads((self.root/'.axonloop/project/plan.json').read_text());plan['project']['name']='Legacy project';(old/'plan.json').write_text(json.dumps(plan));shutil.copy2(support.ENGINE/'templates/environment.json',dest/'.claude/environment.json');(dest/'user.txt').write_text('keep')
        support.install(dest,'--upgrade-v01');self.assertEqual(json.loads((dest/'.axonloop/project/plan.json').read_text())['project']['name'],'Legacy project');self.assertFalse((dest/'.claude/.project').exists());self.assertEqual((dest/'user.txt').read_text(),'keep');self.assertTrue(list((dest/'.axonloop/archive').glob('upgrade-*')))
if __name__=='__main__':unittest.main()
