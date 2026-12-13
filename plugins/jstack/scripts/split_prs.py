#!/usr/bin/env python3
"""Split a finished branch into review branches cut from its final code.

Each group in the plan becomes branch <prefix><name>, built on the previous
group. Files are taken from --tip, never replayed from history, so the last
branch is identical to --tip. Runs in a temporary worktree; the caller's
checkout is not touched and nothing is pushed.

Plan file, one group per line:  name | path path dir ...
"""
import argparse
import os
import shutil
import subprocess
import sys
import tempfile


def git(*args, cwd=None, check=True):
    r = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True)
    if check and r.returncode != 0:
        raise SystemExit(f"git {' '.join(args)} failed:\n{r.stderr.strip()}")
    return r


def read_plan(path):
    groups = []
    for n, line in enumerate(open(path, encoding="utf-8"), 1):
        line = line.split("#", 1)[0].strip()
        if not line:
            continue
        if "|" not in line:
            raise SystemExit(f"plan line {n}: expected 'name | paths'")
        name, paths = (s.strip() for s in line.split("|", 1))
        if not name or not paths.split():
            raise SystemExit(f"plan line {n}: empty name or paths")
        groups.append((name, [p.rstrip("/") for p in paths.split()]))
    if not groups:
        raise SystemExit("plan is empty")
    return groups


def assign(changed, groups):
    owned = {name: [] for name, _ in groups}
    unassigned = []
    for f in changed:
        for name, prefixes in groups:
            if any(f == p or f.startswith(p + "/") for p in prefixes):
                owned[name].append(f)
                break
        else:
            unassigned.append(f)
    return owned, unassigned


def split(repo, base, tip, plan, check_cmd, prefix, force):
    groups = read_plan(plan)
    fork = git("merge-base", base, tip, cwd=repo).stdout.strip()
    changed = [l for l in git("diff", "--name-only", "--no-renames", fork, tip, cwd=repo).stdout.splitlines() if l]
    owned, unassigned = assign(changed, groups)
    if unassigned:
        raise SystemExit("files changed on tip but in no group:\n  " + "\n  ".join(unassigned))
    empty = [n for n, fs in owned.items() if not fs]
    if empty:
        raise SystemExit("groups with no changed files: " + ", ".join(empty))
    for name, _ in groups:
        if git("rev-parse", "--verify", "--quiet", f"refs/heads/{prefix}{name}", cwd=repo, check=False).returncode == 0 and not force:
            raise SystemExit(f"branch {prefix}{name} exists (use --force to overwrite)")

    tip_files = set(git("ls-tree", "-r", "--name-only", tip, cwd=repo).stdout.splitlines())
    wt = tempfile.mkdtemp(prefix="split-prs-")
    shutil.rmtree(wt)
    git("worktree", "add", "--detach", wt, fork, cwd=repo)
    results = []
    try:
        for i, (name, _) in enumerate(groups, 1):
            present = [f for f in owned[name] if f in tip_files]
            gone = [f for f in owned[name] if f not in tip_files]
            if present:
                git("checkout", tip, "--", *present, cwd=wt)
            if gone:
                git("rm", "-q", "--ignore-unmatch", "--", *gone, cwd=wt)
            git("-c", "user.name=split-prs", "-c", "user.email=split-prs@localhost",
                "commit", "-q", "--no-verify", "-m", f"split {i}/{len(groups)}: {name}", cwd=wt)
            git("branch", "-f", f"{prefix}{name}", "HEAD", cwd=wt)
            ok = True
            if check_cmd:
                ok = subprocess.run(check_cmd, shell=True, cwd=wt).returncode == 0
            results.append((f"{prefix}{name}", len(owned[name]), ok))
            if not ok:
                break
        same = git("diff", "--quiet", "HEAD", tip, cwd=wt, check=False).returncode == 0
    finally:
        git("worktree", "remove", "--force", wt, cwd=repo, check=False)

    for branch, count, ok in results:
        print(f"{branch}\t{count} files\t{'check ok' if ok else 'CHECK FAILED'}")
    if not all(ok for _, _, ok in results):
        print("stopped at failed check; fix group boundaries and rerun")
        return 1
    print("last branch == tip" if same else "LAST BRANCH DIFFERS FROM TIP")
    return 0 if same else 1


def self_test():
    d = tempfile.mkdtemp(prefix="split-prs-test-")
    try:
        def sh(*a):
            git(*a, cwd=d)
        sh("init", "-q", "-b", "main")
        sh("config", "user.email", "t@t")
        sh("config", "user.name", "t")
        os.makedirs(f"{d}/api")
        os.makedirs(f"{d}/ui")
        for p, c in {"api/a.ts": "a1", "ui/b.ts": "b1", "old.txt": "x", "README": "r"}.items():
            open(f"{d}/{p}", "w").write(c)
        sh("add", "-A")
        sh("commit", "-q", "-m", "base")
        sh("checkout", "-q", "-b", "feature")
        open(f"{d}/api/a.ts", "w").write("a2")
        open(f"{d}/api/new.ts", "w").write("n")
        open(f"{d}/ui/b.ts", "w").write("b2")
        os.remove(f"{d}/old.txt")
        sh("add", "-A")
        sh("commit", "-q", "-m", "wip1")
        open(f"{d}/ui/b.ts", "w").write("b3")
        sh("commit", "-q", "-am", "review fix")
        plan = f"{d}/../split-plan-{os.path.basename(d)}.txt"
        open(plan, "w").write("# test\napi | api/\nui | ui old.txt\n")

        # ui group must see api/new.ts from the previous group
        rc = split(d, "main", "feature", plan, "test -f api/new.ts", "split/", False)
        assert rc == 0, "split should pass"
        assert git("diff", "--quiet", "split/ui", "feature", cwd=d, check=False).returncode == 0
        assert git("diff", "--name-only", "main", "split/api", cwd=d).stdout.split() == ["api/a.ts", "api/new.ts"]
        assert git("show", "split/api:ui/b.ts", cwd=d).stdout == "b1", "ui untouched in api piece"

        # existing branches refuse without --force
        try:
            split(d, "main", "feature", plan, None, "split/", False)
            raise AssertionError("should refuse existing branch")
        except SystemExit as e:
            assert "exists" in str(e)

        # failing check stops
        rc = split(d, "main", "feature", plan, "false", "split/", True)
        assert rc == 1, "failed check must return 1"

        # unassigned file
        open(plan, "w").write("api | api\n")
        try:
            split(d, "main", "feature", plan, None, "split/", True)
            raise AssertionError("should reject unassigned files")
        except SystemExit as e:
            assert "in no group" in str(e) and "ui/b.ts" in str(e)
        os.remove(plan)
        assert not [l for l in git("worktree", "list", cwd=d).stdout.splitlines()[1:]], "worktree cleaned"
        print("self-test ok")
    finally:
        shutil.rmtree(d, ignore_errors=True)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--base")
    ap.add_argument("--tip")
    ap.add_argument("--plan")
    ap.add_argument("--check", help="command run in each piece (e.g. install + typecheck)")
    ap.add_argument("--prefix", default="split/")
    ap.add_argument("--force", action="store_true", help="overwrite existing split branches")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    if a.self_test:
        return self_test()
    if not (a.base and a.tip and a.plan):
        ap.error("--base, --tip, --plan required")
    repo = git("rev-parse", "--show-toplevel").stdout.strip()
    return split(repo, a.base, a.tip, a.plan, a.check, a.prefix, a.force)


if __name__ == "__main__":
    sys.exit(main())
