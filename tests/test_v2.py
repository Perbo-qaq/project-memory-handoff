import unittest, tempfile, os, sys, subprocess, json, importlib.util
from pathlib import Path
here=Path(__file__).resolve().parent
skill=Path(os.environ.get('SKILL_PATH',here.parent/'skills/project-memory-handoff')).resolve()
scripts=skill/'scripts'
spec=importlib.util.spec_from_file_location("runtime",scripts/'runtime.py')
runtime=importlib.util.module_from_spec(spec)
spec.loader.exec_module(runtime)
class Test(unittest.TestCase):
    def setUp(self):
        t=tempfile.TemporaryDirectory(dir=here)
        self.addCleanup(t.cleanup)
        self.tmp=Path(t.name)
        self.root=self.tmp/'模拟 Project'
        self.root.mkdir()
        self.d=self.tmp/'草稿.md'
        self.d.write_bytes("测试\n".encode())
        self.m=self.root/'.project-memory'
        self.l=self.m/'handoffs/LATEST.md'
        self.b=self.m/'state.json'
        self.f=self.root/'boundary.jou'
        self.f.write_bytes(b'v1')
    def call(self,*args,code=0):
        p=subprocess.run([sys.executable,'-I','-B','-X','utf8',scripts/'verify_state.py',*args,'--root',self.root],capture_output=True,encoding='utf8',env={**os.environ,'GIT_CEILING_DIRECTORIES':str(self.tmp)},timeout=20)
        self.assertEqual(p.returncode,code,(args,p.stdout,p.stderr))
        return (p.stdout+p.stderr).strip()
    def save(self,*args):
        self.call('save','--expect',self.call('token'),'--put','LATEST='+str(self.d),*args)
    def git(self,*args):
        subprocess.run(['git','-C',self.root,*args],check=True,capture_output=True)
    def test_missing_and_legacy(self):
        self.assertIn("NO_BASELINE",self.call('check',code=2))
        self.assertFalse(self.m.exists())
        self.l.parent.mkdir(parents=True)
        self.l.write_bytes(b'STATE_SNAPSHOT:\n  branch: N/A')
        self.call('check',code=2)
        self.call('save','--expect',self.call('token'))
        self.assertIn('CLEAN',self.call('check'))
    def test_non_git_equal_size_mtime(self):
        self.save()
        s=self.f.stat()
        self.f.write_bytes(b'v2')
        os.utime(self.f,ns=(s.st_atime_ns,s.st_mtime_ns))
        self.assertIn("boundary.jou",self.call("check",code=1))
    def test_git_dirty_twice(self):
        self.git('init','-q','-b','main')
        self.git('add','boundary.jou')
        self.git('-c','user.name=test','-c','user.email=test@example.invalid','-c','commit.gpgsign=false','commit','-qm','init')
        self.save()
        self.f.write_bytes(b'v2')
        self.call('check',code=1)
        self.save()
        self.call('check')
        self.f.write_bytes(b'v3')
        self.assertIn("boundary.jou",self.call('check',code=1))
        self.git('add','boundary.jou')
        self.assertIn("staged_sha256",self.call('check',code=1))
    def test_critical(self):
        a=self.root/'model.h5'
        a.write_bytes(b'0'*(8388608+1))
        self.assertTrue(json.loads(self.call("snapshot"))["files"]["model.h5"].startswith('meta:'))
        self.save('--critical',a.name)
        self.assertIn('sha256=2',self.call('check'))
        s=a.stat()
        with a.open('r+b') as f:f.write(b'1')
        os.utime(a,ns=(s.st_atime_ns,s.st_mtime_ns))
        self.call('check',code=1)
        a.unlink()
        self.call('check',code=3)
    def test_watch_change(self):
        a=self.root/'out'
        a.mkdir()
        self.save('--watch','out')
        (a/'log').write_bytes(b'new')
        self.assertIn("out/log",self.call('check',code=1))
        self.save()
        (a/'log').unlink()
        self.assertIn('removed',self.call('check',code=1))
    def test_external_edit(self):
        self.save()
        tok=self.call('token')
        self.l.write_bytes(b'other')
        self.assertIn('LATEST.md',self.call('check',code=1))
        self.call('save','--expect',tok,'--put','LATEST='+str(self.d),code=4)
        self.assertEqual(self.l.read_bytes(),b'other')
    def test_race(self):
        self.save()
        tok=self.call('token')
        commands=[]
        for i in range(2):
            d=self.tmp/f'{i}.md'
            d.write_bytes(str(i).encode())
            commands.append(subprocess.Popen([sys.executable,'-I','-B',scripts/'verify_state.py','save','--root',self.root,'--expect',tok,'--put','LATEST='+str(d)],stdout=subprocess.PIPE,stderr=subprocess.PIPE,env={**os.environ,'GIT_CEILING_DIRECTORIES':str(self.tmp)}))
        output=[p.communicate(timeout=20) for p in commands]
        self.assertEqual(sorted([p.returncode for p in commands]),[0,4],output)
        self.call('check')
        self.assertEqual(next((self.m/'backups').glob('*/handoffs/LATEST.md')).read_bytes(),self.d.read_bytes())
    def test_archive_and_audit(self):
        args=[]
        for key in ['MEMORY.md','PITFALLS.md','handoffs/INDEX.md','RUNS.md','EVIDENCE.md']:
            args+=['--put',key+'='+str(self.d)]
        item='handoffs/20261220_0930_topic.md='+str(self.d)
        self.save(*args,'--put',item)
        self.call('check')
        self.assertIn('active=1',self.call('audit'))
        self.call('save','--expect',self.call('token'),'--put',item,code=3)
        self.d.write_bytes(b'new')
        self.call('save','--expect',self.call('token'),'--put','handoffs/INDEX.md='+str(self.d),code=3)
        self.l.write_bytes(b'line\n'*101)
        self.assertIn('OVER_BUDGET',self.call('audit',code=1))
    def test_lane(self):
        self.save()
        self.d.write_bytes(b'lane')
        self.call('save','--lane','dev','--expect',self.call('token','--lane','dev'),'--put','LATEST='+str(self.d))
        self.call('check')
        self.call('check','--lane','dev')
        self.assertNotEqual(self.l.read_bytes(),self.d.read_bytes())
    def test_bad_paths(self):
        self.call('snapshot','--critical','../草稿.md',code=3)
        self.call('save','--expect',self.call('token'),'--put','../escape.md='+str(self.d),code=3)
        self.assertFalse((self.root/'escape.md').exists())
    def test_corrupt(self):
        self.save()
        self.b.write_bytes(b'{')
        self.call('check',code=3)
    def test_local_process(self):
        data=json.loads(subprocess.check_output([sys.executable,'-I',scripts/'runtime.py','--pid',str(os.getpid())],encoding='utf8'))
        self.assertEqual(data['observation'],'OBSERVED')
    def test_slurm(self):
        calls=[]
        def mock(cmd):
            calls.append(cmd)
            return '12_1,RUNNING,00:20,1'
        self.assertEqual(runtime.slurm("12_1","cluster",mock)['state'],'RUNNING')
        self.assertIn('StrictHostKeyChecking=yes',calls[0])
        self.assertIn('BatchMode=yes',calls[0])
        for state in ('COMPLETED','FAILED','CANCELLED'):
            self.assertEqual(runtime.slurm('13',None,lambda cmd: '' if cmd[0]=='squeue' else f'13|{state}|0:0|now')['state'],state)
        with self.assertRaises(ValueError):runtime.slurm('13',None,lambda cmd:'')
        with self.assertRaises(ValueError):runtime.slurm('13','-abc',mock)
        with self.assertRaises(ValueError):runtime.slurm('12;echo','abc',mock)
        self.assertEqual(len(calls),1)
if __name__=='__main__':unittest.main(verbosity=2)

