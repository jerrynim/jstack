"""끝낸 답변 뒤 일반 입력과 질문 창 제출을 나눠 센다. 원문과 ID는 출력하지 않는다."""
import argparse
import collections
import datetime as dt
import json
from pathlib import Path
import re
import sqlite3
import sys

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / 'hooks'))
from mine_transcripts import NOISE, body, local
from intervention import topics, english_report, korean_request


def filled(value):
    return isinstance(value, str) and bool(value.strip())


def codex_reply_size(text):
    # 사용자 메시지 전체가 질문 창 응답인 경우에만 개수를 얻는다.
    start, end = '<send_user_message_question_reply>', '</send_user_message_question_reply>'
    if not text.startswith(start) or not text.endswith(end):
        return 0
    try:
        items = json.loads(text[len(start):-len(end)])
        if not isinstance(items, list):
            return 0
        ids = set()
        for item in items:
            if not isinstance(item, dict) or not filled(item.get('answer')) or not filled(item.get('question')):
                return 0
            ref = json.loads(item.get('questionItemId'))
            if (not isinstance(ref, list) or len(ref) != 3 or ref[0] != 'request_user_input_async'
                    or not filled(ref[1]) or type(ref[2]) is not int or ref[2] < 0):
                return 0
            ids.add((ref[1], ref[2]))
        return len(items) if len(ids) == len(items) else 0
    except (ValueError, TypeError, RecursionError):
        return 0


def questions_in(payload):
    entries = payload.get('questions') if isinstance(payload, dict) else None
    if isinstance(entries, list) and all(isinstance(q, dict) and filled(q.get('question')) for q in entries):
        return tuple(q['question'] for q in entries)
    return ()


def claude_reply(obj, calls):
    # 결과 입력 자체는 일반 사용자 발언이 아니다. 같은 파일과 대화의 실제 질문을 대조한다.
    sid = obj.get('sessionId')
    parts = (obj.get('message') or {}).get('content')
    if not sid or obj.get('isMeta') or not isinstance(parts, list):
        return
    if obj['type'] == 'assistant':
        for part in parts:
            if (isinstance(part, dict) and part.get('type') == 'tool_use'
                    and part.get('name') == 'AskUserQuestion' and filled(part.get('id'))):
                calls[sid, part['id']] = questions_in(part.get('input'))
        return
    result = obj.get('toolUseResult')
    if not isinstance(result, dict) or 'answers' not in result:
        return
    blocks = [v for v in parts if isinstance(v, dict) and v.get('type') == 'tool_result']
    if len(blocks) != 1 or blocks[0].get('is_error'):
        return
    key = blocks[0].get('tool_use_id')
    questions = questions_in(result)
    answers = result['answers']
    if (not filled(key) or not questions or calls.get((sid, key)) != questions
            or not isinstance(answers, dict) or len(questions) != len(answers) or set(questions) != answers.keys()):
        return
    for value in answers.values():
        if not filled(value) and not (isinstance(value, list) and value and all(map(filled, value))):
            return
    return 'form', sid, key, local(obj['timestamp']), len(questions)


def claude_events(root):
    receipts = set()
    for file in sorted(root.glob('*/*.jsonl')):
        if file.name.startswith('agent-') or file.is_symlink() or file.parent.is_symlink():
            continue
        yield None  # 이전 파일에서 나온 답과 섞지 않는다.
        calls = {}
        with file.open('rb') as stream:
            for raw in stream:
                if b'"user"' not in raw and b'"assistant"' not in raw:
                    continue
                try:
                    obj = json.loads(raw)
                    if obj.get('isSidechain'):
                        continue
                    kind = obj.get('type')
                    if kind not in ('assistant', 'user'):
                        continue
                    if (kind == 'assistant' and b'AskUserQuestion' in raw) or kind == 'user':
                        reply = claude_reply(obj, calls)
                        if reply:
                            # 대화를 복사하면 세션이 달라도 결과 UUID·도구 요청·시각이 그대로다.
                            if filled(obj.get('uuid')):
                                receipt = (obj['uuid'], reply[2], reply[3])
                                if receipt in receipts:
                                    continue
                                receipts.add(receipt)
                            yield reply
                            continue
                    msg = obj.get('message') or {}
                    sid = obj.get('sessionId')
                    if kind == 'user':
                        if obj.get('isMeta') or (obj.get('turnOrigin') != 'human' and
                                                   (obj.get('origin') or {}).get('kind') != 'human'):
                            # 도구 결과와 자동 알림은 사용자 답으로 세지 않는다.
                            continue
                        key = obj.get('promptId') or obj.get('uuid')
                    else:
                        if msg.get('stop_reason') != 'end_turn':
                            yield ('partial', sid, None, None, '')
                            continue
                        key = obj.get('uuid')
                    yield (kind, sid, key, local(obj['timestamp']), body(msg.get('content')))
                except (KeyError, ValueError, TypeError, AttributeError):
                    yield None  # 끊긴 기록을 사이에 두고 연결하지 않는다.


def codex_events(root):
    uri = lambda name: (root / name).resolve().as_uri() + '?mode=ro'
    db = sqlite3.connect(uri('thread_history_1.sqlite'), uri=True)
    try:
        db.execute('PRAGMA query_only=ON')
        db.execute('ATTACH DATABASE ? AS meta', (uri('state_5.sqlite'),))
        sql = """SELECT i.thread_id, i.item_id, i.created_at_ms, i.item_json, i.item_type
                 FROM thread_items i JOIN meta.threads t ON t.id=i.thread_id
                 WHERE i.item_type IN ('userMessage','agentMessage') AND t.source='vscode'
                    AND t.thread_source='user' ORDER BY i.thread_id, i.rollout_ordinal"""
        for sid, key, ms, raw, kind in db.execute(sql):
            item = json.loads(raw)
            ts = dt.datetime.fromtimestamp(ms / 1000).astimezone()
            if kind == 'agentMessage':
                if item.get('phase') == 'final_answer':
                    yield ('assistant', sid, key, ts, item.get('text') or '')
                continue
            text = body(item['content'])
            size = codex_reply_size(text)
            if size:
                yield 'form', sid, key, ts, size
                continue
            if text.startswith(('# Files mentioned','<in-app-browser-context')) and '# My request:' in text:
                text = text.partition('# My request:')[2].strip()
            yield ('user', sid, key, ts, text)
    finally:
        db.close()


def compact(text):
    return re.sub(r'[\s.?!~。]+', '', text.lower())


def marks(prompt, followup):
    """입력 형태만 표시한다. 낭비 여부 또는 요청 범위는 추정하지 않는다."""
    s = compact(followup)
    clues = []
    if s in ('한글로', '한국어로'):
        clues.append('한국어 요청')
    if '추천대로' in s and '추천대로' in compact(prompt):
        clues.append('연속 추천대로')
    if re.fullmatch(r'배포순서(?:정리해줘|알려줘)?', s):
        clues.append('배포 순서 재요청 후보')
    if len(s) <= 80 and re.search('확인한거야|확인한거지|확인했어$|테스트해본거야|수정된거야|확인된거야', s):
        clues.append('확인 범위 질문 후보')
    if s in ('계속해', '이어서', '계속진행해줘', '진행해줘'):
        clues.append('계속 진행 신호')
    if re.fullmatch(r'pr올려(줘)?',s):
        clues.append('PR 요청')
    if s == '다음':
        clues.append('다음')
    if re.match(r'^(?:로그인|머지|배포|연결|인증)(?:했어|완료|함|됐어)', s):
        clues.append('사람 작업 완료 알림')
    return clues


def report(events, start, end, minutes, claude=False):
    seen, sessions = set(), set()
    signals, replay = collections.Counter(), collections.Counter()
    matched_sessions = collections.defaultdict(set)
    forms, form_sessions = set(), set()
    sizes = collections.Counter()
    prev = completed = None
    total = quick = 0
    for event in events:
        if event is None:
            prev = completed = None
            continue
        kind, sid, key, ts, value = event
        if kind == 'form':
            # Claude의 도구 결과는 대화 중간에 있다. Codex의 별도 답장은 앞뒤 일반 입력을 끊는다.
            if not claude:
                prev = completed = None
            if key and sid and (sid, key) not in forms and start <= ts < end:
                forms.add((sid, key))
                form_sessions.add(sid)
                sizes[value] += 1
            continue
        text = value
        if kind == 'partial':
            completed = None
            continue
        if kind == 'assistant':
            # 같은 응답이 여러 조각으로 기록된다. 본문 없는 조각이 직전 요청을 지우면 안 된다.
            completed = None
            if (prev and prev[0] == sid and prev[1] <= ts < end
                    and text and text.strip() != 'No response requested.'):
                completed = ts, text
            continue
        if not sid or not key or not start <= ts < end or not text or text.startswith(('<', *NOISE)):
            prev = completed = None
            continue
        if prev and prev[0] == sid and completed and key not in seen:
            gap = (ts - completed[0]).total_seconds()
            if 0 <= gap <= 60 * minutes:
                seen.add(key)
                total += 1
                quick += int(gap <= 300)
                sessions.add(sid)
                prompt, answer = prev[2], completed[1]
                labels = marks(prompt, text)
                for label in labels:
                    signals[label] += 1
                    matched_sessions[label].add(sid)
                if claude:
                    hints = topics(prompt)
                    replay['hint_matches'] += int(bool(hints))
                    retry = english_report(answer) and korean_request(prompt)
                    replay['language_candidates'] += int(retry)
                    replay['language_followup_matches'] += int(retry and '한국어 요청' in labels)
                    replay['decision_followup_matches'] += int('decision' in hints and '연속 추천대로' in labels)
        prev, completed = (sid, ts, text), None
    result = dict(pairs=total, sessions=len(sessions), within_five_minutes=quick,
                  signals={label: dict(inputs=n, sessions=len(matched_sessions[label]))
                           for label, n in sorted(signals.items())})
    result['question_replies'] = dict(submissions=len(forms), sessions=len(form_sessions),
                                      answered_items=sum(size * count for size, count in sizes.items()),
                                      items_per_submission={str(k): sizes[k] for k in sorted(sizes)})
    if claude:
        result['offline_candidate_rules'] = dict(replay)
    return result


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('--since', required=True)
    cli.add_argument('--until', required=True)
    cli.add_argument('--root', type=Path, help='Claude projects 폴더')
    cli.add_argument('--codex-dir', type=Path, help='Codex 로컬 DB 폴더')
    cli.add_argument('--minutes', type=int, default=30)
    a = cli.parse_args()
    start, end = local(a.since), local(a.until)
    if not (a.root or a.codex_dir) or not start < end or a.minutes <= 0:
        cli.error('읽을 폴더와 시작·종료 시각, 양수인 분 단위 범위를 지정하세요.')
    out = dict(since=start.isoformat(), until=end.isoformat(), minutes=a.minutes)
    if a.root:
        if not a.root.is_dir():
            cli.error('Claude 기록 폴더를 찾지 못했습니다.')
        out['Claude'] = report(claude_events(a.root), start, end, a.minutes, claude=True)
    if a.codex_dir:
        try:
            out['Codex'] = report(codex_events(a.codex_dir), start, end, a.minutes)
        except (sqlite3.Error, KeyError, TypeError, ValueError) as exc:
            cli.error(f'Codex 기록을 읽지 못했습니다. {type(exc).__name__}')
    print(json.dumps(out, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
