"""Checks and helpers behind the pixi tasks of the agent layer.

Everything an agent, a human or the CI should run goes through this script,
so that the rules live in one place and do not depend on the agent:

    python tools/agents/agents.py doctor
    python tools/agents/agents.py check-message <file>
    python tools/agents/agents.py check-pr <base> <head>     # PR body in $PR_BODY
    python tools/agents/agents.py pr-start <issue number or branch name>
    python tools/agents/agents.py pr-finish [--title "<PR title>"]
    python tools/agents/agents.py release-check
    python tools/agents/agents.py hook <claude|copilot> <event>  # JSON on stdin

Only the standard library is used: the CI runs it with the runner's python3.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

# Names that identify a coding agent in a commit trailer, a commit author
# or a "generated with" line. Edit this list, not the checks below.
AGENT_NAMES = (
    "claude",
    "anthropic",
    "copilot",
    "cursor",
    "cursoragent",
    "codex",
    "openai",
    "chatgpt",
    "gemini",
    "jules",
    "devin",
    "aider",
    "windsurf",
    "codeium",
    "amazon q",
    "kiro",
)
_NAMES = "|".join(re.escape(name) for name in AGENT_NAMES)
CO_AUTHOR = re.compile(rf"^\s*co-authored-by:.*({_NAMES})", re.IGNORECASE)
GENERATED = re.compile(
    rf"\b(generated|created|written|made|authored)\s+(with|by|using)\b.*({_NAMES})",
    re.IGNORECASE,
)
BOT_AUTHOR = re.compile(rf"({_NAMES})", re.IGNORECASE)

CONVENTIONAL_TITLE = re.compile(
    r"^(build|chore|ci|docs|feat|fix|perf|refactor|revert|style|test)(\([\w./-]+\))?!?: \S.*[^.]$"
)

SECRET_FILES = re.compile(
    r"(^|/)(\.env(\..*)?|.*\.pem|.*\.key|id_(rsa|ed25519)|secrets?\.(json|ya?ml|toml))$"
)


def signature_lines(text: str) -> list[str]:
    """Lines of a commit message or PR body that sign the text as an agent's."""
    found = []
    for line in text.splitlines():
        if line.startswith("#"):  # git comments in the commit message file
            continue
        if CO_AUTHOR.search(line) or GENERATED.search(line):
            found.append(line.strip())
    return found


# --- small helpers -----------------------------------------------------------


def run(
    *cmd: str, check: bool = True, capture: bool = False
) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, check=check, text=True, capture_output=capture)


def git(*args: str) -> str:
    return run("git", *args, capture=True).stdout.strip()


def git_ok(*args: str) -> bool:
    return run("git", *args, check=False, capture=True).returncode == 0


def default_branch() -> str:
    ref = run(
        "git",
        "symbolic-ref",
        "--short",
        "refs/remotes/origin/HEAD",
        check=False,
        capture=True,
    ).stdout.strip()
    return ref.removeprefix("origin/") if ref else "main"


def current_branch() -> str:
    return git("branch", "--show-current")


def fail(message: str) -> int:
    print(f"error: {message}", file=sys.stderr)
    return 1


# --- commit message and pull request ----------------------------------------


def cmd_check_message(args: argparse.Namespace) -> int:
    lines = signature_lines(Path(args.file).read_text(encoding="utf-8"))
    if lines:
        print("The commit message signs the commit as an agent's:", file=sys.stderr)
        for line in lines:
            print(f"    {line}", file=sys.stderr)
        print(
            "Remove these lines, and turn off the agent's attribution setting.",
            file=sys.stderr,
        )
        return 1
    return 0


def commits_with_signature(base: str, head: str) -> list[str]:
    """One report line per commit of base..head signed by an agent."""
    log = git(
        "log", "--format=%H%x00%an <%ae>%x00%cn <%ce>%x00%B%x01", f"{base}..{head}"
    )
    problems = []
    for entry in filter(None, (e.strip("\n") for e in log.split("\x01"))):
        sha, author, committer, message = entry.split("\x00", 3)
        reasons = [f"author {author}"] if BOT_AUTHOR.search(author) else []
        reasons += [f"committer {committer}"] if BOT_AUTHOR.search(committer) else []
        reasons += signature_lines(message)
        if reasons:
            problems.append(f"{sha[:10]} {message.splitlines()[0] if message else ''}")
            problems += [f"    {reason}" for reason in reasons]
    return problems


def cmd_check_pr(args: argparse.Namespace) -> int:
    problems = commits_with_signature(args.base, args.head)
    body = signature_lines(os.environ.get("PR_BODY", ""))
    if body:
        problems.append("pull request description")
        problems += [f"    {line}" for line in body]
    if problems:
        print("Agent signatures found. Rewrite these before merging:", file=sys.stderr)
        print("\n".join(problems), file=sys.stderr)
        return 1
    print("No agent signature in the commits or the description.")
    return 0


# --- doctor ------------------------------------------------------------------


def _toml(path: Path) -> dict:
    import tomllib

    return tomllib.loads(path.read_text(encoding="utf-8"))


def _tasks(manifest: dict) -> set[str]:
    tasks = set(manifest.get("tasks", {}))
    for feature in manifest.get("feature", {}).values():
        tasks |= set(feature.get("tasks", {}))
    return tasks


def _skill_problems(skill: Path) -> list[str]:
    text = skill.read_text(encoding="utf-8")
    match = re.match(r"^---\n(.*?)\n---\n", text, re.DOTALL)
    if not match:
        return [f"{skill}: no YAML front matter"]
    fields = dict(
        re.findall(r"^(name|description):\s*(.+)$", match.group(1), re.MULTILINE)
    )
    problems = []
    name = fields.get("name", "").strip("\"'")
    if name != skill.parent.name:
        problems.append(f"{skill}: name '{name}' differs from the folder name")
    if not re.fullmatch(r"[a-z0-9]+(-[a-z0-9]+)*", name) or len(name) > 64:
        problems.append(
            f"{skill}: name must be lowercase words joined by '-', 64 characters at most"
        )
    if not 0 < len(fields.get("description", "")) <= 1024:
        problems.append(f"{skill}: description must hold 1 to 1024 characters")
    return problems


def _gh_json(path: str):
    result = run("gh", "api", path, check=False, capture=True)
    if result.returncode != 0 or not result.stdout.strip():
        return None
    return json.loads(result.stdout)


SIGNATURE_CHECK = "no-agent-signature"


def protection_checks(branch: str, info, rules) -> list[tuple[str, str, str]]:
    """Whether GitHub enforces the checks on the default branch, for everyone.

    `info` is the branch (GET /repos/{o}/{r}/branches/{b}), `rules` the active
    rules (GET /repos/{o}/{r}/rules/branches/{b}). Only warnings: they need gh
    and access to the repository.
    """
    protection = (info or {}).get("protection") or {}
    classic = protection.get("required_status_checks") or {}
    required = set(classic.get("contexts") or [])
    ruleset = False
    for rule in rules:
        if rule.get("type") == "required_status_checks":
            ruleset = True
            checks = rule.get("parameters", {}).get("required_status_checks", [])
            required |= {check.get("context") for check in checks}
    everyone = classic.get("enforcement_level") == "everyone"

    def warn(ok: bool, what: str, fix: str) -> tuple[str, str, str]:
        return ("ok" if ok else "warn", what, fix)

    return [
        warn(
            bool((info or {}).get("protected")),
            f"'{branch}' is protected on GitHub",
            "Settings > Rules: require a pull request before merging",
        ),
        warn(
            SIGNATURE_CHECK in required,
            f"the '{SIGNATURE_CHECK}' check is required to merge",
            f"add '{SIGNATURE_CHECK}' and the CI jobs to the required status checks",
        ),
        warn(
            everyone,
            "administrators cannot skip the required checks",
            "a ruleset with no bypass actor, or 'Do not allow bypassing'"
            if ruleset
            else "branch protection: 'Do not allow bypassing the above settings'",
        ),
    ]


def doctor_checks(root: Path) -> list[tuple[str, str, str]]:
    """(status, what, how to fix) with status in ok, fail, warn."""
    results = []

    def add(ok: bool, what: str, fix: str = "", warn: bool = False) -> None:
        results.append(("ok" if ok else "warn" if warn else "fail", what, fix))

    manifest_path = root / "pixi.toml"
    if not manifest_path.exists():
        add(False, "pixi.toml exists", "the agent layer expects a pixi workspace")
        return results
    manifest = _toml(manifest_path)
    environments = set(manifest.get("environments", {}))
    add(
        {"lint", "test"} <= environments,
        "pixi environments 'lint' and 'test'",
        "see the course framework",
    )
    tasks = _tasks(manifest)
    needed = {"test", "doctor", "check", "pr-start", "pr-finish", "release-check"}
    adapters = (
        ".claude/settings.json",
        ".github/hooks/agents.json",
        ".pi/extensions/agents.ts",
        ".opencode/plugins/agents.ts",
    )
    if any((root / adapter).exists() for adapter in adapters):
        needed.add("hook")
    missing = sorted(needed - tasks)
    add(
        not missing,
        "pixi tasks of the agent layer",
        f"missing: {', '.join(missing)}; paste snippets/pixi.toml",
    )

    config = root / ".pre-commit-config.yaml"
    text = config.read_text(encoding="utf-8") if config.exists() else ""
    add(bool(text), ".pre-commit-config.yaml exists", "see the course framework")
    add(
        "no-agent-signature" in text
        and re.search(r"default_install_hook_types:.*commit-msg", text) is not None,
        "commit-msg hook 'no-agent-signature'",
        "paste snippets/pre-commit-config.yaml",
    )

    hooks = Path(git("rev-parse", "--git-path", "hooks"))
    hooks = hooks if hooks.is_absolute() else root / hooks
    for hook in ("pre-commit", "commit-msg"):
        installed = (hooks / hook).exists() and "pre-commit" in (
            hooks / hook
        ).read_text(errors="ignore")
        add(
            installed,
            f"git hook '{hook}' installed",
            "pixi run -e lint pre-commit install",
        )

    add(
        git_ok("check-ignore", "-q", "worktree/x"),
        "worktree/ is ignored",
        'echo "worktree/" >> .git/info/exclude',
    )

    skills = sorted((root / ".agents" / "skills").glob("*/SKILL.md"))
    problems = [p for skill in skills for p in _skill_problems(skill)]
    if skills:
        add(
            not problems,
            f"{len(skills)} skills follow the Agent Skills spec",
            "; ".join(problems),
        )
    claude_skills = root / ".claude" / "skills"
    if claude_skills.exists() or claude_skills.is_symlink():
        add(
            claude_skills.is_symlink()
            and claude_skills.resolve() == (root / ".agents" / "skills").resolve(),
            ".claude/skills links to .agents/skills",
            "on Windows: git config core.symlinks true, then git checkout -- .claude/skills",
        )

    if shutil.which("gh"):
        branch = default_branch()
        repo = "repos/{owner}/{repo}"
        info = _gh_json(f"{repo}/branches/{branch}")
        rules = _gh_json(f"{repo}/rules/branches/{branch}") or []
        for status, what, fix in protection_checks(branch, info, rules):
            results.append((status, what, fix))
    else:
        add(
            False,
            "branch protection",
            "gh not found: check it in the repository settings",
            warn=True,
        )
    return results


def cmd_doctor(args: argparse.Namespace) -> int:
    results = doctor_checks(Path(git("rev-parse", "--show-toplevel")))
    marks = {"ok": "✓", "fail": "✗", "warn": "!"}
    for status, what, fix in results:
        print(
            f"{marks[status]} {what}"
            + (f"\n    {fix}" if status != "ok" and fix else "")
        )
    failed = sum(status == "fail" for status, _, _ in results)
    print(f"\n{failed} problem(s)." if failed else "\nThe agent layer is ready.")
    return 1 if failed else 0


# --- working on a change -----------------------------------------------------


def slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:50].rstrip("-")


def cmd_pr_start(args: argparse.Namespace) -> int:
    root = Path(git("rev-parse", "--show-toplevel"))
    if args.target.isdigit():
        if not shutil.which("gh"):
            return fail("gh is needed to read the issue; give a branch name instead")
        title = run(
            "gh",
            "issue",
            "view",
            args.target,
            "--json",
            "title",
            "--jq",
            ".title",
            capture=True,
        ).stdout
        branch = f"{args.target}-{slug(title)}"
    else:
        branch = args.target
    base = default_branch()
    run("git", "fetch", "--quiet", "origin", base, check=False)
    start = (
        f"origin/{base}"
        if git_ok("rev-parse", "--verify", "--quiet", f"origin/{base}")
        else base
    )
    path = root / "worktree" / branch
    run("git", "worktree", "add", "-b", branch, str(path), start)
    where = path.relative_to(Path.cwd()) if path.is_relative_to(Path.cwd()) else path
    print(f"\nWorktree ready. Every command of this change runs there:\n    cd {where}")
    if not git_ok("check-ignore", "-q", "worktree/x"):
        print('worktree/ is not ignored: echo "worktree/" >> .git/info/exclude')
    return 0


def cmd_pr_finish(args: argparse.Namespace) -> int:
    base = default_branch()
    if current_branch() in (base, ""):
        return fail(
            f"you are on '{base}' or on a detached HEAD: work on a branch (pixi run pr-start)"
        )
    if git("status", "--porcelain"):
        return fail("commit or discard your changes first")
    start = (
        f"origin/{base}"
        if git_ok("rev-parse", "--verify", "--quiet", f"origin/{base}")
        else base
    )
    problems = commits_with_signature(start, "HEAD")
    if problems:
        print("\n".join(problems), file=sys.stderr)
        return fail("agent signatures in the commits: rewrite them (git rebase -i)")
    if args.title and not CONVENTIONAL_TITLE.match(args.title):
        return fail(
            f"'{args.title}' is not a Conventional Commits title, e.g. 'fix(io): write each vertex once'"
        )
    print(
        "Ready. Open the pull request with the repository template, without any agent signature."
    )
    return 0


def cmd_release_check(args: argparse.Namespace) -> int:
    base = default_branch()
    if current_branch() != base:
        return fail(f"release from '{base}'")
    if git("status", "--porcelain"):
        return fail("the working tree is not clean")
    run("git", "fetch", "--quiet", "origin", base, check=False)
    if git_ok("rev-parse", "--verify", "--quiet", f"origin/{base}") and git(
        "rev-parse", "HEAD"
    ) != git("rev-parse", f"origin/{base}"):
        return fail(f"'{base}' differs from 'origin/{base}': git pull")
    manifest = Path(".release-please-manifest.json")
    if manifest.exists():
        print(
            f"release-please manifest: {manifest.read_text(encoding='utf-8').strip()}"
        )
    print("Ready to release.")
    return 0


# --- agent hooks -------------------------------------------------------------
#
# Each agent sends its own JSON on stdin and expects its own answer. The
# adapters below turn the JSON into one of four events, and the answer back:
#
#   shell(command)  before a shell command      may block
#   edit(path)      before a file edit          may block
#   edited(path)    after a file edit           reports pre-commit's findings
#   stop()          when the agent ends a turn  may send the agent back to work

GIT_COMMIT = re.compile(r"\bgit\b(\s+-[cC]\s+\S+)*\s+commit\b")
GIT_PUSH = re.compile(r"\bgit\b(\s+-[cC]\s+\S+)*\s+push\b(?P<args>[^;&|]*)")
SKIP_HOOKS = re.compile(r"--no-verify\b|core\.hooksPath")
COMMIT_NO_VERIFY = re.compile(r"\bgit\b.*\bcommit\b[^;&|]*\s-[a-zA-Z]*n[a-zA-Z]*\b")


def _in(cwd: Path, *args: str) -> str:
    return run("git", "-C", str(cwd), *args, check=False, capture=True).stdout.strip()


def _toplevel(path: Path) -> Path | None:
    folder = path if path.is_dir() else path.parent
    while not folder.exists():
        folder = folder.parent
    top = _in(folder, "rev-parse", "--show-toplevel")
    return Path(top) if top else None


def check_shell(command: str, cwd: Path) -> str | None:
    """Why the shell command must not run, or None."""
    if SKIP_HOOKS.search(command) or COMMIT_NO_VERIFY.search(command):
        return "The git hooks always run: drop --no-verify and fix what they report."
    branch = _in(cwd, "branch", "--show-current")
    origin_head = _in(cwd, "symbolic-ref", "--short", "refs/remotes/origin/HEAD")
    base = origin_head.removeprefix("origin/") or "main"
    if GIT_COMMIT.search(command) and branch == base:
        return f"No commit on '{base}': run pixi run pr-start <issue or branch> first."
    push = GIT_PUSH.search(command)
    if push:
        words = push.group("args").split()
        refs = [w for w in words if not w.startswith("-")]
        targets = {r.split(":")[-1].removeprefix("refs/heads/") for r in refs[1:]}
        if base in targets or (len(refs) <= 1 and branch == base):
            return f"No push to '{base}': push your branch and open a pull request."
    return None


def check_edit(path: Path) -> str | None:
    """Why the file must not be edited, or None."""
    if path.name == "pixi.lock":
        return "pixi.lock is written by pixi: change pixi.toml with pixi add."
    if SECRET_FILES.search(path.as_posix()):
        return f"{path.name} may hold secrets: leave it to the user."
    return None


def precommit_on(files: list[str], top: Path) -> str | None:
    """pre-commit's report on these files when it fails, or None."""
    if not files:
        return None
    result = subprocess.run(
        ["pre-commit", "run", "--files", *files],
        check=False,
        cwd=top,
        text=True,
        capture_output=True,
        env={**os.environ, "SKIP": "no-commit-to-branch"},
    )
    if result.returncode == 0:
        return None
    lines = [line for line in result.stdout.splitlines() if line.strip()]
    return "pre-commit failed; formatters may have changed the files:\n" + "\n".join(
        lines[-40:]
    )


def check_edited(path: Path) -> str | None:
    top = _toplevel(path)
    if top is None or not path.exists():
        return None
    return precommit_on([str(path.resolve().relative_to(top.resolve()))], top)


def check_stop(cwd: Path) -> str | None:
    top = _toplevel(cwd)
    if top is None:
        return None
    status = _in(top, "status", "--porcelain", "--untracked-files=all")
    files = [line[3:].split(" -> ")[-1] for line in status.splitlines()]
    files = [f for f in files if (top / f).is_file()]
    return precommit_on(files, top)


def _payload() -> dict:
    text = sys.stdin.read()
    return json.loads(text) if text.strip() else {}


def _args(value) -> dict:
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except json.JSONDecodeError:
            return {}
    return value if isinstance(value, dict) else {}


SHELL_TOOLS = {"bash", "powershell", "shell"}
EDIT_TOOLS = {"edit", "write", "notebookedit", "create", "multiedit"}


def event_from(agent: str, event: str, payload: dict) -> tuple[str, str]:
    """(kind, argument) for kind in shell, edit, edited, stop, or ('', '')."""
    if agent == "claude":
        tool = str(payload.get("tool_name", "")).lower()
        args = _args(payload.get("tool_input"))
    else:
        tool = str(payload.get("toolName", "")).lower()
        args = _args(payload.get("toolArgs"))
    path = args.get("file_path") or args.get("notebook_path") or args.get("path") or ""
    name = event.lower()
    if name in ("stop", "agentstop"):
        return "stop", ""
    if tool in SHELL_TOOLS and name == "pretooluse":
        return "shell", str(args.get("command", ""))
    if tool in EDIT_TOOLS and path:
        if name == "pretooluse":
            return "edit", str(path)
        if name == "posttooluse":
            return "edited", str(path)
    return "", ""


def cmd_hook(args: argparse.Namespace) -> int:
    payload = _payload()
    cwd = Path(payload.get("cwd") or os.getcwd())
    kind, value = event_from(args.agent, args.event, payload)
    if kind == "stop" and (
        payload.get("stop_hook_active") or payload.get("loop_count")
    ):
        return 0  # already sent back once: let the agent stop
    if kind == "shell":
        reason = check_shell(value, cwd)
    elif kind in ("edit", "edited"):
        path = Path(value) if Path(value).is_absolute() else cwd / value
        reason = check_edit(path) if kind == "edit" else check_edited(path)
    elif kind == "stop":
        reason = check_stop(cwd)
    else:
        reason = None
    if reason is None:
        return 0

    if args.agent == "claude":
        # exit code 2: PreToolUse blocks, PostToolUse shows stderr to the agent,
        # Stop sends the agent back to work
        print(reason, file=sys.stderr)
        return 2
    if kind in ("shell", "edit"):
        answer = {"permissionDecision": "deny", "permissionDecisionReason": reason}
        print(json.dumps(answer))
    elif kind == "stop":
        print(json.dumps({"decision": "block", "reason": reason}))
    else:
        print(reason, file=sys.stderr)
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    sub = parser.add_subparsers(required=True)

    p = sub.add_parser("doctor", help="check that the agent layer is in place")
    p.set_defaults(func=cmd_doctor)
    p = sub.add_parser(
        "check-message", help="refuse a commit message signed by an agent"
    )
    p.add_argument("file")
    p.set_defaults(func=cmd_check_message)
    p = sub.add_parser(
        "check-pr", help="refuse agent signatures in base..head and in $PR_BODY"
    )
    p.add_argument("base")
    p.add_argument("head")
    p.set_defaults(func=cmd_check_pr)
    p = sub.add_parser("pr-start", help="create a branch and its worktree")
    p.add_argument("target", help="issue number or branch name")
    p.set_defaults(func=cmd_pr_start)
    p = sub.add_parser(
        "pr-finish", help="check the branch before opening the pull request"
    )
    p.add_argument("--title", help="the pull request title to check")
    p.set_defaults(func=cmd_pr_finish)
    p = sub.add_parser(
        "release-check", help="check that the default branch is ready to release"
    )
    p.set_defaults(func=cmd_release_check)
    p = sub.add_parser("hook", help="run an agent hook; the agent's JSON on stdin")
    p.add_argument("agent", choices=["claude", "copilot"])
    p.add_argument("event", help="the agent's event name, e.g. PreToolUse")
    p.set_defaults(func=cmd_hook)

    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
