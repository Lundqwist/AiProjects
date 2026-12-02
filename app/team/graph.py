"""The code graph: who calls a function, and which tests cover it (wraps the code-review-graph command).

Extra context for the Scout and the Checker, never a requirement. A missing program, a time-out, a failing
command or an answer that isn't JSON gives an empty result and one log line starting "code graph:"; nothing
raises. A repo whose graph can't be built is switched off for the rest of the process (one log line). Paths
come back relative to the repository, with forward slashes. The graph lives in the job repo's
`.code-review-graph\\` folder, which is added to `.git\\info\\exclude` so it never reaches a commit.
"""
from __future__ import annotations

import json
import os
import subprocess
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from . import runner

BUILD_TIMEOUT, UPDATE_TIMEOUT, QUERY_TIMEOUT = 120, 60, 20   # seconds
MAX_CALLERS, MAX_TESTS = 15, 10
FOLDER = ".code-review-graph"
LogFn = Callable[[str], None] | None
_logged: set[tuple[str, str]] = set()   # (repo, reason): "not available" is said once per process
# repos whose graph couldn't be built: switched off for the rest of the process, so a build that keeps timing out
# costs its time once, not at every Scout and Checker round (the graph only adds context, it must not slow jobs)
_broken: set[str] = set()


@dataclass(frozen=True)
class Use:
    file: str
    name: str
    line: int

    def __str__(self) -> str:
        return f"{self.name} ({self.file}:{self.line})"


@dataclass
class Impact:
    callers: list[tuple[Use, str]] = field(default_factory=list)   # (caller, the changed function it calls)
    tests: list[str] = field(default_factory=list)                 # repo-relative test files


def executable(s) -> Path | None:
    cmd = (s.team_graph_cmd or "").strip()
    p = Path(cmd) if cmd else Path(os.path.expanduser("~")) / ".local" / "bin" / "code-review-graph.exe"
    return p if p.is_file() else None


def available(s) -> bool:
    return bool(s.team_graph) and executable(s) is not None


def _key(repo: Path) -> str:
    try:
        where = str(Path(repo).resolve())
    except (OSError, RuntimeError, ValueError):
        where = str(repo)
    return os.path.normcase(where)


def broken(repo: Path) -> bool:
    """True when the graph for this repo failed to build earlier in this process (it stays off)."""
    return _key(repo) in _broken


def _say(log: LogFn, repo: Path, reason: str, once: bool = False) -> None:
    if log is None:
        return
    if once:
        key = (_key(repo), reason)
        if key in _logged:
            return
        _logged.add(key)
    log(f"code graph: {reason}")


def _run(s, repo: Path, args: list[str], timeout: int, log: LogFn):
    """The command's answer as parsed JSON (or {} for a build/update that prints text); None on any failure."""
    exe = executable(s)
    if not s.team_graph:
        return None
    if exe is None:
        _say(log, repo, "not available (command not found)", once=True)
        return None
    if broken(repo):
        return None
    try:
        r = subprocess.run([str(exe), *args], cwd=str(repo), env=runner.clean_env(), capture_output=True,
                           text=True, encoding="utf-8", errors="replace", timeout=timeout,
                           creationflags=runner.NO_WINDOW)
    except subprocess.TimeoutExpired:
        _say(log, repo, f"{args[0]} timed out after {timeout} s")
        return None
    except OSError as e:
        _say(log, repo, f"{args[0]} could not start ({e})")
        return None
    if r.returncode != 0:
        _say(log, repo, f"{args[0]} failed (exit {r.returncode}): {(r.stderr or r.stdout).strip()[-200:]}")
        return None
    if args[0] in ("build", "update"):
        return {}
    try:
        data = json.loads(r.stdout)
    except ValueError:
        _say(log, repo, f"{args[0]} gave no readable JSON")
        return None
    return data if isinstance(data, dict) else None


def _as_dir(repo: Path, text: str) -> Path | None:
    d = Path(text.strip())
    d = d if d.is_absolute() else repo / d
    return d if d.is_dir() else None


def _git_dir(repo: Path) -> Path | None:
    """The folder whose info/exclude git reads: the common git dir (in a linked worktree that is the main
    repository's .git, not the per-worktree folder the .git file points at)."""
    try:
        r = subprocess.run(["git", "rev-parse", "--git-common-dir"], cwd=str(repo), capture_output=True,
                           text=True, errors="replace", timeout=10, creationflags=runner.NO_WINDOW)
        if r.returncode == 0 and r.stdout.strip():
            d = _as_dir(repo, r.stdout)
            if d is not None:
                return d
    except (OSError, subprocess.SubprocessError):
        pass
    g = repo / ".git"
    try:
        if g.is_dir():
            return g
        if g.is_file():   # a worktree or submodule: ".git" is a file saying "gitdir: <path>"
            line = g.read_text(encoding="utf-8", errors="replace").strip()
            d = _as_dir(repo, line[7:]) if line.startswith("gitdir:") else None
            if d is not None:
                c = d / "commondir"   # a linked worktree: relative path to the main .git
                if c.is_file():
                    common = _as_dir(d, c.read_text(encoding="utf-8", errors="replace"))
                    if common is not None:
                        return common
            return d
    except OSError:
        pass
    return None


def _exclude(repo: Path, log: LogFn = None) -> None:
    git_dir = _git_dir(repo)
    if git_dir is None:
        _say(log, repo, "no git folder found, the graph folder is not excluded from commits", once=True)
        return
    try:
        info = git_dir / "info"
        info.mkdir(exist_ok=True)
        f = info / "exclude"
        text = f.read_text(encoding="utf-8") if f.exists() else ""
        if FOLDER + "/" not in text.splitlines():
            f.write_text(text + ("" if not text or text.endswith("\n") else "\n") + FOLDER + "/\n",
                         encoding="utf-8")
    except (OSError, ValueError) as e:
        _say(log, repo, f"could not write the git exclude ({e})")


def ensure(s, repo: Path, log: LogFn = None) -> bool:
    """Builds the graph (or updates it); True when it can be asked."""
    if not s.team_graph:
        return False
    repo = Path(repo)
    if executable(s) is None:
        _say(log, repo, "not available (command not found)", once=True)
        return False
    if broken(repo):
        return False
    _exclude(repo, log)
    build = ["build", "-q", "--repo", str(repo)]
    if (repo / FOLDER).exists():
        if _run(s, repo, ["update", "--repo", str(repo)], UPDATE_TIMEOUT, log) is not None:
            return True
        # a half-built folder (a timed-out build) must not stay broken: one full build before giving up
    if _run(s, repo, build, BUILD_TIMEOUT, log) is not None:
        return True
    _broken.add(_key(repo))
    _say(log, repo, "the graph couldn't be built, so it is switched off for this job", once=True)
    return False


def _rel(repo: Path, p: str) -> str | None:
    try:
        return Path(p).resolve().relative_to(repo.resolve()).as_posix()
    except (ValueError, OSError):
        return None


def _line(v) -> int | None:
    """A record's line number; None when it isn't a number (the record is skipped)."""
    try:
        return int(v or 0)
    except (TypeError, ValueError):
        return None


def _query(s, repo: Path, pattern: str, file: str, name: str, log: LogFn) -> list[dict]:
    target = f"{(Path(repo) / file).resolve().as_posix()}::{name}"
    data = _run(s, Path(repo), ["query", pattern, target, "--repo", str(repo)], QUERY_TIMEOUT, log)
    res = (data or {}).get("results")
    return [r for r in res if isinstance(r, dict)] if isinstance(res, list) else []


def callers(s, repo: Path, file: str, name: str, log: LogFn = None) -> list[Use]:
    repo, out = Path(repo), []
    for r in _query(s, repo, "callers_of", file, name, log):
        rel = _rel(repo, str(r.get("file_path", "")))
        if rel is None or r.get("is_test"):
            continue
        line = _line(r.get("line_start"))
        if line is None:
            continue
        u = Use(rel, str(r.get("name", "")), line)
        if u not in out:
            out.append(u)
    return out[:MAX_CALLERS]


def tests_for(s, repo: Path, file: str, name: str, log: LogFn = None) -> list[str]:
    repo, out = Path(repo), []
    for r in _query(s, repo, "tests_for", file, name, log):
        rel = _rel(repo, str(r.get("file_path", "")))
        if rel is not None and rel not in out:
            out.append(rel)
    return out[:MAX_TESTS]


def impact(s, repo: Path, files: list[str], log: LogFn = None) -> Impact:
    """Functions outside `files` that call into them, and the test files that reach them."""
    repo, res = Path(repo), Impact()
    if not files:
        return res
    data = _run(s, repo, ["impact", "--files", *files, "--detail-level", "standard", "--repo", str(repo)],
                QUERY_TIMEOUT, log)
    if not data:
        return res
    inside = {f.replace("\\", "/") for f in files}
    changed = {n.get("qualified_name"): n.get("name") for n in data.get("changed_nodes") or []
               if isinstance(n, dict) and n.get("kind") != "File"}
    called_by: dict[str, str] = {}   # caller's qualified name -> changed function it calls
    for e in data.get("edges") or []:
        if isinstance(e, dict) and e.get("kind") == "CALLS" and e.get("target") in changed:
            called_by.setdefault(e.get("source"), str(changed[e["target"]]))
    for n in data.get("impacted_nodes") or []:
        if not isinstance(n, dict) or n.get("kind") == "File":
            continue
        rel = _rel(repo, str(n.get("file_path", "")))
        if rel is None:
            continue
        if n.get("is_test"):
            if rel not in res.tests:
                res.tests.append(rel)
        elif rel not in inside and n.get("qualified_name") in called_by and len(res.callers) < MAX_CALLERS:
            line = _line(n.get("line_start"))
            if line is not None:
                res.callers.append((Use(rel, str(n.get("name", "")), line), called_by[n["qualified_name"]]))
    res.tests = res.tests[:MAX_TESTS]
    return res
