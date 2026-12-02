"""Tests for the Scout, the Checker and the team loop (team\\scout.py, checker.py, loop.py), with fake models.

Run: .venv\\Scripts\\python.exe app\\test_loop.py      (needs node and git; no models, no network)
"""
from __future__ import annotations

import json
import shutil
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import wb_ai  # noqa: E402
from team import checker, jobs, llm, loop, scout  # noqa: E402
from wb_settings import Settings  # noqa: E402

failures: list[str] = []
TMP = Path(tempfile.mkdtemp(prefix="wb-loop-test-"))


def check(name: str, ok: bool, detail: str = "") -> None:
    print(f"{'PASS' if ok else 'FAIL'}  {name}" + (f"  ({detail})" if detail and not ok else ""))
    if not ok:
        failures.append(f"{name}: {detail}")


# ---- reading model answers ----------------------------------------------------------------------

check("first_json: inside ```json, with braces in strings",
      llm.first_json('Here:\n```json\n{"a": "x { y }", "b": [1, {"c": 2}]}\n```') == {"a": "x { y }", "b": [1, {"c": 2}]})
check("first_json: bare object after a sentence, escaped quotes",
      llm.first_json('Sure. {"a": "say \\"hi\\"", "n": 1} done') == {"a": 'say "hi"', "n": 1})
check("first_json: none", llm.first_json("no json here") is None)

files = ["src/cart.js", "src/money.js", "test/cart.test.js"]
p = scout.parse(json.dumps({
    "requirements": ["amounts rounded to 2 decimals", "FREESHIP makes shipping 0"],
    "places": [{"requirement": 2, "file": "./src/cart.js", "where": "shipping()", "change": "0 when FREESHIP"},
               {"requirement": 1, "file": "cart.js", "where": "summary()"}],
    "files": [{"path": "src/money.js", "why": "rounding helper"}, {"path": "src/nowhere.js"},
              {"path": "src/codes.js", "new": True}]}), files)
check("Scout: paths are matched to real files (./ and bare names), places add their files",
      p.files == ["src/money.js", "src/cart.js"] and p.places[0]["file"] == "src/cart.js", str(p.files))
check("Scout: an invented path is a problem, a new file is not",
      p.problems == ["the Scout named src/nowhere.js, which isn't in the repository"], str(p.problems))
check("Scout: the pack names requirements and places for the Builder",
      "R2. FREESHIP makes shipping 0" in p.for_prompt() and "R2 → src/cart.js: shipping() — 0 when FREESHIP"
      in p.for_prompt(), p.for_prompt())
check("Scout: no JSON is not a usable pack", not scout.parse("I think you should edit cart.js", files).ok)

src = TMP / "outline"
(src / "src").mkdir(parents=True)
(src / "src" / "cart.js").write_text("export const SHIPPING = 49;\n\nexport function shipping(cart) {\n  return 1;\n}\n"
                                     "export const total = (c) => 1;\n", encoding="utf-8")
(src / "Program.cs").write_text('app.MapGet("/api/todos", () => 1);\npublic class TodoStore\n{\n'
                                "    public Todo Add(string title)\n    {\n", encoding="utf-8")
m = scout.repo_map(src, ["src/cart.js", "Program.cs"])
check("the repository map lists functions, constants, endpoints and classes by line",
      all(x in m for x in ("3 export function shipping(cart) {", "1 export const SHIPPING = 49;",
                           "6 export const total", '1 app.MapGet("/api/todos"', "2 public class TodoStore",
                           "4 public Todo Add(string title)")), m)

p = scout.ContextPack(requirements=["FREESHIP makes shipping 0"], files=["src/cart.js"],
                      places=[{"requirement": 1, "file": "src/cart.js", "where": "shipping (line 30)"}])
before = p.for_prompt()
p.uses = ["src/cart.js shipping (line 30): called by summary (src/cart.js:36); tests: none found"]
t = p.for_prompt()
check("for_prompt: uses section", "Code that uses these functions (from the code graph; it can miss some):" in t
      and "called by summary (src/cart.js:36)" in t, t)
check("for_prompt: uses come after the places", t.index("Where each one happens") < t.index("Code that uses"))
check("for_prompt: no section when empty", "code graph" not in scout.ContextPack(requirements=["x"], files=["a"]).for_prompt())
check("for_prompt: unchanged without uses", before == scout.ContextPack(
    requirements=p.requirements, files=p.files, places=p.places).for_prompt())

# add_uses with a fake graph (no real tool needed)
from team import graph  # noqa: E402
_real = (graph.available, graph.ensure, graph.callers, graph.tests_for)
fake_calls: list = []
graph.available = lambda s: True
graph.ensure = lambda s, repo, log=None: True
graph.callers = lambda s, repo, file, name, log=None: [graph.Use("src/a.js", f"user{i}", i) for i in range(30)]
graph.tests_for = lambda s, repo, file, name, log=None: [f"test/t{i}.js" for i in range(30)]
try:
    sf = Settings()
    sf.team_graph = True
    pk = scout.ContextPack(requirements=["x"], files=["src/cart.js"], places=[
        {"requirement": 1, "file": "src/cart.js", "where": "shipping (line 3)"},
        {"requirement": 1, "file": "src/cart.js", "where": "shipping() again"},
        {"requirement": 1, "file": "src/cart.js", "where": "the whole file"},
        {"requirement": 1, "file": "src/cart.js", "where": "nothere()"}])
    scout.add_uses(sf, pk, src)
    check("add_uses: caps 15 callers and 10 tests, one line per function (no repeats)",
          len(pk.uses) == 1 and pk.uses[0].count("user") == 15 and pk.uses[0].count("test/t") == 10, str(pk.uses))
    check("add_uses: line starts with file, name and the definition line",
          pk.uses[0].startswith("src/cart.js shipping (line 3): called by "), pk.uses[0][:60])
    check("add_uses: files unchanged", pk.files == ["src/cart.js"])
    many = scout.ContextPack(requirements=["x"], files=["src/big.js"], places=[
        {"requirement": 1, "file": "src/big.js", "where": f"fn{n:03d}name (line 1)"} for n in range(60)])
    (src / "src" / "big.js").write_text("".join(f"export function fn{n:03d}name(a) {{\n  return a;\n}}\n"
                                                for n in range(60)), encoding="utf-8")
    scout.add_uses(sf, many, src)
    body = "\n".join(many.uses)
    check("add_uses: the section stays within 2500 characters", 0 < len(many.uses) < 60 and len(many.for_prompt()) > 0
          and len(scout.uses_section(many.uses)) <= 2500, str(len(scout.uses_section(many.uses))))
    ens: list = []
    graph.ensure = lambda s, repo, log=None: ens.append(1) or True
    for where, want in (("in shipping()", ["shipping"]), ("function shipping()", ["shipping"]),
                        ("Cart.shipping", ["shipping"]), ("the whole file", [])):
        lg2: list[str] = []
        ens.clear()
        q = scout.ContextPack(requirements=["x"], files=["src/cart.js"],
                              places=[{"requirement": 1, "file": "src/cart.js", "where": where}])
        scout.add_uses(sf, q, src, log=lg2.append)
        got = [u.split()[1] for u in q.uses]
        check(f"add_uses: where {where!r} -> {want}", got == want, str(q.uses))
        if not want:
            check("add_uses: nothing resolved: no ensure, no log line", ens == [] and lg2 == [], str((ens, lg2)))
    check("uses_section: no line fits -> empty", scout.uses_section(["x" * 3000]) == "")
    check("for_prompt: no heading over an empty section",
          "code graph" not in scout.ContextPack(requirements=["x"], files=["a"], uses=["x" * 3000]).for_prompt())
    graph.ensure = lambda s, repo, log=None: True
    pl = [{"requirement": 1, "file": "src/cart.js", "where": "shipping (line 3)"}]
    for label, cs, ts, want in (
            ("nothing known", [], [], None),
            ("callers, no tests", [graph.Use("src/a.js", "caller", 7)], [],
             "src/cart.js shipping (line 3): called by caller (src/a.js:7); tests: none found"),
            ("tests, no callers", [], ["test/x.js"],
             "src/cart.js shipping (line 3): no callers found; tests: test/x.js")):
        graph.callers = lambda s, repo, file, name, log=None, cs=cs: cs
        graph.tests_for = lambda s, repo, file, name, log=None, ts=ts: ts
        lg3: list[str] = []
        q = scout.ContextPack(requirements=["x"], files=["src/cart.js"], places=[dict(d) for d in pl])
        scout.add_uses(sf, q, src, log=lg3.append)
        check(f"add_uses: {label}", q.uses == ([want] if want else []), str(q.uses))
        check(f"add_uses: {label}: log line stays", len(lg3) == 1 and lg3[0].startswith("code graph:"), str(lg3))
        if want is None:
            check("add_uses: nothing known -> no section", "code graph" not in q.for_prompt())
    graph.ensure = lambda s, repo, log=None: False
    off = scout.ContextPack(requirements=["x"], files=["src/cart.js"],
                            places=[{"requirement": 1, "file": "src/cart.js", "where": "shipping (line 3)"}])
    scout.add_uses(sf, off, src)
    check("add_uses: graph not usable leaves the pack alone", off.uses == [])
finally:
    graph.available, graph.ensure, graph.callers, graph.tests_for = _real

# with the real tool on the cart fixture
import subprocess  # noqa: E402
s_on = Settings()
s_on.team_graph = True
if graph.executable(s_on) is None:
    print("SKIP  real-tool Scout check: code-review-graph not found")
else:
    cart = TMP / "cart-fixture"
    shutil.copytree(Path(__file__).resolve().parent.parent / "05-eval" / "golden-jobs" / "web-02-shop-cart" / "start", cart)
    for a in (("init", "-q"), ("add", "-A"), ("commit", "-qm", "start")):
        subprocess.run(["git", "-c", "user.email=t@t", "-c", "user.name=t", *a], cwd=cart, check=True, capture_output=True)
    rp = scout.ContextPack(requirements=["FREESHIP makes shipping 0"], files=["src/cart.js"],
                           places=[{"requirement": 1, "file": "src/cart.js", "where": "shipping (line 30)"}])
    lg: list[str] = []
    scout.add_uses(s_on, rp, cart, log=lg.append)
    check("add_uses (real tool): cart shipping is used by summary",
          rp.uses == ["src/cart.js shipping (line 30): called by summary (src/cart.js:36); tests: none found"], str(rp.uses))
    check("add_uses (real tool): files unchanged", rp.files == ["src/cart.js"])
    check("add_uses: log line", lg == ["code graph: 1 callers, 0 tests for the Scout"], str(lg))

v = checker.parse("R1: DONE - src/cart.js:40 rounds\nR2: MISSING - shipping() ignores the code\nVERDICT: PASS\n"
                  "FIX list:\n(none)", 2)
check("Checker: PASS with a MISSING requirement counts as FIX, and the list comes from it",
      v.verdict == "FIX" and v.fix_list == ["R2: shipping() ignores the code"], f"{v.verdict} {v.fix_list}")
v = checker.parse("**R1:** DONE – ok\n**R2:** WRONG – 'save10' fails\n**VERDICT:** FIX\nFIX list:\n"
                  "1. src/cart.js:12 - code not upper-cased - use code.trim().toUpperCase()\nASK: none", 2)
check("Checker: bold markdown, a FIX list, ASK none",
      v.verdict == "FIX" and v.fix_list == ["src/cart.js:12 - code not upper-cased - use code.trim().toUpperCase()"]
      and not v.question, f"{v.verdict} {v.fix_list} {v.question!r}")
v = checker.parse("R1: DONE - fine\nR2: DONE - fine", 2)
check("Checker: every requirement DONE without a verdict line is PASS", v.verdict == "PASS")
v = checker.parse("R1: DONE - fine\nVERDICT: ASK\nASK: The client asked for kr, should totals show öre?", 1)
check("Checker: ASK with its question", v.verdict == "ASK" and "öre" in v.question)
v = checker.parse("R1: DONE - x\nVERDICT: FIX\nFIX list:\n" + "".join(f"{i}. a.lua:3 - same - same\n" for i in range(1, 300))
                  + "300. b.lua:1 - fine (already correct) - no change needed\n301. c.lua:2 - real - fix it\n", 1)
check("Checker: a runaway FIX list is cut to its different items, 'no change needed' items dropped",
      v.fix_list == ["a.lua:3 - same - same", "c.lua:2 - real - fix it"], str(v.fix_list[:5]))
v = checker.parse("R1: DONE - fine\nR2: DONE - fine\nR5: MISSING - made up\nR10: MISSING - made up\nVERDICT: PASS", 2)
check("Checker: requirement numbers that don't exist are ignored", v.verdict == "PASS" and set(v.requirements) == {1, 2},
      f"{v.verdict} {v.requirements}")
v = checker.parse("R1: DONE - fine\nR2: MISSING - no null\nVERDICT: PASS | FIX | ASK", 2)
check("Checker: the copied template line is not a PASS", v.verdict == "FIX" and v.fix_list == ["R2: no null"],
      f"{v.verdict} {v.fix_list}")
check("Checker: no verdict and requirements missing is no verdict", checker.parse("hmm", 2).verdict == "")

# the code graph section of the Checker and what the Builder gets on a FIX round
_gsec = ("Code outside this step that uses what it changed (from the code graph; it can miss some):\n"
         "- summary (src/cart.js:36) calls shipping\nTests that cover it: none found\n" + checker.GRAPH_NOTE)
v = checker.Verdict("FIX", fix_list=["summary ignores FREESHIP"], by="the model", graph=_gsec)
check("fix_text carries the graph section without the Checker's note",
      v.fix_text().endswith("- summary (src/cart.js:36) calls shipping\nTests that cover it: none found")
      and checker.GRAPH_NOTE not in v.fix_text(), v.fix_text())
check("fix_text: the Builder's own first line opens the graph section",
      "\n\n" + checker.GRAPH_FOR_BUILDER + "\n" + checker.GRAPH_HEADER + "\n- summary" in v.fix_text(), v.fix_text())
check("fix_text: the FIX items come before the graph section", v.fix_text().index("1. summary ignores") < v.fix_text().index("code graph"))
check("fix_text: a graph holding only the note adds nothing",
      checker.Verdict("FIX", fix_list=["x"], by="m", graph=checker.GRAPH_NOTE).fix_text() == "The Checker (m) found:\n1. x")
check("no graph: fix_text unchanged", "code graph" not in checker.Verdict("FIX", fix_list=["x"], by="m").fix_text()
      and checker.Verdict("FIX", fix_list=["x"], by="m").fix_text() == "The Checker (m) found:\n1. x")

# graph_section with a fake graph
_greal = (graph.available, graph.ensure, graph.impact)
_gcalls: list = []
graph.available = lambda s: bool(s.team_graph)
graph.ensure = lambda s, repo, log=None: _gcalls.append("ensure") or True
graph.impact = lambda s, repo, files, log=None: (_gcalls.append(("impact", list(files))) or graph.Impact(
    callers=[(graph.Use(f"src/u{i % 3}.js", f"user{i}", i), "shipping") for i in range(30)],
    tests=[f"test/t{i}.js" for i in range(30)]))
try:
    _gs = Settings()
    _gs.team_graph = True
    for _n in range(3):
        (src / "src" / f"u{_n}.js").write_text("export const x = 1;"+chr(10), encoding="utf-8")
    txt, extra = checker.graph_section(_gs, src, ["src/cart.js", "README.md", "test/x.test.js", "package.json"])
    check("graph_section: only non-test code files go to impact", _gcalls == ["ensure", ("impact", ["src/cart.js"])], str(_gcalls))
    check("graph_section: caps 15 callers and 10 tests, header first, within 2500 characters",
          txt.startswith(checker.GRAPH_HEADER) and txt.count("calls shipping") == 15 and txt.count("test/t") == 10
          and len(txt) <= 2500 and "Tests that cover it: test/t0.js" in txt, txt[:300])
    check("graph_section: extra files are the callers' files, once each, never a changed file",
          sorted(extra) == ["src/u0.js", "src/u1.js", "src/u2.js"], str(extra))
    _gcalls.clear()
    check("graph_section: README and test only -> nothing, and the graph isn't touched",
          checker.graph_section(_gs, src, ["README.md"]) == ("", []) and checker.graph_section(_gs, src, ["test/x.test.js"]) == ("", [])
          and _gcalls == [], str(_gcalls))
    _go = Settings()
    check("graph_section: graph off -> nothing", checker.graph_section(_go, src, ["src/cart.js"]) == ("", []) and _gcalls == [])
    graph.impact = lambda s, repo, files, log=None: graph.Impact(callers=[(graph.Use("src/a.js", "f", 3), "g")], tests=[])
    txt, extra = checker.graph_section(_gs, src, ["src/cart.js"])
    check("graph_section: the context-only note closes the section, within the cap", txt.splitlines()[-1].startswith("Context only:") and len(txt) <= 2500)
    check("graph_section: no tests -> 'none found'", txt.endswith("Tests that cover it: none found\n" + checker.GRAPH_NOTE) and "- f (src/a.js:3) calls g" in txt, txt)
    graph.impact = lambda s, repo, files, log=None: graph.Impact()
    lg3: list[str] = []
    check("graph_section: nothing found -> nothing, one log line",
          checker.graph_section(_gs, src, ["src/cart.js"], log=lg3.append) == ("", [])
          and lg3 == [], str(lg3))
    graph.ensure = lambda s, repo, log=None: False
    check("graph_section: graph not usable -> nothing", checker.graph_section(_gs, src, ["src/cart.js"]) == ("", []))
finally:
    graph.available, graph.ensure, graph.impact = _greal

if graph.executable(s_on) is None:
    print("SKIP  real-tool Checker graph checks: code-review-graph not found")
else:
    def _cgit(*a: str) -> None:
        subprocess.run(["git", "-c", "user.email=t@t", "-c", "user.name=t", *a], cwd=cart, check=True, capture_output=True)
    with (cart / "src" / "money.js").open("a", encoding="utf-8") as fh:
        fh.write("\n// touched\n")
    _cgit("commit", "-qam", "money")
    lg4: list[str] = []
    (cart / "src" / "cart.js").write_text("import { formatSEK } from './money.js';"+chr(10)
                                          + (cart / "src" / "cart.js").read_text(encoding="utf-8")
                                          + chr(10)+"export function firstLabel(x) {"+chr(10)+"  return formatSEK(x);"+chr(10)+"}"+chr(10),
                                          encoding="utf-8")
    _cgit("commit", "-qam", "first caller")
    txt, extra = checker.graph_section(s_on, cart, ["src/money.js"], log=lg4.append)
    check("graph_section (real tool): names cart.js, which uses money.js", "firstLabel (src/cart.js:" in txt and extra == ["src/cart.js"], txt)
    (cart / "src" / "cart.js").write_text((cart / "src" / "cart.js").read_text(encoding="utf-8")
                                          + "\nexport function priceLabel(x) {\n  return formatSEK(x);\n}\n", encoding="utf-8")
    _cgit("commit", "-qam", "new caller")
    txt, extra = checker.graph_section(s_on, cart, ["src/money.js"], log=lg4.append)
    check("graph_section (real tool): a caller added after the graph was built is named (ensure updates)",
          "priceLabel" in txt and "calls formatSEK" in txt, txt)
    check("graph_section (real tool): README and test files -> nothing",
          checker.graph_section(s_on, cart, ["README.md"]) == ("", [])
          and checker.graph_section(s_on, cart, ["test/cart.test.js"]) == ("", []))
    check("graph_section: log line", any(l.startswith("code graph: ") and l.endswith("for the Checker") for l in lg4), str(lg4))

# ---- the loop, with fake models ------------------------------------------------------------------

client = TMP / "client"
(client / "src").mkdir(parents=True)
(client / "test").mkdir()
(client / "package.json").write_text(json.dumps({"name": "c", "version": "1.0.0", "private": True,
                                                 "scripts": {"test": "node --test"}}), encoding="utf-8")
(client / "src" / "sum.js").write_text("exports.sum = (a, b) => a - b;\n", encoding="utf-8")
(client / "test" / "sum.test.js").write_text(
    "const test = require('node:test');\nconst assert = require('node:assert');\nconst { sum } = require('../src/sum');\n"
    "test('adds', () => assert.strictEqual(sum(2, 3), 5));\n", encoding="utf-8")

SCOUT = json.dumps({"requirements": ["sum(a, b) returns a + b", "sum() with no arguments returns 0"],
                    "places": [{"requirement": 1, "file": "src/sum.js", "where": "exports.sum"},
                               {"requirement": 2, "file": "src/sum.js", "where": "exports.sum"}],
                    "files": [{"path": "src/sum.js", "why": "the function"}], "notes": "CommonJS"})
BUILDS = ["=== EDIT: src/sum.js ===\n<<<<<<< SEARCH\n(a, b) => a - b\n=======\n(a, b) => a + b\n>>>>>>> REPLACE\nRUN: test",
          "=== EDIT: src/sum.js ===\n<<<<<<< SEARCH\n(a, b) => a + b\n=======\n(a = 0, b = 0) => a + b\n>>>>>>> REPLACE\nRUN: test"]
CHECKS = ["R1: DONE - src/sum.js:1 adds\nR2: MISSING - sum() gives NaN\nVERDICT: PASS",
          "R1: DONE - src/sum.js:1 adds\nR2: DONE - defaults to 0\nVERDICT: PASS\nFIX list:\n(none)"]
calls: dict[str, list[str]] = {"scout": [], "builder": [], "checker": []}


def fake_ask(s, messages, **kw):
    system, user = messages[0]["content"], messages[-1]["content"]
    role = "scout" if "You are the Scout" in system else "checker" if "You are the Checker" in system else "builder"
    calls[role].append(user)
    text = {"scout": [SCOUT], "builder": BUILDS, "checker": CHECKS}[role][len(calls[role]) - 1]
    return wb_ai.Answer(text, role, "here")


s = Settings()
s.online_mode = "off"
s.team_probes = False   # the probes have their own tests below
real_ask = wb_ai.ask
wb_ai.ask = fake_ask
try:
    job = jobs.create(TMP / "Jobs", "Test", "Sum", str(client))
    card = job.card()
    card.goal, card.steps = "A working sum", [jobs.Step("Make sum add its arguments, and sum() return 0")]
    job.save_card(card)
    gate: list[str] = []
    out = loop.run_job(s, job, ask_fn=lambda t, text, b: (gate.append(t), b[-1])[1])
    check("the Start gate: no click, no work", out.status == "not started" and gate == ["Start this job?"]
          and not any(calls.values()) and jobs.git(job.repo, "log", "--oneline").count("\n") == 0)

    asked: list[str] = []
    out = loop.run_job(s, job, ask_fn=lambda t, text, b: (asked.append(t), b[0] if t == "Start this job?" else b[-1])[1],
                       open_review=lambda j: asked.append("opened"))
finally:
    wb_ai.ask = real_ask

st = out.steps[0] if out.steps else None
check("the job is done: Scout, Builder, Checker FIX, Builder fix round, Checker PASS",
      out.status == "done" and st and st.ok and len(st.verdicts) == 2 and len(st.builds) == 2
      and [len(calls[r]) for r in ("scout", "builder", "checker")] == [1, 2, 2], f"{out.status} {calls.keys()}")
check("the Builder got the Scout's requirements and places", "R2. sum() with no arguments returns 0" in calls["builder"][0]
      and "R1 → src/sum.js: exports.sum" in calls["builder"][0])
check("the fix round got the Checker's list", "R2: sum() gives NaN" in calls["builder"][1], calls["builder"][1][-600:])
check("the Checker got the diff, the changed file with line numbers and its own test run",
      "-exports.sum = (a, b) => a - b;" in calls["checker"][0] and "   1| exports.sum = (a, b) => a + b;"
      in calls["checker"][0] and "test · package.json · OK" in calls["checker"][0], calls["checker"][0][:1500])
check("the second Checker round sees the whole step's diff", "-exports.sum = (a, b) => a - b;" in calls["checker"][1]
      and "+exports.sum = (a = 0, b = 0) => a + b;" in calls["checker"][1])
log = jobs.git(job.repo, "log", "--format=%s")
check("a commit per Builder round", log.splitlines() == ["Builder: fix round 1 for Make sum add its arguments, and sum() return 0",
                                                          "Builder: Make sum add its arguments, and sum() return 0",
                                                          "The client's code as received"], log)
review = Path(out.review).read_text(encoding="utf-8") if out.review else ""
check("review.md: result, requirements as the Checker last saw them, commits",
      "Result: **done**" in review and "R2 DONE: sum() with no arguments returns 0" in review
      and "Builder: fix round 1" in review, review)
check("the Review gate asks before opening VS Code (and didn't, on no)",
      asked == ["Start this job?", "Review the job?"], str(asked))
check("the job card shows the step passed", job.card().steps[0].status == "pass")
check("the Scout's and Checker's answers are kept", len(list((job.folder / "scout").glob("*.md"))) == 1
      and len(list((job.folder / "checker").glob("*.md"))) == 2)

# failing checks are FIX without asking a model
(job.repo / "src" / "sum.js").write_text("exports.sum = (a, b) => a * b;\n", encoding="utf-8")
jobs.git(job.repo, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qam", "break")
wb_ai.ask = lambda *a, **k: (_ for _ in ()).throw(AssertionError("no model should be asked"))
try:
    v = checker.check(s, job, "x", ["r"], jobs.git(job.repo, "rev-parse", "HEAD~1"))
finally:
    wb_ai.ask = real_ask
check("failing checks are FIX by the checks themselves, with the errors for the Builder",
      v.verdict == "FIX" and v.by == "the checks" and "FAILED" in v.fix_text(), v.fix_text())

# only a test the Builder wrote fails: the model decides, and can't PASS
(job.repo / "src" / "sum.js").write_text("exports.sum = (a = 0, b = 0) => a + b;\n", encoding="utf-8")
(job.repo / "test" / "own.test.js").write_text(
    "const test = require('node:test');\nconst assert = require('node:assert');\nconst { sum } = require('../src/sum');\n"
    "test('own', () => assert.strictEqual(sum(1, 1), 3));\n", encoding="utf-8")
jobs.git(job.repo, "-c", "user.name=t", "-c", "user.email=t@t", "add", "-A")
jobs.git(job.repo, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "own test")
seen: list[str] = []
wb_ai.ask = lambda s_, m, **k: (seen.append(m[-1]["content"]),
                                wb_ai.Answer("R1: DONE - fine\nVERDICT: PASS", "checker", "here"))[1]
try:
    v = checker.check(s, job, "x", ["sum adds"], jobs.git(job.repo, "rev-parse", "HEAD~1"))
finally:
    wb_ai.ask = real_ask
check("only the Builder's own test fails: the model is asked which is wrong, and its PASS becomes FIX",
      seen and "Tests the Builder wrote itself fail: test/own.test.js" in seen[0] and v.verdict == "FIX"
      and "test/own.test.js fails" in v.fix_list[0], f"{v.verdict} {v.fix_list}")

# a step that changed nothing: the Checker is shown the code the Builder points at
seen.clear()
wb_ai.ask = lambda s_, m, **k: (seen.append(m[-1]["content"]), wb_ai.Answer("R1: DONE - x\nVERDICT: PASS", "c", "h"))[1]
try:
    head = jobs.git(job.repo, "rev-parse", "HEAD")
    v = checker.check(s, job, "sum adds", ["sum adds"], head, already_done="src/sum.js:1 adds already",
                      context_files=["test/sum.test.js"])
finally:
    wb_ai.ask = real_ask
check("with no changes, the Checker gets the files the Builder names and the Scout's, and is told why",
      seen and "already does it (src/sum.js:1 adds already)" in seen[0] and "--- src/sum.js ---" in seen[0]
      and "--- test/sum.test.js ---" in seen[0], seen[0][-900:] if seen else "")

# step attempts: a failed attempt is undone and the step starts again; a later pass counts
retry_job = jobs.create(TMP / "Jobs", "Test", "Retry", str(client))
script = {"scout": [SCOUT, SCOUT], "builder": [
    "=== EDIT: src/sum.js ===\n<<<<<<< SEARCH\n(a, b) => a - b\n=======\n(a, b) => a * b\n>>>>>>> REPLACE\n"
    "=== FILE: src/junk.js ===\n```js\nexports.junk = 1;\n```\nRUN: test",
    "=== EDIT: src/sum.js ===\n<<<<<<< SEARCH\n(a, b) => a - b\n=======\n(a = 0, b = 0) => a + b\n>>>>>>> REPLACE\nRUN: test"],
    "checker": ["R1: DONE - adds\nR2: DONE - 0\nVERDICT: PASS"]}


def fake_retry(s_, messages, **kw):
    system = messages[0]["content"]
    role = "scout" if "You are the Scout" in system else "checker" if "You are the Checker" in system else "builder"
    return wb_ai.Answer(script[role].pop(0), role, "here")


wb_ai.ask = fake_retry
try:
    r = loop.run_step(s, retry_job, "Make sum add", max_tries=1, attempts=2)
finally:
    wb_ai.ask = real_ask
check("a step that fails its first attempt starts again from where it began, and passes on the second",
      r.ok and not (retry_job.repo / "src" / "junk.js").exists() and "a = 0, b = 0" in
      (retry_job.repo / "src" / "sum.js").read_text(encoding="utf-8")
      and "Step attempt 1 of 2 didn't pass" in retry_job.log_path.read_text(encoding="utf-8"), f"{r.status} {r.message}")

# ---- Checker probes -----------------------------------------------------------------------------

from team import probes, runner  # noqa: E402

check("probes are placed next to the client's tests, named so their runner finds them",
      probes.place(["src/a.js", "test/cart.test.js"]) == ("test/cart.test.js", "test/checker-probe.test.js")
      and probes.place(["JunkSeller.lua", "tests/run.lua", "tests/wow.lua", "tests/sell_test.lua"])
      == ("tests/sell_test.lua", "tests/checker_probe_test.lua")
      and probes.place(["Api/Program.cs", "Api.Tests/ListTests.cs"]) == ("Api.Tests/ListTests.cs", "Api.Tests/CheckerProbeTests.cs")
      and probes.place(["src/a.js"]) is None)
lua_out = runner.Result("test", "x", "luajit", False, 1, 0.1,
                        "ok - R1 empty slots\nnot ok - R2 keep toggles\n    tests/x.lua:5: expected 'Keeping 1'\n"
                        "ok - R3 summary\nnot ok - R3 summary without silver\n    expected '2g 3c'\nok - grey items sold")
node_out = runner.Result("test", "x", "npm", False, 1, 0.1, "✔ R1 rounds (1ms)\n✖ R4 FREESHIP makes shipping 0 (2ms)\n"
                         "  AssertionError: 49 !== 0\n✔ adds")
net_out = runner.Result("test", "x", "dotnet", False, 1, 0.1,
                        "  Passed TodoApi.Tests.CheckerProbeTests.R1_Get_returns_200 [3 ms]\n"
                        "  Failed TodoApi.Tests.CheckerProbeTests.R2_Delete_removes [4 ms]\n  Error Message:\n   Expected 404")
check("probe results are read per requirement from lua, node and dotnet output (one failing case fails it)",
      probes.outcomes([lua_out])[:2] == ([1], [2, 3]) and probes.outcomes([node_out])[:2] == ([1], [4])
      and probes.outcomes([net_out])[:2] == ([1], [2]) and "expected 'Keeping 1'" in probes.outcomes([lua_out])[2])

PROBE = ("```js\nconst test = require('node:test');\nconst assert = require('node:assert');\n"
         "const { sum } = require('../src/sum');\ntest('R1 adds', () => assert.strictEqual(sum(2, 3), 5));\n"
         "test('R2 no arguments gives 0', () => assert.strictEqual(sum(), 1));\n```")
asked_probe: list[str] = []
answers_c = ["R1: DONE - fine\nR2: DONE - defaults\nVERDICT: PASS",
             "R1: DONE - fine\nR2: DONE - defaults\nP2: PROBE-WRONG - sum() is 0, the probe expects 1\nVERDICT: PASS",
             "R1: DONE - fine\nR2: DONE - defaults\nVERDICT: PASS"]


def fake_probe(s_, m, **k):
    system, user = m[0]["content"], m[-1]["content"]
    if "test writer" in system:
        asked_probe.append(user)
        return wb_ai.Answer(PROBE, "probe", "here")
    return wb_ai.Answer(answers_c.pop(0), "checker", "here")


jobs.git(job.repo, "rm", "-q", "test/own.test.js")
(job.repo / "src" / "sum.js").write_text("exports.sum = (a = 0, b = 0) => a + b;\n", encoding="utf-8")
jobs.git(job.repo, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qam", "fixed")
sp = Settings()
sp.online_mode = "off"
sp.team_probes = True   # off by default since Day 5b; these tests switch them on
state: dict = {}
wb_ai.ask = fake_probe
try:
    v1 = checker.check(sp, job, "sum adds", ["sum adds", "sum() is 0"], jobs.git(job.repo, "rev-parse", "HEAD~1"),
                       probe_state=state)
    v2 = checker.check(sp, job, "sum adds", ["sum adds", "sum() is 0"], jobs.git(job.repo, "rev-parse", "HEAD~1"),
                       probe_state=state, round_no=2)
    v3 = checker.check(sp, job, "sum adds", ["sum adds", "sum() is 0"], jobs.git(job.repo, "rev-parse", "HEAD~1"),
                       probe_state=state, round_no=3)
finally:
    wb_ai.ask = real_ask
check("the probe writer got the requirements and the client's example test, not the Builder's code",
      len(asked_probe) == 1 and "R2. sum() is 0" in asked_probe[0] and "test/sum.test.js" in asked_probe[0]
      and "a = 0, b = 0" not in asked_probe[0], asked_probe[0][:600] if asked_probe else "")
check("a failing probe the Checker didn't explain turns its PASS into FIX, with the probe for the Builder",
      v1.verdict == "FIX" and any(f.startswith("R2 (sum() is 0)") for f in v1.fix_list)
      and "R2 no arguments gives 0" in v1.fix_text(), f"{v1.verdict} {v1.fix_list}")
check("the probe is never left in the repository; a copy is kept", not (job.repo / "test" / "checker-probe.test.js").exists()
      and (job.folder / "checker" / "probe-round-1.js").exists()
      and jobs.git(job.repo, "status", "--porcelain") == "")
check("PROBE-WRONG is accepted, and the same probe isn't held against the code again",
      v2.verdict == "PASS" and v3.verdict == "PASS" and state.get("wrong") == {2} and len(asked_probe) == 1,
      f"{v2.verdict} {v3.verdict} {state.get('wrong')}")

# check() puts the graph section after the diff, adds its files to the reference, and keeps it on the Verdict
(job.repo / "src" / "user.js").write_text("const { sum } = require('./sum');\nexports.total = (l) => sum(...l);\n", encoding="utf-8")
(job.repo / "src" / "sum.js").write_text("exports.sum = (a = 0, b = 0) => a + b; // graph test\n", encoding="utf-8")
jobs.git(job.repo, "-c", "user.name=t", "-c", "user.email=t@t", "add", "-A")
jobs.git(job.repo, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "graph step")
_greal = (graph.available, graph.ensure, graph.impact)
graph.available = lambda s_: True
graph.ensure = lambda s_, repo, log=None: True
graph.impact = lambda s_, repo, files, log=None: graph.Impact(callers=[(graph.Use("src/user.js", "total", 2), "sum")], tests=[])
sg = Settings()
sg.team_graph = True
sg.team_probes = False
seen_g: list[str] = []
wb_ai.ask = lambda s_, m, **k: (seen_g.append(m[-1]["content"]),
                                wb_ai.Answer("R1: MISSING - x\nVERDICT: FIX\nFIX list:\n1. src/sum.js:1 - y", "checker", "here"))[1]
try:
    vg = checker.check(sg, job, "x", ["sum adds"], jobs.git(job.repo, "rev-parse", "HEAD~1"))
    sg.team_graph = False
    graph.available = _greal[0]
    vo = checker.check(sg, job, "x", ["sum adds"], jobs.git(job.repo, "rev-parse", "HEAD~1"))
finally:
    wb_ai.ask = real_ask
    graph.available, graph.ensure, graph.impact = _greal
_p = seen_g[0] if seen_g else ""
check("check(): the graph section comes after the diff, the caller's file is read whole, the Verdict carries it",
      "- total (src/user.js:2) calls sum" in _p and _p.index("```\n\n" + checker.GRAPH_HEADER) < _p.index("- total (src/user.js")
      and "--- src/user.js ---" in _p and vg.graph.endswith("Tests that cover it: none found\n" + checker.GRAPH_NOTE)
      and checker.GRAPH_NOTE in _p
      and vg.fix_text().endswith(checker.GRAPH_FOR_BUILDER + "\n" + vg.graph[:-len("\n" + checker.GRAPH_NOTE)])
      and checker.GRAPH_NOTE not in vg.fix_text(), _p[-800:])
check("check(): graph off -> no section in the prompt, nothing on the Verdict",
      len(seen_g) == 2 and "code graph" not in seen_g[1] and vo.graph == "" and "code graph" not in vo.fix_text())

# a big repository: graph files get only the budget the step's own reference files leave
(job.repo / "src" / "named.js").write_text("".join(f"// named helper line {n:04d} padding padding\n" for n in range(400)), encoding="utf-8")
(job.repo / "src" / "a_caller.js").write_text("".join(f"// caller line {n:04d} padding padding padding\n" for n in range(400)), encoding="utf-8")
(job.repo / "src" / "z_small.js").write_text("const { sum } = require('./sum');\nexports.z = () => sum(1, 2);\n", encoding="utf-8")
jobs.git(job.repo, "-c", "user.name=t", "-c", "user.email=t@t", "add", "-A")
jobs.git(job.repo, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "big repo files")
(job.repo / "src" / "sum.js").write_text("exports.sum = (a = 0, b = 0) => a + b; // big repo step\n", encoding="utf-8")
jobs.git(job.repo, "-c", "user.name=t", "-c", "user.email=t@t", "add", "-A")
jobs.git(job.repo, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "big repo step")
graph.available = lambda s_: True
graph.ensure = lambda s_, repo, log=None: True
graph.impact = lambda s_, repo, files, log=None: graph.Impact(callers=[(graph.Use("src/a_caller.js", "bigcaller", 1), "sum"),
                                                                        (graph.Use("src/z_small.js", "z", 2), "sum")], tests=[])
seen_b: list[str] = []
wb_ai.ask = lambda s_, m, **k: (seen_b.append(m[-1]["content"]),
                                wb_ai.Answer("R1: DONE - ok\nVERDICT: PASS", "checker", "here"))[1]
try:
    big_head = jobs.git(job.repo, "rev-parse", "HEAD~1")
    from team import builder as _bld
    _size = sum((job.repo / f).stat().st_size for f in _bld.repo_files(job.repo))
    checker.check(sg, job, "change src/named.js too", ["sum adds"], big_head)
    sg.team_graph = False
    graph.available = _greal[0]
    checker.check(sg, job, "change src/named.js too", ["sum adds"], big_head)
finally:
    wb_ai.ask = real_ask
    graph.available, graph.ensure, graph.impact = _greal
    sg.team_graph = True
_b = seen_b[0] if seen_b else ""
check("big repo: the fixture really is above the small-repository limit", _size > _bld.SMALL_REPO, str(_size))
check("big repo: a file the step names stays, a graph file that fits joins, one that doesn't fit is left out",
      "--- src/named.js ---" in _b and "--- src/z_small.js ---" in _b and "--- src/a_caller.js (left out: too long) ---" in _b,
      "\n".join(l for l in _b.splitlines() if l.startswith("---")))
check("big repo: without the graph the same step shows the named file and no caller files",
      "--- src/named.js ---" in seen_b[1] and "src/z_small.js" not in seen_b[1] and "src/a_caller.js" not in seen_b[1])

# the graph section failing can't fail the check
graph.available = lambda s_: True
graph.ensure = lambda s_, repo, log=None: (_ for _ in ()).throw(RuntimeError("boom"))
wb_ai.ask = lambda s_, m, **k: wb_ai.Answer("R1: DONE - ok\nVERDICT: PASS", "checker", "here")
try:
    vb = checker.check(sg, job, "x", ["sum adds"], big_head)
finally:
    wb_ai.ask = real_ask
    graph.available, graph.ensure, graph.impact = _greal
check("graph_section raising: the check goes on without a section", vb.verdict == "PASS" and vb.graph == "", f"{vb.verdict} {vb.graph!r}")

# the Scout's graph section failing can't fail the Scout: the pack stays as the model gave it
_real_add = scout.add_uses
lg_s: list[str] = []
scout.add_uses = lambda *a, **k: (_ for _ in ()).throw(RuntimeError("graph boom"))
wb_ai.ask = lambda s_, m, **k: wb_ai.Answer(SCOUT, "scout", "here")
try:
    ps = scout.scout(s, client, "Make sum add", ["src/sum.js", "test/sum.test.js"], set(), log=lg_s.append)
finally:
    wb_ai.ask = real_ask
    scout.add_uses = _real_add
check("Scout: add_uses raising -> the pack is kept, one 'code graph:' line",
      ps.ok and ps.uses == [] and lg_s == ["code graph: the Scout's section failed (graph boom)"], f"{ps.ok} {lg_s}")

# an Ollama error in a team model call is an empty answer, logged; the callers' own retry paths take over
import ollama  # noqa: E402
_err = ollama.ResponseError("prediction aborted, token repeat limit reached", 500)
lg_o: list[str] = []
wb_ai.ask = lambda s_, m, **k: (_ for _ in ()).throw(_err)
try:
    ao = llm.ask(s, "checker", "sys", "user", log=lg_o.append)
finally:
    wb_ai.ask = real_ask
check("llm.ask: Ollama ResponseError -> empty Answer, logged with the error text",
      isinstance(ao, wb_ai.Answer) and ao.text == "" and len(lg_o) == 1
      and "token repeat limit reached" in lg_o[0] and lg_o[0].startswith("checker:"), f"{ao!r} {lg_o}")

seq: list = []


def flaky(answers):
    def f(s_, m, **k):
        seq.append(1)
        a = answers[len(seq) - 1]
        if isinstance(a, Exception):
            raise a
        return wb_ai.Answer(a, "m", "here")
    return f


seq.clear()
lg_o = []
wb_ai.ask = flaky([_err, SCOUT])
try:
    po = scout.scout(s, client, "Make sum add", ["src/sum.js", "test/sum.test.js"], set(), log=lg_o.append)
finally:
    wb_ai.ask = real_ask
check("Scout: an Ollama error on the first try -> the retry answers", po.ok and len(seq) == 2
      and any("token repeat limit" in x for x in lg_o), f"{po.ok} {len(seq)} {lg_o}")

sg.team_graph = False
seq.clear()
wb_ai.ask = flaky([_err, "R1: DONE - ok\nVERDICT: PASS"])
try:
    vc = checker.check(sg, job, "x", ["sum adds"], big_head)
finally:
    wb_ai.ask = real_ask
check("Checker: an Ollama error on the first try -> the second try's verdict", vc.verdict == "PASS" and len(seq) == 2,
      f"{vc.verdict} {len(seq)}")
seq.clear()
wb_ai.ask = flaky([_err, _err])
try:
    vc2 = checker.check(sg, job, "x", ["sum adds"], big_head)
finally:
    wb_ai.ask = real_ask
check("Checker: Ollama errors on both tries -> ASK, the job goes on", vc2.verdict == "ASK" and len(seq) == 2
      and "Ollama: prediction aborted" in job.log_path.read_text(encoding="utf-8"), vc2.verdict)
sg.team_graph = True

ref = TMP / "ref"
(ref / "src" / "Controllers").mkdir(parents=True)
(ref / "src" / "Program.cs").write_text("var app = builder.Build();\n", encoding="utf-8")
(ref / "src" / "Controllers" / "AuthController.cs").write_text('[EnableRateLimiting("login")]\n', encoding="utf-8")
(ref / "README.md").write_text("# r\n", encoding="utf-8")
check("the Checker also reads the unchanged files of a small repository (not READMEs)",
      checker.reference_files(ref, ["src/Program.cs"], "apply the limiter") == ["src/Controllers/AuthController.cs"],
      str(checker.reference_files(ref, ["src/Program.cs"], "apply the limiter")))
(ref / "src" / "Big.cs").write_text("x" * 40000, encoding="utf-8")
check("in a big repository only the unchanged files the step names",
      checker.reference_files(ref, ["src/Program.cs"], "change AuthController") == ["src/Controllers/AuthController.cs"]
      and checker.reference_files(ref, ["src/Program.cs"], "apply the limiter") == [])

shutil.rmtree(TMP, ignore_errors=True)
if failures:
    print("\n" + "\n".join(failures))
    sys.exit(1)
print("\nAll loop tests passed.")
