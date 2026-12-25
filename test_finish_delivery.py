"""Run exclusively against a disposable copy of the 5P station."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
import zipfile

ROOT = Path(__file__).resolve().parent


class Completion(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        cls.base = Path(cls.temp.name).resolve()
        cls.station = cls.base/'station'
        cls.station.mkdir()
        for name in ('WORKFLOW_LOCK', 'workflow.txt', '项目模板.json', '命名规范.md',
                     'check_video_names.py', 'SKILL.md', 'caption_style.py', 'finish_delivery.py',
                     'verify_release_gates.py', '交付收尾.md'):
            shutil.copy2(ROOT/name, cls.station)
        cls.clip = cls.base/'dummy.mp4'
        subprocess.run(['ffmpeg','-loglevel','error','-f','lavfi','-i','color=c=blue:s=160x90:r=10',
                        '-f','lavfi','-i','anullsrc','-t','0.5','-c:v','mpeg4','-c:a','aac',str(cls.clip)],check=True)

    @classmethod
    def tearDownClass(cls):
        cls.temp.cleanup()

    def command(self, step, *files, ok=True):
        result = subprocess.run([sys.executable,'-B',str(self.station/'finish_delivery.py'),
                                 str(self.man),step,*files], capture_output=True,text=True)
        self.assertEqual(result.returncode == 0,ok,result.stdout+result.stderr)
        return result.stdout+result.stderr

    def save(self):
        self.man.write_text(json.dumps(self.project,ensure_ascii=False))

    def setUp(self):
        ident = self._testMethodName
        self.job = self.station/'jobs'/ident
        self.job.mkdir(parents=True)
        self.man = self.job/'项目清单.json'
        self.project=json.loads((self.station/'项目模板.json').read_text())
        self.archive=self.base/ident
        self.src=self.job/'source.mp4'
        shutil.copyfile(self.clip,self.src)
        self.project.update(state='EXECUTING',project_id=ident,source=str(self.src),archive_path=str(self.archive))
        self.cfg=self.project['cleanup']
        self.cfg['planned_videos']=['Demo_01.mp4','Demo_WeChat.mp4']
        self.save()
        self.command('source')
        self.tmp=self.job/'temporary/r01'
        self.journal=self.job/'cleanup/r01/清理记录.jsonl'
        self.draft=self.tmp/'trial_a.mp4'
        if ident=='test_unsafe_paths':
            for name in ['../../source.mp4','trial_../source.mp4','trial_a.srt','source.mp4']:
                self.assertIn('超出临时视频范围',self.command('retire',name,ok=False))
        self.copy=self.tmp/'duplicate_b.mp4'
        self.held=self.tmp/'render_needed.mp4'
        self.loose=self.tmp/'trial_unregistered.mp4'
        for f in (self.draft,self.copy,self.held,self.loose):
            shutil.copyfile(self.clip,f)
        self.draft.write_bytes(b'obsolete')
        if ident=='test_bad_duplicate':
            self.copy.write_bytes(b'other render')
        self.command('retire',self.draft.name,self.copy.name,self.held.name)
        self.cfg['keep']=['temporary/r01/'+self.held.name]
        self.delivery=self.job/'delivery'
        self.delivery.mkdir()
        table='中文标题\t英文标题\t视频文件名\t原文件名\n'
        for name in self.cfg['planned_videos']:
            shutil.copyfile(self.clip,self.delivery/name)
            table+=f'示例\t{Path(name).stem}\t{name}\tsource.mp4\n'
        (self.delivery/'中英文标题对照.txt').write_text(table)
        with zipfile.ZipFile(self.delivery/'发布资料.docx','w') as z:
            z.writestr('word/document.xml','<document/>')
        (self.job/'QA.txt').write_text('synthetic test only')
        self.command('seal')
        shutil.copytree(self.delivery,self.archive)
        self.project['state']='DELIVERED'
        self.cfg['jobs_finished']=True
        for g in self.project['gates'].values():g.update(passed=True,evidence=['QA.txt'])
        self.project['gates']['G8']['evidence'].append('cleanup/r01/交付指纹.json')
        self.save()

    def blocked(self):
        self.assertIn('CLEANUP_STOPPED',self.command('finish',ok=False))
        self.assertTrue(all(p.exists() for p in (self.draft,self.copy,self.held,self.loose)))

    def test_ok(self):
        self.command('plan')
        self.assertTrue(self.draft.exists())
        self.assertIn('"removed": 2', self.command('finish'))
        self.assertFalse(self.draft.exists() or self.copy.exists())
        self.assertTrue(all(p.is_file()for p in (self.held,self.loose,self.src,self.delivery/'Demo_01.mp4',self.archive/'Demo_01.mp4')))
        self.assertIn('"removed": 0',self.command('finish'))
        self.assertEqual(self.journal.read_text().count('REMOVED'),2)

    def test_source_change(self):
        with self.src.open('ab')as f:f.write(b'changed')
        self.blocked()

    def test_missing_archive(self):
        (self.archive/'Demo_WeChat.mp4').unlink()
        self.blocked()

    def test_changed_delivery(self):
        for folder in [self.delivery,self.archive]:
            with (folder/'Demo_01.mp4').open('ab')as f:f.write(b'changed')
        self.blocked()

    def test_mismatch(self):
        with (self.archive/'Demo_01.mp4').open('ab')as f:f.write(b'changed')
        self.blocked()

    def test_missing_planned(self):
        self.cfg['planned_videos'].append('Missing.mp4')
        self.save()
        self.blocked()

    def test_missing_word(self):
        (self.archive/'发布资料.docx').unlink()
        self.blocked()

    def test_replaced_temp(self):
        self.copy.write_bytes(b'changed')
        self.blocked()

    def test_unsafe_paths(self):
        self.draft.unlink()
        self.draft.symlink_to(self.src)
        self.blocked()

    def test_gate(self):
        self.project['gates']['G9']['passed']=False
        self.save()
        self.blocked()

    def test_review(self):
        self.project['state']='REVIEW_PENDING'
        self.save()
        self.blocked()

    def test_jobs(self):
        self.cfg['jobs_finished']=False
        self.save()
        self.blocked()

    def test_pending(self):
        self.cfg['pending']=['recut']
        self.save()
        self.blocked()

    def test_resume(self):
        self.copy.unlink()
        self.assertIn('"removed": 1',self.command('finish'))
        self.assertTrue(self.loose.exists() and self.held.exists())

    def test_bad_duplicate(self):
        self.blocked()

    def test_hard_link(self):
        os.link(self.draft, self.job/'another.mp4')
        self.blocked()

    def test_disabled(self):
        self.cfg['enabled']=False
        self.save()
        self.blocked()

    def test_wrong_project(self):
        self.project['project_id']='something_else'
        self.save()
        self.blocked()

    def test_no_receipt_in_g8(self):
        self.project['gates']['G8']['evidence']=['QA.txt']
        self.save()
        self.blocked()

    def test_readonly_gate(self):
        subprocess.run([sys.executable,'-B',str(self.station/'verify_release_gates.py'),
                        str(self.man)],check=True)
        self.assertTrue(self.draft.exists() and self.copy.exists())
        self.assertFalse(self.journal.exists())

    def test_evidence(self):
        self.project['gates']['G7']['evidence'].append('temporary/r01/trial_a.mp4')
        self.save()
        self.assertIn('"removed": 1',self.command('finish'))
        self.assertTrue(self.draft.exists())

if __name__=='__main__':
    unittest.main(verbosity=2)
