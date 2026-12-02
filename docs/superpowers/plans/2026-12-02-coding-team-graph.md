# Coding team code graph (part A) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Give the coding team's Scout, Checker and (on FIX rounds) Builder "who calls this, which tests cover it" from code-review-graph, and measure on ten golden jobs (two new, bigger ones) whether it gets more jobs right.

**Architecture:** One new module `app/team/graph.py` wraps the `code-review-graph` command line (subprocess, JSON out, never raises). `scout.py` and `checker.py` call it and add a text section to their user messages; `Verdict.fix_text()` carries the Checker's section to the Builder. `bakeoff.py` gets `--graph on|off` and a false-FIX count. Two new golden jobs above `builder.SMALL_REPO`.

**Tech Stack:** Python 3.12 (Workbench venv), code-review-graph 2.4.0 CLI at `%USERPROFILE%\.local\bin\code-review-graph.exe`, git, node, luajit, dotnet 8.

**Spec:** `docs/superpowers/specs/2026-12-02-coding-team-graph-design.md` (commit c470999). Read it first.

## Global Constraints

- The graph only ever adds context. A missing executable, timeout, non-zero exit or unreadable JSON gives an empty result plus one `job-log.md` line starting `code graph:`; nothing raises into the team.
- Time limits: build 120 s, update 60 s, each query/impact 20 s.
- Caps: at most 15 callers and 10 tests per function; each prompt section at most 2,500 characters.
- Paths shown to models are repo-relative with forward slashes.
- `.code-review-graph/` is added once to the job repo's `.git/info/exclude`; graph data is never committed.
- Subprocesses: `runner.clean_env()`, no shell, `cwd=repo`, `CREATE_NO_WINDOW` on Windows (as `bakeoff.unload` does).
- New sections go only into user messages. No change to `prompts/*.md`.
- Settings: `team_graph: bool = False`, `team_graph_cmd: str = ""` (empty = `%USERPROFILE%\.local\bin\code-review-graph.exe`).
- Tests are plain scripts in `app/` in the style of `app/test_loop.py` (`failures` list, `check(name, ok, detail)`, exit 1 on failure), run with `.venv\Scripts\python.exe app\<file>.py`. No models, no network.
- Commit only the files a task names: the repo has unrelated uncommitted work (movie studio). End messages with `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`.

## Review Focus

- A function name defined in several files (`init`, `OnEvent`, `Get`): `callers`/`tests_for` must query by `file::name`, not the bare name, so another file's function isn't reported. Test in Task 1.
- A repo path with spaces (`D:\AI Workshop\...`, the real jobs folder): commands get it as one argument and returned paths still relativise. Test in Task 1 (temp dir name with a space).
- The graph built before the Builder's commit and queried after (stale data): the Checker must `ensure()` (update) before `impact`. Test in Task 3.
- A step that changes only test files or only non-code files (`.md`, `.json`): `impact` gives nothing and the Checker prompt is unchanged. Test in Task 3.
- `team_graph` on but the executable missing on another PC (the hub syncs settings, not tools): one log line per job, not per call, and the job runs as before. Test in Task 1.

---

### Task 1: `team/graph.py` and the settings

**Files:**
- Create: `app/team/graph.py`
- Modify: `app/wb_settings.py` (after `team_checker_model`, ~line 65)
- Test: `app/test_graph.py`

**Interfaces:**
- Produces:
  - `@dataclass(frozen=True) class Use: file: str; name: str; line: int` — `str(use)` = `"name (file:line)"`
  - `@dataclass class Impact: callers: list[tuple[Use, str]]` (caller, name of the changed function it calls) `; tests: list[str]` (repo-relative test files)
  - `def executable(s: Settings) -> Path | None`
  - `def available(s: Settings) -> bool` — `s.team_graph` and `executable(s)` exists
  - `def ensure(s: Settings, repo: Path, log: Callable[[str], None] | None = None) -> bool` — writes the exclude line once, then `build -q` when `<repo>/.code-review-graph` is missing, else `update`; True when the graph is usable
  - `def callers(s, repo, file: str, name: str, log=None) -> list[Use]`
  - `def tests_for(s, repo, file: str, name: str, log=None) -> list[str]`
  - `def impact(s, repo, files: list[str], log=None) -> Impact`
  - Settings fields `team_graph`, `team_graph_cmd` (see Global Constraints)
- Commands: `query callers_of "<abs file>::<name>" --repo <repo>`, `query tests_for ...`, `impact --files <f>... --detail-level standard --repo <repo>`. Parse `results[*].file_path/name/line_start` (query); for `impact`, read its JSON and keep functions outside `files` that call into them, plus test files (`is_test`).
- `log` is called at most once per (repo, reason) per process for "not available"; other failures once per call.

- [ ] **Step 1: Write the failing tests** in `app/test_graph.py`. Fixture: copy `05-eval/golden-jobs/web-02-shop-cart/start` into `TMP / "repo with space"`, `git init`, commit. Settings `s = Settings(); s.team_graph = True`.

```python
check("ensure builds", graph.ensure(s, repo))
check("exclude line once", (repo/".git/info/exclude").read_text().count(".code-review-graph/") == 1
      and graph.ensure(s, repo) and (repo/".git/info/exclude").read_text().count(".code-review-graph/") == 1)
c = graph.callers(s, repo, "src/cart.js", "shipping")
check("callers of shipping = summary, relative", [(u.file, u.name) for u in c] == [("src/cart.js", "summary")])
check("Use str", str(c[0]) == "summary (src/cart.js:36)")
check("name in another file not matched", graph.callers(s, repo, "src/money.js", "shipping") == [])
im = graph.impact(s, repo, ["src/money.js"])
check("impact: callers outside the changed files", any(u.file == "src/cart.js" for u, _ in im.callers))
off = Settings(); off.team_graph = False
check("off: nothing", graph.callers(off, repo, "src/cart.js", "shipping") == [] and not graph.available(off))
logs = []
bad = Settings(); bad.team_graph, bad.team_graph_cmd = True, str(TMP / "nope.exe")
graph.callers(bad, repo, "src/cart.js", "shipping", log=logs.append); graph.impact(bad, repo, ["src/cart.js"], log=logs.append)
check("missing exe: one log line, starts 'code graph:'", len(logs) == 1 and logs[0].startswith("code graph:"))
```

  Also: a fake executable (a `.cmd` that prints `not json` / sleeps past a patched timeout of 1 s) gives `[]`/`Impact([], [])` and a `code graph:` log line. Skip the real-tool tests with a printed `SKIP` when `executable(s)` is None.

- [ ] **Step 2: Run to see it fail**: `.venv\Scripts\python.exe app\test_graph.py` → ImportError for `team.graph`.
- [ ] **Step 3: Add the settings fields and write `graph.py`** with the interfaces above. Relativise with `Path(p).resolve().relative_to(repo.resolve()).as_posix()`; drop results outside the repo.
- [ ] **Step 4: Run** `app\test_graph.py` → all PASS; also `app\test_loop.py`, `app\test_team.py` → still pass.
- [ ] **Step 5: Commit** `app/team/graph.py app/test_graph.py app/wb_settings.py` — "Coding team: code graph module (off by default)".

### Task 2: Scout section

**Files:**
- Modify: `app/team/scout.py` (`ContextPack`, `scout()`), `app/team/loop.py:85` (pass `log`)
- Test: `app/test_loop.py` (new checks near the existing `scout.parse` ones)

**Interfaces:**
- Consumes: `graph.ensure`, `graph.callers`, `graph.tests_for`, `graph.Use`
- Produces: `ContextPack.uses: list[str]` (default empty); `scout(..., log: Callable[[str], None] | None = None)`; `def add_uses(s: Settings, pack: ContextPack, repo: Path, log=None) -> None`

- [ ] **Step 1: Write the failing checks**:

```python
p = scout.ContextPack(requirements=["FREESHIP makes shipping 0"], files=["src/cart.js"],
                      places=[{"requirement": 1, "file": "src/cart.js", "where": "shipping (line 30)"}])
p.uses = ["src/cart.js shipping (line 30): called by summary (src/cart.js:36); tests: none found"]
t = p.for_prompt()
check("for_prompt: uses section", "Code that uses these functions (from the code graph; it can miss some):" in t
      and "called by summary (src/cart.js:36)" in t)
check("for_prompt: no section when empty", "code graph" not in scout.ContextPack(requirements=["x"], files=["a"]).for_prompt())
```

  Plus, when the real tool exists: `scout.add_uses(s_on, pack, repo)` on the cart fixture fills `pack.uses` with the line above and leaves `pack.files` unchanged.

- [ ] **Step 2: Run** `app\test_loop.py` → the new checks FAIL.
- [ ] **Step 3: Implement.** `add_uses`: when `graph.available(s)` and `graph.ensure(...)`, for each place whose `where` starts with an identifier that `symbols(repo, file)` defines, one line `"<file> <name> (line N): called by <a>, <b>; tests: <t1>, <t2>|none found"`; caps from Global Constraints; section capped at 2,500 characters. `scout()` calls it after `link_named` and logs `code graph: <n> callers, <m> tests for the Scout` (the Checker logs the same for its section). `for_prompt()` adds the section after "Where each one happens". `loop.py` passes `log=lambda t: job.log(t)`.
- [ ] **Step 4: Run** `app\test_loop.py`, `app\test_graph.py` → PASS.
- [ ] **Step 5: Commit** `app/team/scout.py app/team/loop.py app/test_loop.py` — "Coding team: Scout shows callers and tests from the code graph".

### Task 3: Checker section, reference files, and the Builder's FIX round

**Files:**
- Modify: `app/team/checker.py` (`Verdict`, `check()`), `app/test_loop.py`

**Interfaces:**
- Consumes: `graph.ensure`, `graph.impact`, `graph.Impact`
- Produces: `def graph_section(s: Settings, repo: Path, files: list[str], log=None) -> tuple[str, list[str]]` (prompt text, extra reference files); `Verdict.graph: str = ""`, appended by `fix_text()` after the FIX items

- [ ] **Step 1: Write the failing checks**:

```python
v = checker.Verdict("FIX", fix_list=["summary ignores FREESHIP"], by="the model",
                    graph="Code outside this step that uses what it changed (from the code graph; it can miss some):\n- summary (src/cart.js:36) calls shipping")
check("fix_text carries the graph section", v.fix_text().endswith("- summary (src/cart.js:36) calls shipping"))
check("no graph: fix_text unchanged", "code graph" not in checker.Verdict("FIX", fix_list=["x"], by="m").fix_text())
```

  With the real tool on the cart fixture: commit a change to `src/money.js` only, then `checker.graph_section(s_on, repo, ["src/money.js"])` returns text containing `src/cart.js` and `"src/cart.js"` in its file list; after a second commit that adds a new caller in `src/cart.js`, the section names it (stale-graph check: `ensure` updates). `graph_section(s_on, repo, ["README.md"])` and `(s_on, repo, ["test/cart.test.js"])` return `("", [])`.

- [ ] **Step 2: Run** → FAIL.
- [ ] **Step 3: Implement.** Section text:

```
Code outside this step that uses what it changed (from the code graph; it can miss some):
- <caller> calls <changed name>
Tests that cover it: <files>|none found
```

  In `check()`, after `files` is known and only when the diff is non-empty: call `graph_section`, put the text after the diff block, add its files to `reference` (no duplicates, never files in `files`), and set `v.graph` on the returned Verdict. Only non-test code files count as changed for `impact`.
- [ ] **Step 4: Run** `app\test_loop.py`, `app\test_graph.py` → PASS.
- [ ] **Step 5: Commit** `app/team/checker.py app/test_loop.py` — "Coding team: Checker sees what uses the changed code; Builder gets it on FIX rounds".

### Task 4: Bake-off switches and counts

**Files:**
- Modify: `05-eval/golden-jobs/bakeoff.py`

**Interfaces:**
- Produces: `--graph {on,off}` (default: the setting); per try `"false_fix": bool` = step status `"fix"` and hidden checks passed; `results.md` gets columns `False FIX` and `Graph`.

- [ ] **Step 1:** Add the argument; set `s.team_graph = args.graph == "on"` when given; record `false_fix` in each try dict; add the two columns (count of runs with any `false_fix`, and `on`/`off`).
- [ ] **Step 2: Verify** with a dry parse: `.venv\Scripts\python.exe 05-eval\golden-jobs\bakeoff.py --help` lists `--graph`; run `--pipeline team --models qwen3-coder:30b --jobs web-01-todo-api --graph on` once and check `results.md` has the two columns and `job-log.md` of the run has a Scout line with callers or a `code graph:` line.
- [ ] **Step 3: Commit** `05-eval/golden-jobs/bakeoff.py` — "Bake-off: --graph and false FIX count".

### Task 5: Golden job `web-03-wowcharacters-<task>`

**Files:**
- Create: `05-eval/golden-jobs/web-03-wowcharacters-<task>/{job.json,task.md,start/,hidden/}`

**Interfaces:**
- Consumes: the job layout of `web-02-shop-cart` (`"pack": "web"`, `check` command, `timeout`).

- [ ] **Step 1: Copy** `E:\ProjectsCoding\WowCharacters` at its current `HEAD` (`git archive`) into `start/`, then remove `data/`, any `.env*`, `bin/`, `obj/`, `wwwroot/recipes/`, `deploy.ps1`, publish output. Check: `start/` holds no token, key or password (`git grep -i -E "secret|token|password|apikey"` shows only code that reads env vars); source size above 30,000 characters (measure as `builder.SMALL_REPO` does).
- [ ] **Step 2: Write `task.md`** in the style of `lua-01-junk-seller/task.md`: one change to a function that is called from another file (C# service used by an endpoint, or a JS helper used by a page script), described as a client would, under an hour for a careful developer, no Blizzard API, network or secrets needed. Pick it so that changing only the named function and not its caller is a realistic way to fail.
- [ ] **Step 3: Write `hidden/`** checks that run offline: either an xUnit test project (`check`: `["dotnet", "test", "--nologo"]`; packages must already be in the local NuGet cache — verify with `dotnet test --no-restore` after one offline restore) or `node --test` on a JS module. They test the function directly and through its caller. `timeout` ≤ 300.
- [ ] **Step 4: Verify both ways**: hidden checks FAIL on `start/` as is; they PASS on a hand-made correct solution (kept outside the repo, in the scratchpad). Show Claude (the reviewer) `task.md`, the hidden tests and both results before committing.
- [ ] **Step 5: Commit** the job folder — "Golden job web-03: bigger repo (WowCharacters)".

### Task 6: Golden job `lua-03-favoriteitems-<task>`

**Files:**
- Create: `05-eval/golden-jobs/lua-03-favoriteitems-<task>/{job.json,task.md,start/,hidden/}`

**Interfaces:**
- Consumes: `lua-01-junk-seller` layout (`"pack": "lua"`, `check: ["luajit", "tests/run.lua"]`), its headless WoW stand-in (`tests/wow.lua`).

- [ ] **Steps 1-5:** as Task 5, with `E:\ProjectsCoding\FavoriteItems` (without `.git`, screenshots, packaging output), the WoW stand-in extended only with what FavoriteItems calls, source above 30,000 characters, a change to a function called from another `.lua` file, hidden checks in `tests/`. `start/` must pass the lua pack's `check.lua` clean. Commit — "Golden job lua-03: bigger repo (FavoriteItems)".

### Task 7: Measure and decide

**Files:**
- Modify: `app/wb_settings.py` (default of `team_graph`, only if it wins), `docs/coding-team-blueprint.md` (new "Code graph" section), `E:\homelab\CLAUDE.md` (one sentence in the AI learning projects entry)

- [ ] **Step 1: Run both arms** in the background, same models as today (Builder = the Code expert, Scout/Checker from Settings), all ten jobs, from a normal terminal:
  `.venv\Scripts\python.exe 05-eval\golden-jobs\bakeoff.py --pipeline team --models qwen3-coder:30b --repeat 3 --graph off` then the same with `--graph on`. (About 3-4 hours each; run them one after the other, never at the same time: one GPU.)
- [ ] **Step 2: Compare** correct runs, false FIX stops and minutes, all ten and the two bigger jobs separately. Rule from the spec: on only if correct runs +2 or more, false FIX stops not up, time within about 20 %.
- [ ] **Step 3: Real-world check** (only if on): DropShipV1 phase 2a once with the graph on, like the earlier chain runs, on a copy of `ai/phase-5`; Claude reviews the result.
- [ ] **Step 4: Write it down**: numbers and the decision in the blueprint; set the default; one sentence in `E:\homelab\CLAUDE.md`. Commit the AiProjects files — "Code graph: bake-off results and default".

---

Part B (Serena for the Builder) gets its own short design after Task 7, from the failures left.
