# Coding team: code graph (A), then language servers (B)

Date: 2026-12-02. Status: approved by Bjarne 2026-12-02. Reviewed by a builder check the same day; its questions are answered below.

## Intent

The local coding team (`app/team/`: Lead, Scout, Builder, Checker on Ollama) says "done" and is right only
about 55-59 % of the time. Day 6 found the bottleneck: the Checker passes plausible code that misses an edge
case or a place that should have changed, and the Scout often doesn't place a requirement in the function
whose result it changes (`link_named` in `scout.py` exists because of that). Bjarne wants **a better coding
team**: more jobs right. Speed and token counts matter only as far as they don't get worse.

Two tools installed for Claude Code on 2026-12-02 do the missing piece, "who uses this code":
**code-review-graph** (call graph, tests per function, blast radius of a change) and **Serena** (language
servers: references, diagnostics). The plan is A first, measured, then B.

## Goals

- A: the Scout and the Checker see which code calls the functions a step touches, and which tests cover them.
- A: the bake-off scores more correct jobs than without it, with the same models.
- B (later, own design): the Builder gets references and compiler diagnostics from real language servers
  before it changes a signature or hands a step over.

## Non-goals

- No change to models, prompts' rules, the Lead, the runner's command output (it already keeps only error
  lines and code frames: RTK's job is done there) or the AI activity window (usage monitoring exists).
- No caveman/terse style in prompts: it makes answers shorter, not more correct.
- No online services. Everything stays local.

## Anti-goals (a failure even if it "works")

- The graph tool missing, slow or crashing stops or fails a job. It must only ever add context.
- More false FIX stops on correct code (what killed Checker probes on Day 5b).
- Jobs much slower: more than about 20 % longer in the bake-off.
- Graph data committed into job repos or client branches.

## Constraints and facts found

- code-review-graph 2.4.0 is a uv tool outside the Workbench venv: `C:\Users\bjarn\.local\bin\code-review-graph.exe`
  (Python 3.13 in `~\.uv`). Call it as a subprocess, never import it.
- CLI used: `build -q`, `update`, `query <pattern> <target>` (`callers_of`, `tests_for`, ...) and
  `impact --files ... --detail-level standard`; all answer JSON. Data goes in `<repo>\.code-review-graph\`.
- Tested on copies of the golden jobs: web (JS), lua, android (Java/Kotlin) and tizen (HTML/JS) all parse.
- Its answers are incomplete: on the cart job `callers_of shipping` found `summary`, but `tests_for shipping`
  found nothing although `test/cart.test.js` tests it (JS callbacks land on REFERENCES, not CALLS; it says so
  in its `confidence` field). So graph context is a hint next to the existing repo map, never a replacement.
- Paths in its JSON are absolute: turn them into repo-relative ones (as `runner.shorten_paths` does).
- Job repos already get a local `.git\info\exclude` for build output: `.code-review-graph/` goes there too.
  (`~\.config\git\ignore` also ignores it on this PC, but jobs must not depend on that.)
- Bake-off: `05-eval\golden-jobs\bakeoff.py --pipeline team`; latest all-eight score 9 of 16 runs in 28 min.

## Approaches considered

| | What | Trade-off |
|---|---|---|
| **A. code-review-graph as context (picked first)** | CLI calls from `scout.py` and `checker.py` | Cheap, all four stacks, aims at the known miss; answers can be incomplete |
| **B. Serena language servers for the Builder (picked second)** | MCP server driven from Python | Exact references and diagnostics; one language server per stack, slower, diagnostics partly repeat the build |
| C. Caveman/RTK-style terse prompts | prompt text only | Faster, not more correct; the runner already trims output. Dropped |

Bjarne picked "A, then B". B gets its own short design once A's bake-off numbers are in, because which
failures are left decides what B must do.

## Design A

### New module `app/team/graph.py`

- `available(s)`: the setting `team_graph` is on and the executable exists. Executable from setting
  `team_graph_cmd` (default `%USERPROFILE%\.local\bin\code-review-graph.exe`).
- `build(repo)`: `code-review-graph build -q --repo <repo>`, time limit 120 s. `update(repo)`: after each
  Builder commit, time limit 60 s. Both add `.code-review-graph/` to the repo's `.git\info\exclude` first.
- `callers(repo, file, name)`, `tests_for(repo, file, name)`: `query`, time limit 20 s, return
  `[(rel_path, name, line)]`.
- `impact(repo, files)`: `impact --files ... --detail-level standard`, returns the affected functions and
  files outside `files`, plus tests.
- Every call: env from `runner.clean_env()`, no shell, cwd the repo. Any error, timeout or unreadable JSON
  returns an empty result and writes one line to `job-log.md` ("code graph: … skipped"). Never raises.
- Output caps like `MAP_CHARS`: at most about 15 callers and 10 tests per function, and 2,500 characters
  per prompt section.

### Scout (`scout.py`)

After `link_named`, for every place whose `where` names a function (and every function `link_named` found):
callers and tests from the graph. `ContextPack` gets a `uses` field, and `for_prompt()` a section:

```
Code that uses these functions (from the code graph; it can miss some):
- cart.js shipping (line 30): called by summary (cart.js:36); tests: none found
```

The Builder sees it through `for_prompt()`. Callers' files are not added to `pack.files` (they are context,
not things to edit) unless a requirement names them.

### Checker (`checker.py`)

`impact` on `changed_files(repo, since)`. A section after the diff:

```
Code outside this step that uses what it changed (from the code graph; it can miss some):
- summary (src/cart.js:36) calls shipping
Tests that cover it: test/cart.test.js
```

Files named there join `reference_files` (shown whole, within the existing size limits), so the Checker can
judge whether the callers still work. When the step changed nothing, it is skipped.

### Where it runs

- `jobs.py`: build the graph when a job repo is made (after the base commit). `builder.py`: `update` after
  each passing step's commit. Both no-ops when `available()` is false.
- `job-log.md` records how many callers/tests the graph gave each step, for reading results afterwards.

The Builder also gets the Checker's graph section on a FIX round, next to the FIX list (Claude's call: a FIX
item about a caller otherwise reaches the Builder only through the Checker's wording).

The new sections go into the user message only. No system-prompt rule such as "check every caller" is added
(Claude's call: a rule like that is what gave false FIX stops with probes on Day 5b).

### Two bigger golden jobs (Bjarne's choice, 2026-12-02)

The eight golden jobs are all under `builder.SMALL_REPO` (30,000 characters of source), and under that the
Builder and Checker already see every file whole, so the graph could only add a hint there. The measurement
needs repos above that limit, like real client work (DropShipV1 is ~45,000 and growing). Two new jobs in
`05-eval\golden-jobs`, same layout as the others (`job.json`, `task.md`, `start\`, `hidden\`):

- `web-03-wowcharacters-<task>`: `start\` = a copy of github.com/Lundqwist/WowCharacters (C# + JS, ~65,000
  characters; public, Bjarne's own code), without `data\`, `.env`, bin/obj, recipes JSON and anything secret.
- `lua-03-favoriteitems-<task>`: `start\` = a copy of github.com/Lundqwist/FavoriteItems (Lua, ~65,000
  characters), with the lua pack's headless WoW stand-in from the other lua jobs.

Each task (written by the builder of this plan, checked by Claude) must change a function that is called from
another file, so that missing a caller is a realistic way to fail; the hidden checks test through that caller
as well as directly. The task must be one a careful developer finishes in under an hour, in the style of
the existing `task.md` files. No Blizzard API, network or secrets needed to build or test.

### Settings and measuring

- Settings: `team_graph` (default **off** until the bake-off shows a gain, then on), `team_graph_cmd`.
- `bakeoff.py`: `--graph on|off` overrides the setting for a run.
- Measure (Claude's call on the numbers): all ten golden jobs, `--pipeline team --repeat 3`, same models as
  now, `--graph off` and `--graph on`. "Correct" = the hidden checks pass at the end of the run, as the
  bake-off scores today. A false FIX stop = a FIX verdict on code whose hidden checks pass. Turn it on only
  if correct runs go up by at least 2 (earlier days swung by 1-2 runs from chance), false FIX stops don't
  go up, and time stays within about 20 %. Report the two bigger jobs separately: that is where A should show.
- Afterwards, as a real-world check, DropShipV1 phase 2a once with the graph on, judged by Claude's review.

### Tests

- `app/test_graph.py`: on a copy of `web-02-shop-cart/start` in a temp git repo: build, `callers` finds
  `summary` for `shipping`, paths come back relative, missing executable / timeout / bad JSON give empty
  results, exclude line is written once.
- Scout and Checker tests: `for_prompt()` and the Checker prompt contain the new section when the graph gives
  something and are unchanged when it gives nothing (existing tests must pass with `team_graph` off).
- `selftest.py` keeps passing (it runs without the graph).

## Left to the builder

- Exact JSON parsing of `impact` (its `standard` records), the wording of the sections, the caps' numbers.
- Whether `update` is fast enough after every step or a `build` per Checker round is simpler.
- Settings UI: a checkbox under the coding team's settings if that page has one; otherwise settings.json only.

## B, outline only (own design after A's results)

Serena 2.1.0 runs as `serena start-mcp-server --project <repo>`; the Builder would ask it for
`find_referencing_symbols` before changing a function's signature and `get_diagnostics_for_file` after an
edit, before the full build. Open until then: which stacks have usable language servers here (C# worked on
Website2.0; Lua, Java, JS untested), start-up time per job, and whether the failures left after A are ones
references or diagnostics would catch.
