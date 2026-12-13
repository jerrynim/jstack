"""요청 전에 짧은 힌트를 고른다. 선택한 경우에만 종료 시 영어로 쓴 작업 보고를 점검한다."""
import json
import os
from pathlib import Path
import re
import sys

KOREAN = re.compile(r'[가-힣]')
OTHER_FORMAT = re.compile(
    r'영어|영문|번역|외국어|일본어|중국어|[가-힣]+어로|english|translate|translation|'
    r'원문\s*그대로|코드만|출력만|json|yaml|csv|xml|마크다운만|명령어만|그대로\s*출력',
    re.I,
)
# Static keys and paths only. Never interpolate a prompt, identifier or URL.
ROUTES = {
    "personal": "refresh-jstack/personal.md",
    "retro": "refresh-jstack/SKILL.md",
    "interview": "policy-qa/interview.md",
    "intent": "in-your-own-words/SKILL.md",
    "grill": "policy-qa/SKILL.md",
    "bug": "j-mode/playbooks/bug-fix.md",
    "server": "arena/SKILL.md",
    "decision": "policy-qa/SKILL.md",
    "plan": "policy-qa/SKILL.md",
    "build": "j-mode/playbooks/autonomous-run.md",
    "e2e": "evidence-report/SKILL.md",
    "pr": "j-mode/playbooks/opening-a-pr.md",
    "review": "j-mode/playbooks/review-response.md",
    "evidence": "evidence-report/SKILL.md",
    "resume": "j-mode/playbooks/session-pickup.md",
    "order": "deploy-order/SKILL.md",
    "analysis": "j-mode/playbooks/experiment-analysis.md",
    "delivery": "j-mode/playbooks/design-iteration.md"
}
HINTS = {key: f'[jstack:{key}] skills/{path}' for key, path in ROUTES.items()}
ASK_PLAN = r'질문(?:을|만)?(?:줘|해|정리|모아|한번에)|물어봐'
# 실험 상태를 읽는 요청만 잡는다. 설정 변경 요청이나 용어 설명은 별개다.
EXPERIMENT_STATUS = (
    r'(?:실험|growthbook|그로스북)(?:이|가|은|는)?(?:실제로|지금|잘)?'
    r'(?:(?:(?:켜|꺼)(?:졌|져있|진)|돌고있|시작(?:됐|되었))'
    r'(?:(?:는지|나|는가|는지도|나좀)(?:확인|봐|보여|점검)|(?:어|어요|나요|니|나|죠|지|는지)$)'
    r'|(?:시작여부|배정|상태)(?:를|을)?(?:확인|봐|점검)|점검)'
    r'|(?:^|실험|지표)가드레일(?:이|을|은)?(?:넘었|확인|점검|위반)'
)
RULES = [
    ('personal', r'^(?:내|나의|제)?(?:jstack|제이스택)(?:개인)?(?:설정|작업방식|코딩기준|선호|주간회고제안)(?:을|를)?(?:보여|꺼|켜|바꿔|저장|삭제|지워|등록|적용|확인|수정)|^(?:이번|지난)?주간회고제안(?:을)?(?:꺼|켜|그만)'),
    ('retro', r'^(?:주간|이번주|지난주|이번달|지난달|오늘|이번)?(?:정기|작업|개발|jstack)?회고(?:를)?(?:해줘|해주세요|하자|진행해줘|시작해줘|하고(?:다음주|이번주)목표(?:도|를)?제안해(?:줘|주세요))(?:[.,]|$)'),
    ('intent', r'^(?:in-your-own-words|네말로설명해봐)$|목표(?:를|는|설정을|설정)?(?:같이|함께)?(?:제안해|추천해|정하자|정해줘|잡아줘|잡을까)(?:줘|주세요)?(?:[.,]|$)|(?:네|너의)말로(?:다시)?(?:설명해|정리해|말해)|이해한(?:거|걸|내용)(?:을)?(?:말해|설명해|정리해)'),
    ('grill', r'^(?:grill-?me)(?:해|해줘|시작|시작해줘)?$|질문라운드(?:를)?(?:시작|해|진행|부터|줘|돌|열)|grill-?me(?:로|방식으로)(?:질문|시작|진행|파고)'),
    ('bug', r'(?:버그|오류|결함)(?:를좀|를|가|좀|을)?(?:고쳐|수정해|원인|찾아|조사해)|원인(?:만|부터)?(?:찾아|조사해|파악해)'),
    ('server', r'(?:서버|백엔드|^be)(?:에서|에|쪽)?(?:[가-힣0-9]{1,16}기능)?(?:구현|추가)(?:해|하자)'),
    ('decision', r'추천(?:안)?대로|^q\d+[.번:가-힣a-z0-9]|^\d+번(?:유지|동의|제외|보류)'),
    ('resume', r'^(?:진행(?:해|해줘)?|(?:계속|이어서|재개|다음)(?:해|해줘|진행|진행해줘)?|(?:로그인|인증|연결|머지|배포)(?:했어|됐어|완료)(?:,?(?:다음(?:pr로)?|이어서|진행해줘))?)$'),
    ('order', r'(?:배포|머지)순서'),
    ('review', r'리뷰(?:를|도)?(?:다시|전부)?(?:확인|반영|수정|봐|해)|(?:코멘트|지적|피드백)(?:을|도)?(?:반영|확인|수정)'),
    ('build', r'^(?:이걸로|(?:이|해당|완성된)?(?:prd|문서|기획서)(?:로|대로|기준으로))구현해(?:줘|주세요)?$'),
    ('e2e', r'e2e(?:를|가|는|결과를?)?(?:확인해|불안정|빠졌|실패|누락|검증해)'),
    ('pr', r'pr(?:도|을|까지)?(?:새로|다시)?(?:만들|생성|올려|열어|띄워|작성)'),
    ('delivery', r'전달용|다른세션에(?:넘|전달)|압축해|zip(?:으로|파일)'),
    ('analysis', EXPERIMENT_STATUS + r'|매출(?:하락|감소|상승|증가|변화)|이탈률|리텐션|실험결과|실제노출|전환율|지표.*(?:봐|비교|분석|확인)'),
    ('plan', ASK_PLAN + r'|정책질문|(?:기획서|prd|trd)(?:를|을)?(?:작성|만들|써|검토)'),
    ('evidence', r'(?:기능|테스트|코드|버튼|화면|컴포넌트|함수|서버)(?:을|를)?(?:추가해|만들어|작성해|개발해)|구현해|고쳐줘|수정해|리팩터링|리팩토링|검증해|확인한거|확인했어|실기기'),
]
PREFIX = '/jstack:j-mode'
LIMIT = 4096


# 한국어가 없는 응답은 전체가 번호·보기 쌍일 때만 허용한다.
PICK = r'q[0-9]+\s*[:.]?\s*[a-d]'
PICKS = re.compile(rf'{PICK}(?:(?:\s*[,，/;]\s*|\s+){PICK})*[.!]?', re.I)
HELD_ITEM = re.compile(r'q[0-9]+(?:번)?(?:은|는|만|을|를)?(?:보류|취소)(?:해줘|해)?')
RESTRICT = re.compile(r'지(?:는|도)?(?:마|말|않)|말고|보류|취소|중단|금지|면안[되돼]|필요(?:가)?없')
CLAUSES = re.compile(r'[.,，;!?\n]|(?<=말고)|(?<=하고)|(?<=줘)|(?<=지마)|(?<=대신)')


def distinct(keys, request):
    # 지표의 원인을 찾는 일만으로 결함 수정을 요청한 것으로 보지 않는다.
    if 'bug' in keys and not re.search(r'버그|오류|결함', request):
        keys.remove('bug')
    # 구체적인 안내가 있으면 같은 일을 가리키는 일반 안내를 덧붙이지 않는다.
    if any(key in keys for key in ('bug', 'server', 'build', 'e2e')):
        keys = [k for k in keys if k != 'evidence']
    if 'grill' in keys:
        keys = [k for k in keys if k != 'plan']
    return keys[:2]


def wants_interview(request, followup):
    # 이 사람의 선호를 묻는 대화만 해당한다. 일반 정책·제품 인터뷰와 구분한다.
    subject = re.search(
        r'(?:나|저)를(?:더)?(?:잘)?(?:파악|이해|알아)|'
        r'(?:내|제)(?:가일하는방식|작업방식|선호|취향|업무스타일)(?:을|를|에대해)'
        r'(?:더)?(?:잘)?(?:알아|이해|파악|계속물어|물어|질문|인터뷰)', request)
    ask = re.search(r'질문(?:해|을?이어|을?계속)|물어봐|인터뷰(?:를)?(?:해|하자|시작|이어)', request)
    return bool(subject and (ask or followup) and not re.search(r'정책만|정책질문', request))


def topics(prompt):
    """지시가 섞인 입력에서 허용된 안내만 고른다. 원문은 모델에 다시 넣지 않는다."""
    if not isinstance(prompt, str) or len(prompt) > LIMIT:
        return []
    t = prompt.strip()
    if t.startswith(PREFIX + ' '):
        t = t[len(PREFIX):].strip()
    if (not t or t.startswith(('/', '<', '>', '{', '[', '`', '"')) or '```' in t
            or '<pasted_content' in t):
        return []
    if PICKS.fullmatch(t):
        return ['decision']
    if re.fullmatch(r'grill[- ]?me|in-your-own-words', t, re.I):
        return ['intent' if t.lower().startswith('in-') else 'grill']
    if not KOREAN.search(t):
        return []
    s = re.sub(r'\s+|[?!~。]+|\.$', '', t.lower())
    if re.search(r'영문으로만|영어로만|한단어로|[0-9]+줄로만|의견만|코드만|명령어만|답만|수정없이|잠깐|그만|멈춰|예시로|따옴표', s):
        return []
    # Q2 보류는 해당 선택만 미룬다. 전체 중단이나 일괄 수락 거절은 다른 신호보다 먼저 본다.
    checked = HELD_ITEM.sub('', s)
    # A retraction takes precedence over action keywords. If unsure, leave routing to the model.
    if re.search(r'아니(?:야|에요|예요|라고|라고요|었어|었습니다|라니까)|아닙니다|아닌데|아니[,.]|(?:건|게|것은|요청은)아니|(?:설명|요약|번역|문구)만(?:해|부탁|필요|[,.]|$)', checked):
        return []
    if re.search(r'(?:전체|모두|전부|작업)(?:를|을|은|는)?(?:보류|취소|중단)|추천(?:안)?대로(?:는)?하지', checked):
        return []
    followup = re.search(r'더\s*질문(?:은)?\s*없어(?:요)?\s*[?？]', t)
    if re.search(r'(?:질문|인터뷰)(?:을|를|은|는)?(?:나중으로)?(?:여기까지|중단|보류|취소|끝내)', s):
        return []
    if RESTRICT.search(checked):
        # 부정한 절은 버린다. 범위가 제한된 복합 요청에 게시·구현·재개 안내를 보태지 않는다.
        chunks = CLAUSES.split(re.sub(r'[ \t]+', '', t.lower()))
        if any(re.fullmatch(r'(?:아니)?(?:취소|중단|보류)(?:해줘|해)?', c) for c in chunks):
            return []
        allowed = [c for c in chunks if c and not RESTRICT.search(HELD_ITEM.sub('', c))]
        if wants_interview(''.join(allowed), False):
            return ['interview']
        return distinct([key for key, pattern in RULES
                         if key in {'retro', 'decision', 'plan', 'review', 'analysis', 'order', 'grill', 'intent', 'bug'}
                         and any(re.search(pattern, c) for c in allowed)], ' '.join(allowed))
    if wants_interview(s, followup):
        return ['interview']
    return distinct([key for key, regex in RULES if re.search(regex, s)], s)


def hint(keys):
    if not keys:
        return None
    return ' · '.join(HINTS[key] for key in keys) + (
        ' — jstack 플러그인 안의 참고 경로. 현재 요청과 저장소 필수 절차 우선. 별도 실행 권한 없음.')


def english_report(text):
    """코드·인용·링크를 제외한 문장만 본다. 혼합 언어는 그대로 둔다."""
    if not isinstance(text, str) or not 60 <= len(text) <= 32000:
        return False
    if text.lstrip().startswith(('{','[{"','<','```','---\n')):
        return False
    body = re.sub(r'(?s)```.*?```|`[^`\n]*`|https?://\S+', ' ', text)
    body = re.sub(r'(?m)^\s*[>|].*$', '', body)
    if KOREAN.search(body) or len(re.findall(r'\b[a-zA-Z]{2,}\b', body)) < 18:
        return False
    return len(re.findall(r'(?i)\b(the|this|that|and|for|you|have|has|was|will|with|from|are|is|can|did|not)\b', body)) >= 3


def korean_request(prompt):
    if not isinstance(prompt, str) or not 1 <= len(prompt) <= LIMIT:
        return False
    s = prompt.strip()
    return (len(KOREAN.findall(s)) >= 2 and not OTHER_FORMAT.search(s)
            and not s.startswith(('/', '<', '>', '{', '[', '"', '`'))
            and not re.search(r'```|<pasted_content|그만|중단|멈춰|번역|한글로|한국어로|코드블록|예문|예시|카피|문구만|프롬프트|작성하지|대답하지',s))


def latest_request(event):
    """선택 기능. 현재 세션의 정해진 파일 끝에서 직접 입력한 마지막 요청만 확인한다."""
    sid = event.get('session_id')
    if not isinstance(sid, str) or not re.fullmatch(r'[0-9a-fA-F-]{32,40}', sid):
        return None
    root = (Path(os.environ.get('CLAUDE_CONFIG_DIR') or Path.home()/'.claude') / 'projects').resolve()
    path = Path(event.get('transcript_path') or '')
    if (path.name != sid + '.jsonl' or path.is_symlink() or
            path.parent.resolve().parent != root or not path.is_file()):
        return None
    with path.open('rb') as fh:
        size = fh.seek(0, os.SEEK_END)
        offset = max(0, size - 512 * 1024)
        fh.seek(offset)
        lines = fh.read(512 * 1024).splitlines()
    for line in reversed(lines[1:] if offset else lines):
        if not line.strip():
            continue
        obj = json.loads(line)
        if obj.get('type') != 'user':
            continue
        if obj.get('sessionId') != sid or obj.get('isSidechain'):
            return None
        content = (obj.get('message') or {}).get('content')
        if isinstance(content, list) and content and all(isinstance(x, dict) and x.get('type') == 'tool_result' for x in content):
            continue
        if obj.get('isMeta') or (obj.get('turnOrigin') != 'human' and (obj.get('origin') or {}).get('kind') != 'human'):
            return None
        if isinstance(content, list):
            if not all(isinstance(x, dict) and x.get('type') == 'text' for x in content):
                return None
            return ' '.join(x['text'] for x in content)
        return content
    return None


def coding_context(event, keys):
    # Scope comes from the host, never from pasted text or a repository setting.
    cwd = event.get('cwd')
    if not isinstance(cwd, str) or not Path(cwd).is_absolute():
        return ''
    coding = {'bug', 'server', 'build', 'e2e', 'pr', 'review', 'evidence'} & set(keys)
    if not coding and not {'grill','plan','decision','intent'} & set(keys):
        return ''
    if {'retro', 'personal', 'interview'} & set(keys):
        return ''
    import sqlite3
    try:
        sys.dont_write_bytecode = True
        sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
        from personal import read_preferences, start
        return start(cwd) if coding else read_preferences(cwd)
    except (OSError, ValueError, sqlite3.Error, ImportError):
        return ''  # A busy or broken personal store must not suppress normal routing.


def response(event):
    if not isinstance(event, dict) or event.get('agent_id') or os.getenv('JSTACK_HINTS') == '0':
        return None
    name = event.get('hook_event_name')
    if name == 'UserPromptSubmit':
        keys = topics(event.get('prompt'))
        text = '\n'.join(filter(None, (hint(keys), coding_context(event, keys))))
        if text:
            return {'hookSpecificOutput': {'hookEventName': name, 'additionalContext': text}}
    if (name == 'Stop' and os.getenv('JSTACK_KOREAN_RETRY') == '1'
            and event.get('stop_hook_active') is False
            and english_report(event.get('last_assistant_message'))
            and korean_request(latest_request(event))):
        return {'decision': 'block', 'reason': (
            '작업 보고가 영어입니다. 사용자에게 보여 줄 설명만 한국어로 짧게 다시 쓰고 종료하세요. '
            '별도 언어·산출물 형식 요청은 그대로 지키세요. 새 작업, 도구 실행, 재검사, 추가 질문은 하지 마세요.')}


if __name__ == '__main__':
    try:
        result = response(json.load(sys.stdin))
        if result:
            print(json.dumps(result, ensure_ascii=False))
    except (OSError, ValueError, KeyError, TypeError, AttributeError, RuntimeError, RecursionError):
        pass  # 읽을 수 없는 입력이나 기록 때문에 원래 요청을 막지 않는다.
