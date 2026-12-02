r"""Tests for the code graph wrapper (team\graph.py).

Run: .venv\Scripts\python.exe app\test_graph.py      (needs git; the real-tool tests need code-review-graph)
"""
from __future__ import annotations

import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from team import graph  # noqa: E402
from wb_settings import Settings  # noqa: E402

NL = chr(10)
failures: list[str] = []
TMP = Path(tempfile.mkdtemp(prefix="wb-graph-test-"))
START = Path(__file__).resolve().parent.parent / "05-eval" / "golden-jobs" / "web-02-shop-cart" / "start"


def check(name: str, ok: bool, detail: str = "") -> None:
    print(f"{'PASS' if ok else 'FAIL'}  {name}" + (f"  ({detail})" if detail and not ok else ""))
    if not ok:
        failures.append(f"{name}: {detail}")


def git(repo: Path, *a: str) -> None:
    subprocess.run(["git", "-c", "user.email=t@t", "-c", "user.name=t", *a], cwd=repo, check=True,
                   capture_output=True)


def make_repo(name: str) -> Path:
    repo = TMP / name
    shutil.copytree(START, repo)
    git(repo, "init", "-q")
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "start")
    return repo


s = Settings()
s.team_graph = True
repo = make_repo("repo with space")

if graph.executable(s) is None:
    print("SKIP  real-tool tests: code-review-graph not found")
else:
    check("available", graph.available(s))
    check("ensure builds", graph.ensure(s, repo))
    ex = repo / ".git/info/exclude"
    check("exclude line once", ex.read_text().count(".code-review-graph/") == 1
          and graph.ensure(s, repo) and ex.read_text().count(".code-review-graph/") == 1)
    c = graph.callers(s, repo, "src/cart.js", "shipping")
    check("callers of shipping = summary, relative", [(u.file, u.name) for u in c] == [("src/cart.js", "summary")])
    check("Use str", bool(c) and str(c[0]) == "summary (src/cart.js:36)")
    check("name in another file not matched", graph.callers(s, repo, "src/money.js", "shipping") == [])
    check("tests_for formatSEK", graph.tests_for(s, repo, "src/money.js", "formatSEK") == ["test/cart.test.js"])
    im = graph.impact(s, repo, ["src/money.js"])
    check("impact: tests reached", im.tests == ["test/cart.test.js"], str(im))
    # a caller outside the changed file (the fixture's cart.js doesn't use formatSEK, so add one)
    (repo / "src" / "view.js").write_text(
        "import { formatSEK } from './money.js';\nexport function label(x) {\n  return formatSEK(x);\n}\n")
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "view")
    check("ensure updates", graph.ensure(s, repo))
    im = graph.impact(s, repo, ["src/money.js"])
    check("impact: callers outside the changed files",
          [(u.file, u.name, f) for u, f in im.callers] == [("src/view.js", "label", "formatSEK")], str(im))
    im2 = graph.impact(s, repo, ["src/money.js", "src/view.js"])
    check("impact: callers inside the changed files dropped", im2.callers == [], str(im2))
    # the same function name in two files: each file's callers and tests stay apart
    (repo / "src" / "legacy.js").write_text(
        "export function shipping(cart) {\n  return 99;\n}\n\nexport function legacyTotal(cart) {\n"
        "  return shipping(cart);\n}\n")
    (repo / "test" / "legacy.test.js").write_text(
        "import { shipping } from '../src/legacy.js';\nimport test from 'node:test';\n"
        "test('legacy shipping', () => { shipping({}); });\n")
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "legacy")
    check("ensure updates again", graph.ensure(s, repo))
    cl = graph.callers(s, repo, "src/legacy.js", "shipping")
    check("same name: legacy callers only", [(u.file, u.name) for u in cl] == [("src/legacy.js", "legacyTotal")], str(cl))
    cc = graph.callers(s, repo, "src/cart.js", "shipping")
    check("same name: cart callers only", [(u.file, u.name) for u in cc] == [("src/cart.js", "summary")], str(cc))
    tl = graph.tests_for(s, repo, "src/legacy.js", "shipping")
    tc = graph.tests_for(s, repo, "src/cart.js", "shipping")
    check("same name: tests apart", "test/legacy.test.js" in tl and "test/legacy.test.js" not in tc, str((tl, tc)))
    # a broken graph folder: update fails, ensure rebuilds
    (repo / ".code-review-graph" / "graph.db").write_bytes(b"garbage")
    check("ensure recovers from a broken graph", graph.ensure(s, repo))
    check("and answers after it", [u.name for u in graph.callers(s, repo, "src/cart.js", "shipping")] == ["summary"])

off = Settings()
off.team_graph = False
check("off: nothing", graph.callers(off, repo, "src/cart.js", "shipping") == [] and not graph.available(off)
      and not graph.ensure(off, repo))

wt = TMP / "wt"
wt.mkdir()
common = TMP / "main" / ".git"
wtgit = common / "worktrees" / "wt"
wtgit.mkdir(parents=True)
(wtgit / "commondir").write_text("../.." + NL)
(wt / ".git").write_text(f"gitdir: {wtgit}" + NL)
graph._exclude(wt)
check("worktree: exclude goes to the common git dir",
      (common / "info" / "exclude").read_text().count(".code-review-graph/") == 1
      and not (wtgit / "info" / "exclude").exists())
nog = TMP / "nogit"
nog.mkdir()
logs: list[str] = []
graph._exclude(nog, log=logs.append)
check("no git folder: logged", len(logs) == 1 and logs[0].startswith("code graph:"), str(logs))

logs = []
bad = Settings()
bad.team_graph, bad.team_graph_cmd = True, str(TMP / "nope.exe")
graph.callers(bad, repo, "src/cart.js", "shipping", log=logs.append)
graph.impact(bad, repo, ["src/cart.js"], log=logs.append)
check("missing exe: one log line, starts 'code graph:'", len(logs) == 1 and logs[0].startswith("code graph:"), str(logs))
check("missing exe: ensure false", graph.ensure(bad, repo) is False)

# fake command: subprocess.run is patched to run `python -c <code>` instead (a .cmd can't run without a shell);
# the timeout path patches QUERY_TIMEOUT to 1 s
real_run = graph.subprocess.run


def fake(code: str):
    def run(cmd, **kw):
        return real_run([sys.executable, "-c", code], **kw)
    return run


fk = Settings()
fk.team_graph, fk.team_graph_cmd = True, sys.executable   # any existing file
for label, code, patch_timeout in (("not json", "print('not json')", False),
                                   ("exit 3", "import sys; sys.exit(3)", False),
                                   ("slow", "import time; time.sleep(5)", True)):
    logs = []
    old = graph.QUERY_TIMEOUT
    if patch_timeout:
        graph.QUERY_TIMEOUT = 1
    graph.subprocess.run = fake(code)
    try:
        a = graph.callers(fk, repo, "src/cart.js", "shipping", log=logs.append)
        b = graph.impact(fk, repo, ["src/cart.js"], log=logs.append)
        t = graph.tests_for(fk, repo, "src/cart.js", "shipping", log=logs.append)
    finally:
        graph.subprocess.run = real_run
        graph.QUERY_TIMEOUT = old
    check(f"fake {label}: empty results", a == [] and t == [] and b.callers == [] and b.tests == [], str((a, b, t)))
    check(f"fake {label}: log lines start 'code graph:'", len(logs) == 3 and all(x.startswith("code graph:") for x in logs),
          str(logs))

# the breaker: a build that times out switches the graph off for that repo for the rest of the process
graph_calls: list[str] = []


def counting(code: str):
    def run(cmd, **kw):
        if cmd and Path(str(cmd[0])) == Path(sys.executable):   # the graph command (git calls pass through)
            graph_calls.append(cmd[1])
            return real_run([sys.executable, "-c", code], **kw)
        return real_run(cmd, **kw)
    return run


brk = make_repo("breaker")
logs = []
old_build = graph.BUILD_TIMEOUT
graph.BUILD_TIMEOUT = 1
graph.subprocess.run = counting("import time; time.sleep(5)")
try:
    first = graph.ensure(fk, brk, log=logs.append)
    n_first = list(graph_calls)
    second = graph.ensure(fk, brk, log=logs.append)
    c2 = graph.callers(fk, brk, "src/cart.js", "shipping", log=logs.append)
    t2 = graph.tests_for(fk, brk, "src/cart.js", "shipping", log=logs.append)
    i2 = graph.impact(fk, brk, ["src/cart.js"], log=logs.append)
finally:
    graph.subprocess.run = real_run
    graph.BUILD_TIMEOUT = old_build
check("breaker: a timed-out build -> ensure False, one build call", first is False and n_first == ["build"], str(n_first))
check("breaker: second ensure and the queries make no subprocess call", second is False and graph_calls == ["build"]
      and c2 == [] and t2 == [] and i2.callers == [] and i2.tests == [], str(graph_calls))
check("breaker: one 'switched off for this job' line, all lines 'code graph:'",
      sum("switched off for this job" in x for x in logs) == 1 and all(x.startswith("code graph:") for x in logs)
      and graph.broken(brk), str(logs))
check("breaker: other repos are not switched off", not graph.broken(repo))

# update fails and the fallback build fails too: switched off as well
brk2 = make_repo("breaker2")
(brk2 / graph.FOLDER).mkdir()
graph_calls.clear()
logs = []
graph.subprocess.run = counting("import sys; sys.exit(3)")
try:
    a = graph.ensure(fk, brk2, log=logs.append)
    b = graph.ensure(fk, brk2, log=logs.append)
finally:
    graph.subprocess.run = real_run
check("breaker: update + fallback build failing -> off after one try each", a is False and b is False
      and graph_calls == ["update", "build"] and graph.broken(brk2), str(graph_calls))

# records whose line number isn't a number are skipped, the rest kept
okf = make_repo("lines")
cart = (okf / "src" / "cart.js").resolve().as_posix()
code = ("import json; print(json.dumps({'results': [{'file_path': %r, 'name': 'bad', 'line_start': 'abc'}, "
        "{'file_path': %r, 'name': 'good', 'line_start': 12}], "
        "'changed_nodes': [{'qualified_name': 'm::shipping', 'name': 'shipping', 'kind': 'Function'}], "
        "'edges': [{'kind': 'CALLS', 'source': 'u::bad', 'target': 'm::shipping'}, "
        "{'kind': 'CALLS', 'source': 'u::good', 'target': 'm::shipping'}], "
        "'impacted_nodes': [{'qualified_name': 'u::bad', 'name': 'bad', 'kind': 'Function', 'file_path': %r, "
        "'line_start': [1]}, {'qualified_name': 'u::good', 'name': 'good', 'kind': 'Function', 'file_path': %r, "
        "'line_start': '7'}]}))") % (cart, cart, cart, cart)
graph.subprocess.run = fake(code)
try:
    cl = graph.callers(fk, okf, "src/money.js", "formatSEK")
    im2 = graph.impact(fk, okf, ["src/money.js"])
finally:
    graph.subprocess.run = real_run
check("non-numeric line_start: callers skip the record", [(u.name, u.line) for u in cl] == [("good", 12)], str(cl))
check("non-numeric line_start: impact skips the record",
      [(u.name, u.line, f) for u, f in im2.callers] == [("good", 7, "shipping")], str(im2.callers))

shutil.rmtree(TMP, ignore_errors=True)
print()
if failures:
    print(f"{len(failures)} FAILED")
    sys.exit(1)
print("All passed")
