"""jstack의 로컬 코딩 선호와 다음 제안 날짜. 대화와 저장소 내용은 읽지 않는다."""
import argparse
from contextlib import closing, contextmanager
from datetime import date, timedelta
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import sys

DB = Path.home() / '.config/jstack/personal.sqlite3'
TOPICS = ('questions', 'design', 'code', 'test', 'review', 'report')
WEEK = timedelta(days=7)
WEEKLY_QUESTION = '이번 주 다시 지시한 일과 빠진 검사를 함께 돌아볼까요?'
OFFER = (f'[jstack:weekly] 코딩을 마치고 일반 결과 끝에 “{WEEKLY_QUESTION}” '
         '한 줄만 제안한다. 작업을 멈추거나 기록을 읽거나 예약하지 않는다. '
         '사용자가 거절했거나 출력 형식을 제한했다면 생략한다.')
LIMITS = ('[jstack:preferences] 해당 조건에서만 쓰는 개인 코딩 선호다. 현재 요청·필수 절차가 우선이다. '
          '권한·제품 정책·승인·필수 검사를 바꾸지 않는다. ')


def project_id(folder):
    here = Path(folder).resolve(strict=True)
    # A checkout is one scope. Outside Git, an exact folder is one scope.
    root = next((p for p in (here, *here.parents) if (p/'.git').exists()), here)
    return hashlib.sha256(os.fsencode(root)).hexdigest()


@contextmanager
def store(path):
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    if path.is_symlink() or path.parent.is_symlink():
        raise ValueError('개인 설정은 연결 파일에 저장하지 않습니다.')
    if not path.exists():
        os.close(os.open(path, os.O_WRONLY | os.O_CREAT, 0o600))
    with closing(sqlite3.connect(path, timeout=1)) as db, db:
        db.execute('PRAGMA secure_delete=ON')
        db.execute('BEGIN IMMEDIATE')
        db.execute('CREATE TABLE IF NOT EXISTS settings '
                   '(scope TEXT, topic TEXT, value TEXT, PRIMARY KEY (scope, topic))')
        yield db


def put(db, scope, topic, value):
    db.execute('INSERT OR REPLACE INTO settings VALUES (?, ?, ?)', (scope, topic, value))


def next_offer(db):
    row = db.execute("SELECT value FROM settings WHERE scope='system' AND topic='next'").fetchone()
    return row[0] if row else None


def preferences(db, folder):
    rows = {'all': {}, 'project': {}}
    for scope, topic, value in db.execute(
            "SELECT scope,topic,value FROM settings WHERE scope IN ('all',?)", (project_id(folder),)):
        if topic in TOPICS and isinstance(value, str) and valid(value):
            rows['all' if scope == 'all' else 'project'][topic] = value
    return rows


def valid(rule):
    return bool(rule.strip()) and len(rule) <= 140 and rule.isprintable() and '[jstack:' not in rule.lower()


def active_rules(choices):
    active = {**choices['all'], **choices['project']}
    return LIMITS + json.dumps(active, ensure_ascii=False, sort_keys=True) if active else ''


def read_preferences(folder, path=DB):
    if not path.exists() or path.is_symlink() or path.parent.is_symlink():
        return ''
    with closing(sqlite3.connect(path.resolve().as_uri()+'?mode=ro', uri=True, timeout=1)) as db:
        return active_rules(preferences(db, folder))


def start(folder, *, today=None, path=DB):
    """Only a date and user-approved preferences ever cross the tool boundary."""
    today = today or date.today()
    with store(path) as db:
        due = next_offer(db)
        offer = bool(due and due != 'off' and today >= date.fromisoformat(due))
        if not due or offer:
            put(db, 'system', 'next', (today + WEEK).isoformat())
        choices = preferences(db, folder)
    return '\n'.join(filter(None, (active_rules(choices), OFFER if offer else '')))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest='action', required=True)
    commands.add_parser('start', help='코딩 시작 시 개인 기준과 이번에 필요한 제안만 출력')
    commands.add_parser('read', help='회고 날짜를 바꾸지 않고 적용할 개인 기준만 읽기')
    commands.add_parser('show', help='현재 폴더와 전체에 저장한 기준, 다음 제안 날짜 확인')
    commands.add_parser('weekly').add_argument('mode', choices=('on', 'off', 'done'))
    for action in ('set', 'remove'):
        cmd = commands.add_parser(action)
        cmd.add_argument('scope', choices=('project', 'all'))
        cmd.add_argument('topic', choices=TOPICS)
        if action == 'set':
            cmd.add_argument('rule')
        cmd.add_argument('--approved', action='store_true', required=True,
                         help='사용자가 이 범위와 변경을 직접 골랐을 때만 사용')
    args = parser.parse_args()
    if args.action in ('start','read'):
        text = start(Path.cwd()) if args.action == 'start' else read_preferences(Path.cwd())
        if text:
            print(text)
        return
    if args.action == 'set' and not valid(args.rule):
        parser.error('조건과 행동을 한 줄 140자 안으로 적어 주세요.')
    if args.action == 'show' and not DB.exists():
        print('개인 기준 없음. 첫 코딩부터 기본 방식으로 시작합니다.')
        return
    with store(DB) as db:
        if args.action == 'weekly' and not (args.mode == 'done' and next_offer(db) == 'off'):
            value = 'off' if args.mode == 'off' else (date.today()+WEEK).isoformat()
            put(db, 'system', 'next', value)
        if args.action in ('set', 'remove'):
            scope = project_id(Path.cwd()) if args.scope == 'project' else 'all'
            if args.action == 'set':
                put(db, scope, args.topic, args.rule.strip())
            else:
                db.execute('DELETE FROM settings WHERE scope=? AND topic=?', (scope, args.topic))
        state = dict(preferences(db, Path.cwd()), next_offer=next_offer(db))
    print(json.dumps(state, ensure_ascii=False, sort_keys=True))


if __name__ == '__main__':
    try:
        main()
    except (sqlite3.Error, OSError, ValueError) as exc:
        sys.exit('개인 설정을 처리하지 못했습니다. 기존 기본 방식은 그대로 쓸 수 있습니다. ' + str(exc))
