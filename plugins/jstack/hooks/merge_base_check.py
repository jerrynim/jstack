#!/usr/bin/env python3
"""PreToolUse hook: before `gh pr merge`, ask the user when the PR's base is not
the repo's default branch, or when open PRs are stacked on its head branch.

Stays silent (allows) on anything it cannot resolve. Never denies.
"""
import json
import os
import re
import shlex
import subprocess
import sys

GH = os.environ.get("JSTACK_GH", "gh")
MERGE = re.compile(r"(?:^|[;&|(\s])gh\s+pr\s+merge(?=\s|$)")


def gh(*args):
    r = subprocess.run([GH, *args], capture_output=True, text=True, timeout=8)
    if r.returncode != 0:
        raise RuntimeError(r.stderr.strip())
    return r.stdout


def merge_target(command):
    """Return (pr, repo) from the first `gh pr merge` in command."""
    m = MERGE.search(command)
    if not m:
        return None
    try:
        tokens = shlex.split(command[m.end():])
    except ValueError:
        tokens = command[m.end():].split()
    pr = repo = None
    i = 0
    while i < len(tokens):
        t = tokens[i]
        if t in ("&&", "||", ";", "|"):
            break
        if t in ("-R", "--repo"):
            repo = tokens[i + 1] if i + 1 < len(tokens) else None
            i += 2
            continue
        if t.startswith("--repo="):
            repo = t.split("=", 1)[1]
        elif t in ("-b", "--body", "-t", "--subject", "-F", "--body-file", "-A", "--author-email", "--match-head-commit"):
            i += 2
            continue
        elif not t.startswith("-") and pr is None:
            pr = t
        i += 1
    return pr or "", repo


def check(command):
    target = merge_target(command)
    if target is None:
        return None
    pr, repo = target
    rflag = ["-R", repo] if repo else []
    view = json.loads(gh("pr", "view", *([pr] if pr else []), *rflag, "--json", "number,baseRefName,headRefName,url"))
    url_repo = "/".join(view["url"].split("/")[3:5])
    default = json.loads(gh("repo", "view", url_repo, "--json", "defaultBranchRef"))["defaultBranchRef"]["name"]
    children = json.loads(gh("pr", "list", "-R", url_repo, "--base", view["headRefName"], "--state", "open", "--json", "number"))

    notes = []
    if view["baseRefName"] != default:
        notes.append(
            f"PR #{view['number']} 의 base 가 '{view['baseRefName']}' 이다(기본 브랜치 '{default}' 아님). "
            f"이대로 머지하면 {default} 에 들어가지 않는다. 앞 PR 이 이미 머지됐으면 base 를 기본 브랜치({default})로 바꾼 뒤 머지한다."
        )
    if children:
        nums = ", ".join(f"#{c['number']}" for c in children)
        notes.append(
            f"열린 PR {nums} 이(가) 이 PR 브랜치 '{view['headRefName']}' 를 base 로 쓴다. "
            f"머지 뒤 그 PR 들의 base 를 기본 브랜치({default})로 바꿔야 한다(저절로 안 바뀔 수 있다)."
        )
    return " ".join(notes) or None


def main():
    try:
        event = json.load(sys.stdin)
        if event.get("tool_name") != "Bash":
            return 0
        reason = check(event.get("tool_input", {}).get("command", ""))
    except Exception:
        return 0
    if reason:
        print(json.dumps({
            "hookSpecificOutput": {
                "hookEventName": "PreToolUse",
                "permissionDecision": "ask",
                "permissionDecisionReason": "[jstack merge-base] " + reason,
            }
        }, ensure_ascii=False))
    return 0


def self_test():
    import tempfile
    stub = tempfile.NamedTemporaryFile("w", suffix=".py", delete=False)
    stub.write(
        "import json,os,sys\n"
        "a=sys.argv[1:]\n"
        "base=os.environ.get('STUB_BASE','main'); kids=os.environ.get('STUB_KIDS','')\n"
        "if os.environ.get('STUB_FAIL'): sys.exit(1)\n"
        "if a[:2]==['pr','view']: print(json.dumps({'number':7,'baseRefName':base,'headRefName':'feat-a','url':'https://github.com/o/r/pull/7'}))\n"
        "elif a[:2]==['repo','view']: print(json.dumps({'defaultBranchRef':{'name':'main'}}))\n"
        "elif a[:2]==['pr','list']: print(json.dumps([{'number':int(k)} for k in kids.split(',') if k]))\n"
    )
    stub.close()
    wrapper = stub.name + ".sh"
    with open(wrapper, "w") as f:
        f.write(f'#!/bin/sh\nexec "{sys.executable}" -I "{stub.name}" "$@"\n')
    os.chmod(wrapper, 0o755)

    def run(cmd, tool="Bash", **env):
        e = {**os.environ, "JSTACK_GH": wrapper, **env}
        r = subprocess.run([sys.executable, "-I", __file__], input=json.dumps({"tool_name": tool, "tool_input": {"command": cmd}}),
                           capture_output=True, text=True, env=e)
        assert r.returncode == 0, r.stderr
        return json.loads(r.stdout)["hookSpecificOutput"]["permissionDecisionReason"] if r.stdout.strip() else None

    try:
        assert merge_target("gh pr merge 12 --squash -R o/r") == ("12", "o/r")
        assert merge_target("cd x && gh pr merge --merge") == ("", None)
        assert merge_target("gh pr view 3") is None
        assert merge_target("echo 'gh pr merged'") is None
        assert run("gh pr merge 7 --squash") is None, "base main, no children → silent"
        r = run("gh pr merge 7 --squash", STUB_BASE="feat-0")
        assert r and "feat-0" in r and "base" in r
        r = run("gh pr merge 7", STUB_KIDS="8,9")
        assert r and "#8, #9" in r
        assert run("gh pr list") is None
        assert run("gh pr merge 7", tool="Edit", STUB_BASE="x") is None
        assert run("gh pr merge 7", STUB_BASE="x", STUB_FAIL="1") is None, "gh failure → silent"
        print("self-test ok")
    finally:
        os.remove(stub.name)
        os.remove(wrapper)
    return 0


if __name__ == "__main__":
    sys.exit(self_test() if "--self-test" in sys.argv else main())
