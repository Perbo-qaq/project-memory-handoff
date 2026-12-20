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
        t=tempfile.TemporaryDirectory()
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
    def interrupt(self):
        self.save()
        self.old=self.b.read_bytes()
        self.d.write_bytes(b'updated')
        code = """
import runpy,sys,os
from pathlib import Path
v=runpy.run_path(sys.argv[1])
sys.argv=sys.argv[1:]
original=v['atomic']
def stop(path,*args):
    if path.name=='state.json' and (path.parent/'COMMIT_PENDING').exists():
        os._exit(71)
    original(path,*args)
v['main'].__globals__['atomic']=stop
v['main']()
"""
        result=subprocess.run([sys.executable,'-I','-B','-X','utf8','-c',code,scripts/'verify_state.py',
                               'save','--root',self.root,'--expect',self.call('token'),
                               '--put','LATEST='+str(self.d),'--put','RUNS.md='+str(self.d)])
        self.assertEqual(result.returncode,71)
        self.assertIn('rollback --root',self.call('check',code=4))
        self.assertEqual(self.l.read_bytes(),b'updated')
    def test_recovery(self):
        self.interrupt()
        self.call('rollback')
        self.assertEqual(self.b.read_bytes(),self.old)
        self.assertFalse((self.m/'RUNS.md').exists())
        self.call('check')
        self.call('rollback',code=2)
    def test_external_change_blocks_recovery(self):
        self.interrupt()
        self.l.write_bytes(b'external')
        self.call('rollback',code=3)
        self.assertEqual(self.l.read_bytes(),b'external')
        self.assertTrue((self.m/'COMMIT_PENDING').exists())
    def test_corrupt_backup(self):
        self.interrupt()
        next((self.m/'backups').glob('*/handoffs/LATEST.md')).write_bytes(b'corrupt')
        self.call('rollback',code=3)
        self.assertEqual(self.l.read_bytes(),b'updated')
    def test_globs(self):
        names=['a.yaml','cases/config.json','cases/b/c/config.json','other/config.json']
        for n in names:
            p=self.root/n
            p.parent.mkdir(parents=True,exist_ok=True)
            with p.open('wb') as fp: fp.truncate(8388609)
        self.save('--critical','*.yaml','--critical-glob','cases/**/config.json')
        state=json.loads(self.b.read_bytes())
        for n in names[:3]: self.assertTrue(state['files'][n].startswith('sha256:'))
        self.assertTrue(state['files'][names[-1]].startswith('meta:'))
        self.call('check')
        p=self.root/names[2]
        t=p.stat()
        with p.open('r+b') as f:f.write(b'1')
        os.utime(p,ns=(t.st_atime_ns,t.st_mtime_ns))
        self.call('check',code=1)
    def test_sensitive(self):
        examples=['sk-'+'a'*32,'ghp_'+'a'*36,'AKIA'+'A'*16,'-----BEGIN RSA PRIVATE KEY-----',
                  r'C:\Users\example\foo','/home/example/private']
        self.d.write_text('\n'.join(examples),encoding='utf8')
        args=['save','--expect',self.call('token'),'--put','LATEST='+str(self.d)]
        self.assertIn('SENSITIVE_CONTENT',self.call(*args,'--strict',code=5))
        self.assertFalse(self.m.exists())
        output=self.call(*args)
        self.assertEqual(output.count('WARNING'),len(examples))
        for sample in examples:self.assertNotIn(sample,output)
        self.call('check')
    def test_installer(self):
        target=self.tmp/'custom'/'skills'
        def install(*args,code=0):
            r=subprocess.run([sys.executable,'-I','-B','-X','utf8',here.parent/'install.py',
                              '--target',target,*args],capture_output=True)
            self.assertEqual(r.returncode,code,r.stderr)
        install('--dry-run')
        self.assertFalse(target.exists())
        install()
        f=target/'project-memory-handoff'/'SKILL.md'
        f.write_bytes(b'old')
        install(code=2)
        install('--upgrade')
        self.assertEqual(f.read_bytes(),(skill/'SKILL.md').read_bytes())
        self.assertEqual(next((target.parent/'.skill-backups').glob('*/SKILL.md')).read_bytes(),b'old')
if __name__=='__main__':unittest.main(verbosity=2)

