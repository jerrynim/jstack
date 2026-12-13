"""두 달 회고용. 기본 출력은 횟수와 세션 수뿐이다. 원문은 --out을 따로 줬을 때만 쓴다."""
import argparse
import collections
import datetime as dt
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3
import tempfile

NOISE = ('This session is being continued', '[Request interrupted', 'Caveat:', '/compact')
SECRET = re.compile(r'eyJ[\w-]{10,}\.[\w-]{10,}\.[\w-]+|\b(?:sk|pk|ghp|gho|xox[bp])[-_][\w-]{16,}'
                    r'|\b[a-f0-9]{32,}\b|(?i:bearer\s+)[\w.-]{16,}|[\w.+-]+@[\w.-]+\.[a-zA-Z]{2,}')
SIGNALS = {
    '한글로': '한글로',
    '계속해': '계속해',
    '다음': '다음',
    'PR 올려/올려줘': 'pr올려(줘)?',
    '머지했어로 시작': '머지했어.*',
    '배포 순서 정리해줘': '배포순서정리해줘',
    '리뷰 확인하고 반영해줘': '리뷰확인하고반영해줘',
    '추천대로 등 짧은 답': r'(?:전부|모두|다|나머지|전체|그냥)?추천(?:안)?(?:대로|으로|해준대로)(?:해|해줘|진행|진행해|진행해줘|가자)?',
    '번호와 추천대로를 함께 씀': r'(?=.*(?:q\d+|\d+번))(?=.*추천대로).*',
}


def body(content):
    if isinstance(content, str):
        return content.strip()
    parts = [b for b in content or [] if isinstance(b, dict)]
    if any(b.get('type') == 'tool_result' for b in parts):
        return ''
    return ' '.join(b.get('text', '') for b in parts if b.get('type') == 'text').strip()


def local(value):
    return dt.datetime.fromisoformat(value.replace('Z', '+00:00')).astimezone()


def claude(root, skipped):
    """복사본은 promptId로 묶는다. 이벤트 ID가 없을 때만 세션·시각·전체 본문을 쓴다."""
    for file in sorted(root.glob('*/*.jsonl')):
        if file.name.startswith('agent-') or file.is_symlink() or file.parent.is_symlink():
            continue
        with file.open('rb') as stream:
            for raw in stream:
                if b'"user"' not in raw:
                    continue
                try:
                    obj = json.loads(raw)
                    if obj.get('type') != 'user' or obj.get('isSidechain') or obj.get('isMeta'):
                        continue
                    if obj.get('turnOrigin') != 'human' and (obj.get('origin') or {}).get('kind') != 'human':
                        skipped['unknown_or_automated'] += 1
                        continue
                    text = body(obj['message']['content'])
                    sid = obj.get('sessionId') or file.stem
                    timestamp = local(obj['timestamp'])
                    ident = obj.get('promptId') or obj.get('uuid') or (sid, timestamp, text)
                    yield 'Claude', ident, timestamp, sid, file.parent.name, text
                except (KeyError, TypeError, ValueError, AttributeError):
                    skipped['invalid'] += 1


def codex(root):
    """선택 사항. 사용자 시작 대화만 읽는다. DB 구조가 달라졌을 때 임의의 대체 자료를 섞지 않는다."""
    history = (root / 'thread_history_1.sqlite').resolve().as_uri() + '?mode=ro'
    state = (root / 'state_5.sqlite').resolve().as_uri() + '?mode=ro'
    db = sqlite3.connect(history, uri=True)
    try:
        db.execute('PRAGMA query_only=ON')
        db.execute('ATTACH DATABASE ? AS meta', (state,))
        sql = """SELECT i.thread_id, i.item_id, i.created_at_ms, i.item_json, t.cwd
                 FROM thread_items AS i JOIN meta.threads AS t ON i.thread_id=t.id
                 WHERE i.item_type='userMessage' AND t.source='vscode' AND t.thread_source='user'"""
        for sid, key, ms, raw, cwd in db.execute(sql):
            text = body(json.loads(raw)['content'])
            if text.startswith(('# Files mentioned', '<in-app-browser-context')) and '# My request:' in text:
                text = text.partition('# My request:')[2].strip()
            yield 'Codex', (sid, key), dt.datetime.fromtimestamp(ms / 1000).astimezone(), sid, Path(cwd or '').name, text
    finally:
        db.close()


def select(events, start, end):
    seen, rows = set(), []
    for source, key, ts, sid, project, text in events:
        if not start <= ts < end or not text or (source, key) in seen:
            continue
        seen.add((source, key))
        if text.startswith(('<', *NOISE)):
            continue
        rows.append(dict(source=source, ts=ts.isoformat(), project=project, session=sid, text=text))
    return sorted(rows, key=lambda row: row['ts'])


def summary(rows):
    counts = {}
    sources = sorted({r['source'] for r in rows})
    for name in sources + ['전체']:
        subset = [r for r in rows if r['source'] == name or name == '전체']
        def measure(group):
            return dict(messages=len(group), sessions=len({(r['source'], r['session']) for r in group}))
        compact = [re.sub(r'[\s.?!~。]+', '', r['text'].lower()) for r in subset]
        hits = {label: measure([r for r, s in zip(subset, compact) if re.fullmatch(regex, s)])
                for label, regex in SIGNALS.items()}
        counts[name] = dict(**measure(subset), short=sum(len(s) <= 10 for s in compact), signals=hits)
    return counts


def export(rows, out, slices):
    """개인 작업용 출력. 기존 파일을 덮어쓰지 않는다. 정규식만으로 완전한 익명화는 불가능하다."""
    out.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    def open_new(path):
        return os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), 'w', encoding='utf-8')
    with open_new(out) as fh:
        for r in rows:
            clean = dict(r, project=Path(r['project']).name.replace(str(Path.home()).replace('/', '-') + '-', ''),
                         session=hashlib.sha256(r['session'].encode()).hexdigest()[:12],
                         text=SECRET.sub('[REDACTED]', r['text'])[:4000])
            fh.write(json.dumps(clean, ensure_ascii=False) + '\n')
    if slices > 0 and rows:
        size = -(-len(rows) // slices)
        with out.open(encoding='utf-8') as source:
            for start in range(0, len(rows), size):
                with open_new(out.parent / f'slice{start // size + 1}.tsv') as fh:
                    for _ in range(min(size, len(rows) - start)):
                        r = json.loads(next(source))
                        line = [r['ts'], r['project'], r['session'], r['text']]
                        fh.write('\t'.join(re.sub(r'[\t\r\n]', ' ', v) for v in line) + '\n')


def self_test():
    with tempfile.TemporaryDirectory() as tmp:
        d = Path(tmp) / 'proj'
        d.mkdir()
        item = dict(type='user', turnOrigin='human', sessionId='s', timestamp='2026-11-01T00:00+09:00',
                    message={'content': '계속해'}, promptId='one')
        rows = [item, dict(item, promptId='two'), dict(item, promptId='three', sessionId='other'),
                dict(item, promptId='p4', isSidechain=True), dict(item, promptId='p5', turnOrigin='sdk'),
                dict(item, promptId='p6', message={'content': [{'type': 'tool_result'}]}),
                dict(item, promptId='p7', message={'content': '<system-reminder>system'}),
                dict(item, promptId='p8', timestamp='2026-11-01T15:00:00Z'),
                dict(item, promptId='p9', message={'content': 'a' * 301 + '두 번째'}),
                dict(item, promptId='p10', message={'content': 'a' * 301 + '첫 번째'})]
        for copy in ('a', 'b'):
            (d / f'{copy}.jsonl').write_text('\n'.join(json.dumps(x) for x in rows), encoding='utf-8')
        result = select(claude(Path(tmp), collections.Counter()), local('2026-11-01T00:00+09:00'),
                        local('2026-11-02T00:00+09:00'))
        assert len(result) == 5
        assert summary(result)['전체']['signals']['계속해'] == dict(messages=3, sessions=2)
        assert '두 번째' not in json.dumps(summary(result), ensure_ascii=False)
        export(result, d / 'out', 2)
        assert (d / 'slice2.tsv').exists() and (d / 'out').stat().st_mode & 0o077 == 0
        assert SECRET.sub('[REDACTED]', 'token eyJhbGciOiJIUzI1.eyJzdWIiOiIxMjM0.abc') == 'token [REDACTED]'
    print('self-test ok')


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--since', default=str(dt.date.today() - dt.timedelta(days=60)))
    ap.add_argument('--until', help='종료 시각 미포함. 기본값은 현재 시각')
    ap.add_argument('--root', type=Path, default=Path.home() / '.claude/projects')
    ap.add_argument('--codex-dir', type=Path, help='직접 지정했을 때만 Codex 로컬 DB를 읽는다')
    ap.add_argument('--out', type=Path, help='가린 원문을 쓸 새 비공개 파일. 생략하면 숫자만 출력')
    ap.add_argument('--slices', type=int, default=0)
    ap.add_argument('--self-test', action='store_true')
    args = ap.parse_args()
    if args.self_test:
        return self_test()
    start = local(args.since)
    end = local(args.until) if args.until else dt.datetime.now().astimezone()
    if start >= end or args.slices < 0 or (args.slices and not args.out):
        ap.error('기간·출력 옵션을 확인하세요. --slices는 --out이 필요합니다.')
    if not args.root.is_dir():
        ap.error('Claude 기록 폴더를 찾을 수 없습니다. --root를 지정하세요.')
    skipped = collections.Counter()
    rows = []
    if args.codex_dir:
        try:
            rows.extend(select(codex(args.codex_dir), start, end))
        except (sqlite3.Error, ValueError, KeyError, TypeError) as ex:
            ap.error(f'Codex DB를 읽지 못했습니다. {type(ex).__name__}. Claude만 보려면 --codex-dir을 빼세요.')
    rows.extend(select(claude(args.root, skipped), start, end))
    if args.out:
        export(sorted(rows, key=lambda row: row['ts']), args.out, args.slices)
    print(json.dumps(dict(since=start.isoformat(), until=end.isoformat(), counts=summary(rows),
                          skipped_source_rows=skipped), ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
