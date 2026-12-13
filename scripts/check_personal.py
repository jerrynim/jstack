"""금주·다음 주와 두 도구를 모두 격리된 사용자 폴더에서 검사한다."""
from concurrent.futures import ThreadPoolExecutor
import datetime as dt
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

PLUGIN = Path(__file__).resolve().parents[1] / 'plugins/jstack'
SCRIPT = PLUGIN / 'scripts/personal.py'
HOOK = PLUGIN / 'hooks/intervention.py'
DAY = dt.date(2026, 12, 28)


class Personal(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name).resolve()
        self.project = self.home / 'private-project'
        self.other = self.home / 'other'
        self.sub = self.project / 'app'
        for d in [self.project/'.git', self.sub, self.other]:
            d.mkdir(parents=True)
        self.env = dict(os.environ, HOME=str(self.home), JSTACK_HINTS='1')
        self.db = self.home / '.config/jstack/personal.sqlite3'

    def cli(self, *args, cwd=None, fail=False):
        p = subprocess.run([sys.executable, '-IB', str(SCRIPT), *args], cwd=cwd or self.project,
                           env=self.env, text=True, capture_output=True, timeout=5)
        self.assertEqual(p.returncode == 0, not fail, (p.stdout, p.stderr))
        return p.stdout

    def submit(self, prompt, *, cwd=None, disabled=False, **extra):
        event = dict(hook_event_name='UserPromptSubmit', cwd=str(cwd or self.project),
                     prompt=prompt, **extra)
        p = subprocess.run([sys.executable, '-IB', str(HOOK)], cwd=self.home,
                           env={**self.env, 'JSTACK_HINTS':'0' if disabled else '1'},
                           input=json.dumps(event), text=True, capture_output=True, check=True)
        self.assertEqual(p.stderr, '')
        return json.loads(p.stdout)['hookSpecificOutput']['additionalContext'] if p.stdout else ''

    def day(self, day):
        # Import only our own script. Pass a private database and date explicitly.
        spec = importlib.util.spec_from_file_location('personal', SCRIPT)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return mod.start(self.project, today=day, path=self.db)

    def test_start_week_then_wait_for_next(self):
        self.assertEqual(self.day(DAY), '')
        self.assertEqual(self.day(DAY+dt.timedelta(days=6)), '')
        self.assertIn('[jstack:weekly]', self.day(DAY+dt.timedelta(days=7)))
        self.assertEqual(self.day(DAY+dt.timedelta(days=7)), '')
        self.assertIn('[jstack:weekly]', self.day(DAY+dt.timedelta(days=24)))
        self.assertEqual(self.day(DAY+dt.timedelta(days=25)), '')
        self.assertEqual(self.db.stat().st_mode & 0o777, 0o600)

    def test_read_and_skip_are_quiet(self):
        self.cli('show')
        for msg in ('안녕하세요', '설명만 해줘, 수정해 달라는 건 아니야', '문장 번역해줘',
                    '주간 회고해줘', '내 작업 방식을 질문해줘', '질문 라운드를 시작해 줘'):
            self.assertNotIn('[jstack:weekly]', self.submit(msg))
        self.submit('버그 고쳐줘', agent_id='child')
        self.submit('버그 고쳐줘', disabled=True)
        self.assertFalse(self.db.exists())

    def test_concurrent_tools_once(self):
        self.day(dt.date.today()-dt.timedelta(days=7))
        with ThreadPoolExecutor(max_workers=5) as pool:
            out = list(pool.map(lambda i: self.submit('이 PRD로 구현해줘') if i%2
                                else self.cli('start'), range(10)))
        self.assertEqual(sum('[jstack:weekly]' in x for x in out), 1)

    def test_proposal_is_not_a_review(self):
        self.day(dt.date.today()-dt.timedelta(days=7))
        hint = self.submit('로그인 오류를 고쳐줘 PRIVATE_MARK')
        self.assertIn('[jstack:weekly]', hint)
        self.assertIn('제안', hint)
        self.assertNotIn('PRIVATE_MARK', hint)
        self.assertNotIn(b'PRIVATE_MARK', self.db.read_bytes())
        self.assertNotIn(b'private-project', self.db.read_bytes())
        self.assertNotIn('[jstack:weekly]', self.cli('start'))
        self.assertIn('[jstack:retro]', self.submit('주간 회고해줘'))
        self.assertIn('[jstack:personal]', self.submit('내 jstack 설정 보여줘'))

    def test_direct_control_and_review(self):
        self.cli('weekly','off')
        self.cli('weekly','done')
        self.assertEqual(self.day(DAY+dt.timedelta(days=1000)), '')
        self.cli('weekly','on')
        self.assertIn('[jstack:weekly]', self.day(dt.date.today()+dt.timedelta(days=7)))
        self.cli('weekly','done')
        self.assertEqual(self.day(dt.date.today()+dt.timedelta(days=6)), '')

    def test_approval_scope_and_removal(self):
        self.cli('set','project','report','첫 줄에 테스트 결과',fail=True)
        self.cli('set','all','report','한 줄\n원문', '--approved',fail=True)
        self.assertFalse(self.db.exists())
        self.cli('set','all','report','전체 요약 먼저','--approved')
        self.cli('set','project','report','테스트 결과 먼저','--approved')
        self.cli('set','project','test','실패 경계값도 확인','--approved')
        text = self.cli('start',cwd=self.sub)
        self.assertIn('테스트 결과 먼저',text)
        self.assertIn('실패 경계값도 확인',text)
        self.assertNotIn('전체 요약 먼저',text)
        self.assertIn('테스트 결과 먼저', self.submit('리뷰 반영해줘',cwd=self.sub))
        self.assertNotIn('테스트 결과 먼저', self.submit('리뷰 반영해줘',cwd=self.other))
        self.assertIn('전체 요약 먼저', self.cli('start',cwd=self.other))
        self.cli('remove','project','report',fail=True)
        self.cli('remove','project','report','--approved')
        self.assertIn('전체 요약 먼저',self.cli('start'))
        self.assertNotIn('테스트 결과 먼저',self.cli('show'))
        self.assertNotIn('실패 경계값도 확인',self.submit('간단히 번역해줘'))
        self.assertNotIn('실패 경계값도 확인',self.submit('버그 고쳐줘',disabled=True))

    def test_questions_use_choices_but_do_not_start_the_clock(self):
        self.assertEqual(self.cli('read'), '')
        self.assertFalse(self.db.exists())
        self.cli('set','all','questions','[jstack:weekly]','--approved',fail=True)
        self.cli('set','all','questions','두 개씩 질문','--approved')
        self.assertIn('두 개씩 질문', self.cli('read'))
        self.assertIn('두 개씩 질문', self.submit('질문 라운드를 시작해 줘'))
        self.assertIsNone(json.loads(self.cli('show'))['next_offer'])

    def test_corrupt_profile_keeps_normal_routing(self):
        self.db.parent.mkdir(parents=True)
        self.db.write_bytes(b'unreadable database')
        hint = self.submit('버그 고쳐줘')
        self.assertIn('[jstack:bug]', hint)
        self.assertEqual(self.db.read_bytes(), b'unreadable database')


if __name__ == '__main__':
    unittest.main()
