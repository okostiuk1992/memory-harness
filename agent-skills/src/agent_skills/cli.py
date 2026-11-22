"""Install agent skills for Codex and Claude Code, and print project notes.

The skills are folders that this package ships. The installer copies a whole folder to the
skill directory of each agent, for the user or for one repository.
"""

import argparse
import filecmp
import json
import os
import shutil
import subprocess
import sys
from importlib import resources
from pathlib import Path

from . import notes

SKILLS = ("project-notes", "project-commits", "asd-ste100")
# A skill that names another skill installs it too.
REQUIRES = {"project-commits": ("asd-ste100",)}
# The commands that each skill runs. The installer warns when one is not on PATH.
TOOLS = {
    "project-notes": ("agent-skills", "git"),
    "project-commits": ("git",),
    "asd-ste100": ("python3",),
}
AGENTS = ("codex", "claude")
IGNORED = ("__pycache__",)


def packaged(name: str) -> Path:
    # A wheel installs the package as files on disk, so the skill folder is a real path.
    return Path(str(resources.files("agent_skills") / "skills" / name))


def closure(names: tuple[str, ...]) -> list[str]:
    """Return the named skills and the skills that they require, in a stable order."""
    wanted: list[str] = []
    for name in names:
        for each in (*REQUIRES.get(name, ()), name):
            if each not in wanted:
                wanted.append(each)
    return wanted


def skill_roots(scope: str, agent: str, project: str) -> dict[str, Path]:
    """Return the skills directory of each agent: for the user, or inside the repository."""
    agents = AGENTS if agent == "all" else (agent,)
    if scope == "global":
        homes = {
            "codex": Path(os.getenv("CODEX_HOME") or Path.home() / ".codex"),
            "claude": Path(os.getenv("CLAUDE_CONFIG_DIR") or Path.home() / ".claude"),
        }
        return {each: homes[each].expanduser() / "skills" for each in agents}
    root = Path(
        subprocess.check_output(
            ["git", "-C", project, "rev-parse", "--show-toplevel"],
            text=True,
            stderr=subprocess.DEVNULL,
        ).strip()
    )
    # Codex reads repository skills from .agents/skills, Claude Code from .claude/skills.
    folders = {"codex": root / ".agents", "claude": root / ".claude"}
    return {each: folders[each] / "skills" for each in agents}


def same_tree(left: Path, right: Path) -> bool:
    """Whether two folders hold the same files with the same contents."""
    compare = filecmp.dircmp(left, right, ignore=list(IGNORED))
    if compare.left_only or compare.right_only or compare.funny_files:
        return False
    _, mismatch, errors = filecmp.cmpfiles(
        left, right, compare.common_files, shallow=False
    )
    if mismatch or errors:
        return False
    return all(same_tree(left / d, right / d) for d in compare.common_dirs)


def missing_tools(names: list[str]) -> list[str]:
    tools = dict.fromkeys(tool for name in names for tool in TOOLS.get(name, ()))
    return [tool for tool in tools if shutil.which(tool) is None]


def change(action, scope, agent, project, names, force=False) -> dict:
    """Install or remove skills. Check every target before the first change."""
    plan = []
    for name in closure(names) if action == "install" else list(names):
        source = packaged(name)
        for each, root in skill_roots(scope, agent, project).items():
            target = root / name
            if target.is_symlink():
                raise ValueError(
                    f"{target} is a link to another folder. Remove the link to manage it here."
                )
            exists = target.exists()
            if exists and not same_tree(source, target) and not force:
                verb = "replace" if action == "install" else "remove"
                raise ValueError(
                    f"{target} differs from the packaged skill. Use --force to {verb} it."
                )
            plan.append((f"{each}:{name}", source, target, exists))
    results: dict = {}
    for key, source, target, exists in plan:
        if action == "install":
            if exists and same_tree(source, target):
                results[key] = {"path": str(target), "status": "already installed"}
                continue
            if exists:
                shutil.rmtree(target)
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copytree(source, target, ignore=shutil.ignore_patterns(*IGNORED))
            results[key] = {"path": str(target), "status": "installed"}
        elif not exists:
            results[key] = {"path": str(target), "status": "not installed"}
        else:
            shutil.rmtree(target)
            results[key] = {"path": str(target), "status": "removed"}
    return results


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="agent-skills", description=__doc__.split("\n\n")[0]
    )
    parser.add_argument("--repo", default=".", help="A folder inside the repository.")
    sub = parser.add_subparsers(dest="op", required=True)
    p = sub.add_parser("notes", description="Print notes about recent work for a task.")
    p.add_argument("--task", default="", help="The task text. Named files come first.")
    p.add_argument("--limit", type=int, default=notes.LIMIT)
    p.add_argument("--bytes", type=int, default=notes.NOTES_BYTES)
    for op in ("install", "uninstall"):
        p = sub.add_parser(
            op, description=f"{op.capitalize()} skills for Codex and Claude Code."
        )
        where = p.add_mutually_exclusive_group()
        where.add_argument(
            "--global",
            dest="scope",
            action="store_const",
            const="global",
            help="Use the user folders: ~/.codex/skills and ~/.claude/skills.",
        )
        where.add_argument(
            "--project",
            dest="scope",
            action="store_const",
            const="project",
            help="Use the repository folders: .agents/skills and .claude/skills (default).",
        )
        p.set_defaults(scope="project")
        p.add_argument("--agent", choices=("all", *AGENTS), default="all")
        p.add_argument("--skill", choices=("all", *SKILLS), default="all")
        p.add_argument(
            "--force", action="store_true", help="Replace or remove a changed skill."
        )
    a = parser.parse_args(argv)
    if a.op == "notes":
        text = notes.project_notes(a.repo, a.task, a.limit, a.bytes)
        if text:
            print(text)
        return 0
    names = SKILLS if a.skill == "all" else (a.skill,)
    try:
        results = change(a.op, a.scope, a.agent, a.repo, names, a.force)
    except (ValueError, OSError, subprocess.CalledProcessError) as exc:
        print(f"agent-skills: {exc}", file=sys.stderr)
        return 1
    output: dict[str, object] = {"results": results}
    if a.op == "install":
        missing = missing_tools(closure(names))
        if missing:
            warnings = [
                f"{tool} is not on PATH. The skills that run it cannot work until you install it."
                for tool in missing
            ]
            output["warnings"] = warnings
            for warning in warnings:
                print(f"agent-skills: warning: {warning}", file=sys.stderr)
    print(json.dumps(output, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
