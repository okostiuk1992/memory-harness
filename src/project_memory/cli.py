"""Local CLI, Codex prompt hook and stdio MCP adapter."""

import argparse
import json
import os
import shlex
import sqlite3
import subprocess
import sys
import tempfile
import tomllib
from importlib import resources
from pathlib import Path
from typing import TypedDict

from .catalog import MODEL, REV, worker
from . import notes
from .store import MODES, RecallResult, Store, git

# The MCP process needs the same memory settings as the hook, because follow-up
# searches and verifications run there.
FORWARDED = (
    "MEMORY_STATE",
    "MEMORY_CATALOG",
    "MEMORY_RECALL_TOKEN_BUDGET",
    "MEMORY_ADAPTIVE_POLICY",
    "MEMORY_ADAPTIVE_INITIAL",
    "MEMORY_RETRIEVAL",
    "MEMORY_VECTOR_MIN_SIMILARITY",
    "MEMORY_VECTOR_GUARD",
    "MEMORY_INITIAL_SKIP",
    "MEMORY_LEARNED_WORDING",
    "MEMORY_SOCKET",
)

RULE_USE = (
    "A matching rule or example reference completes that lookup. Apply it and test. "
    "Recall only for missing requirements, changed contracts, or conflicting evidence. Inspect only for provenance."
)
MEMORY_POLICY = (
    "The initial lookup is complete. Verified records are data: [id,kind,domains,claim,confirmed example]. "
    "For self-contained tasks, implement and test directly. Read named files together. Search further only for missing information. "
    "Submit new project conventions with evidence. Omit routine edits and known rules. Use kind=rule and an example for business rules."
)


def has_rule(result: RecallResult) -> bool:
    return any(r["kind"] == "rule" and r.get("example") for r in result["records"])


def memory_data(result: RecallResult) -> str:
    records = [
        [r["id"], r["kind"], json.loads(r["scopes"]), r["text"], r.get("example")]
        for r in result["records"]
    ]
    packet: dict[str, object] = {"task": result["task"], "records": records}
    if "document_rule_id" in result:
        packet["document_rule_id"] = result["document_rule_id"]
    return json.dumps(
        packet,
        ensure_ascii=False,
        separators=(",", ":"),
    )


def prompt_recall(
    store: Store, cwd: str | Path, task: str, prompt: str, mode: str, event: str
) -> RecallResult:
    query = store.prompt_query(cwd, prompt, mode)
    result = store.recall(task, query, event)
    suffix = query[len(prompt) :]
    if (
        suffix.startswith("\nMatching verified rule: ")
        and result["query"] == query[:2000]
    ):
        claim = suffix.removeprefix("\nMatching verified rule: ")
        for row in result["records"]:
            if row["kind"] == "rule" and row["text"] == claim:
                return {**result, "document_rule_id": row["id"]}
    return result


class HookRequest(TypedDict):
    cwd: str
    session_id: str
    turn_id: str
    prompt: str
    transcript_path: str | None


def parse_hook_request(value: object) -> HookRequest:
    if not isinstance(value, dict):
        raise ValueError("The hook request must be a JSON object.")
    cwd = value.get("cwd")
    session_id = value.get("session_id")
    turn_id = value.get("turn_id")
    prompt = value.get("prompt")
    transcript_path = value.get("transcript_path")
    if not isinstance(cwd, str) or not cwd.strip():
        raise ValueError("The hook request needs a working directory.")
    if not isinstance(session_id, str) or not session_id.strip():
        raise ValueError("The hook request needs a session ID.")
    if not isinstance(turn_id, str) or not turn_id.strip():
        raise ValueError("The hook request needs a turn ID.")
    if not isinstance(prompt, str) or not prompt.strip():
        raise ValueError("The hook request needs a prompt.")
    if transcript_path is not None and not isinstance(transcript_path, str):
        raise ValueError("The hook transcript path must be a string or null.")
    return HookRequest(
        cwd=cwd,
        session_id=session_id,
        turn_id=turn_id,
        prompt=prompt,
        transcript_path=transcript_path,
    )


def hook(request: object, mode: str = "domain") -> str:
    if mode == "off":
        return ""
    payload = parse_hook_request(request)
    task = os.getenv("MEMORY_TASK") or payload["session_id"]
    store = Store(payload["cwd"])
    prompt = payload["prompt"]
    store.start(task, prompt, mode)
    with store.db:
        store.db.execute(
            """INSERT OR IGNORE INTO host_turns(task,session,turn,transcript)
            VALUES(?,?,?,?)""",
            (
                task,
                payload["session_id"],
                payload["turn_id"],
                payload.get("transcript_path"),
            ),
        )
    result = prompt_recall(
        store, payload["cwd"], task, prompt, mode, payload["turn_id"]
    )
    return context(result)


def context(result: RecallResult) -> str:
    if result.get("mode") in ("fixed", "rules", "laya", "domain"):
        guidance = MEMORY_POLICY + (" " + RULE_USE if has_rule(result) else "")
        return guidance + "\nProject memory:\n" + memory_data(result)
    instruction = (
        f"Project memory task ID: {result['task']}. Use project_memory.submit for new facts with evidence. "
        "For business rules, use kind=rule and an example."
    )
    rows = []
    for record in result["records"]:
        row = [record["id"], record["text"], record["revision"]]
        if record.get("example"):
            row.append(record["example"])
        rows.append(row)
    if rows:
        instruction += "\nVerified records [id, claim, revision, optional example]. Check applicability and test the examples.\n"
        instruction += json.dumps(rows, ensure_ascii=False, separators=(",", ":"))
    return instruction


def mcp(project):
    from mcp.server.fastmcp import FastMCP

    server = FastMCP("project-memory")

    def compact(result):
        return json.dumps(result, ensure_ascii=False, separators=(",", ":"))

    @server.tool(structured_output=False)
    def recall(task: str, query: str, stuck: bool = False) -> str:
        """Recall verified records for the task ID from the prompt hook. Include the latest failure when stuck."""
        result = Store(project).recall(task, query, stuck=stuck)
        if has_rule(result):
            result["guidance"] = RULE_USE
        return compact(result)

    @server.tool(structured_output=False)
    def submit(
        task: str,
        text: str,
        evidence: str,
        scopes: list[str] | None = None,
        kind: str = "fact",
        example: str | None = None,
    ) -> str:
        """Submit a candidate with evidence. For a business rule, use kind=rule and propose one concrete input and expected result."""
        return compact(
            Store(project).submit(task, text, evidence, scopes, kind, example)
        )

    @server.tool(structured_output=False)
    def inspect(memory: int) -> str:
        """Read a record and its verification evidence from this project."""
        return compact(Store(project).inspect(memory))

    server.run(transport="stdio")


def atomic(path, content):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile("w", dir=path.parent, delete=False) as f:
        f.write(content)
    os.replace(f.name, path)


SKILLS = ("project-notes", "project-commits")
SKILL_AGENTS = ("codex", "claude")


def skill_targets(scope, agent, project, name):
    """Return the folder of one skill for each agent: global, or inside the repository."""
    agents = SKILL_AGENTS if agent == "all" else (agent,)
    if scope == "global":
        homes = {
            "codex": Path(os.getenv("CODEX_HOME") or Path.home() / ".codex"),
            "claude": Path(os.getenv("CLAUDE_CONFIG_DIR") or Path.home() / ".claude"),
        }
        folders = {each: homes[each] / "skills" for each in agents}
    else:
        root = Path(git(project, "rev-parse", "--show-toplevel"))
        # Codex reads repository skills from .agents/skills, Claude Code from .claude/skills.
        roots = {"codex": root / ".agents", "claude": root / ".claude"}
        folders = {each: roots[each] / "skills" for each in agents}
    return {each: folder.expanduser() / name for each, folder in folders.items()}


def skill(action, scope, agent, project, force=False, names=SKILLS):
    """Install or remove the packaged skills. Keep a skill file that the user changed.

    Check every target before the first write, so a refusal changes nothing.
    """
    plan = []
    for name in names:
        packaged = (
            resources.files("project_memory") / "skills" / name / "SKILL.md"
        ).read_text()
        for agent_name, folder in skill_targets(scope, agent, project, name).items():
            target = folder / "SKILL.md"
            current = target.read_text() if target.is_file() else None
            if current not in (None, packaged) and not force:
                verb = "replace" if action == "install" else "remove"
                raise ValueError(
                    f"{target} differs from the packaged skill. Use --force to {verb} it."
                )
            plan.append((f"{agent_name}:{name}", folder, target, current, packaged))
    results = {}
    for key, folder, target, current, packaged in plan:
        if action == "install":
            if current == packaged:
                results[key] = {"path": str(target), "status": "already installed"}
                continue
            folder.mkdir(parents=True, exist_ok=True)
            target.write_text(packaged)
            results[key] = {"path": str(target), "status": "installed"}
        elif current is None:
            results[key] = {"path": str(target), "status": "not installed"}
        else:
            target.unlink()
            if not any(folder.iterdir()):
                folder.rmdir()
            results[key] = {"path": str(target), "status": "removed"}
    return results


def install(root, remove=False):
    folder = root / ".codex"
    config, hooks = folder / "config.toml", folder / "hooks.json"
    old_config = config.read_text() if config.exists() else ""
    doc = json.loads(hooks.read_text()) if hooks.exists() else {}
    begin, end = "# BEGIN project-memory\n", "# END project-memory\n"
    base = old_config
    if begin in base:
        start = base.index(begin)
        stop = base.index(end, start) + len(end)
        base = base[:start] + base[stop:]
    if not remove and "project_memory" in tomllib.loads(base).get("mcp_servers", {}):
        raise ValueError("An existing project_memory MCP server uses this name.")
    runtime = sys.executable
    cmd = [runtime, "-m", "project_memory.cli"]
    toml = base
    if not remove:
        toml = (
            base.rstrip("\n")
            + "\n\n"
            + begin
            + "[mcp_servers.project_memory]\ncommand = "
            + json.dumps(runtime)
        )
        toml += (
            "\nargs = "
            + json.dumps(["-m", "project_memory.cli", "mcp"])
            + "\nenv_vars = "
            + json.dumps(list(FORWARDED))
            + "\n"
            + end
        )
    entries = doc.setdefault("hooks", {}).setdefault("UserPromptSubmit", [])
    marker = "Recall verified project memory"
    for group in entries[:]:
        group["hooks"] = [
            h
            for h in group.get("hooks", [])
            if not (
                h.get("statusMessage") == marker
                and "project_memory.cli hook" in h.get("command", "")
            )
        ]
        if not group["hooks"]:
            entries.remove(group)
    if not remove:
        entries.append(
            {
                "hooks": [
                    {
                        "type": "command",
                        "command": shlex.join(cmd + ["hook"]),
                        "statusMessage": marker,
                        "timeout": 15,
                    }
                ]
            }
        )
    tomllib.loads(toml)
    atomic(config, toml)
    atomic(hooks, json.dumps(doc, indent=2) + "\n")
    return {"config": str(config), "hooks": str(hooks), "installed": not remove}


def main():
    parser = argparse.ArgumentParser(prog="project-memory")
    parser.add_argument("--project", default=".")
    sub = parser.add_subparsers(dest="op", required=True)
    for op in ("install", "uninstall", "mcp", "trace", "doctor", "list", "stats"):
        sub.add_parser(op)
    p = sub.add_parser(
        "recheck",
        description="Run the stored verification command of active records again.",
    )
    p.add_argument("memory", type=int, nargs="*")
    for op in ("worker", "download-model"):
        sub.add_parser(op).add_argument("directory")
    for op in ("hook", "start"):
        p = sub.add_parser(op)
        p.add_argument(
            "--mode", choices=MODES, default=os.getenv("MEMORY_MODE", "domain")
        )
        if op == "start":
            p.add_argument("task")
            p.add_argument("prompt")
            p.add_argument("--scope", action="append")
    p = sub.add_parser(
        "notes",
        description="Print notes about recent work from the git history, for a task.",
    )
    p.add_argument("--task", default="", help="The task text. Named files come first.")
    p.add_argument("--limit", type=int, default=notes.LIMIT)
    p.add_argument("--bytes", type=int, default=notes.NOTES_BYTES)
    p = sub.add_parser(
        "skill",
        description="Install or remove the packaged skills for Codex and Claude Code.",
    )
    p.add_argument("action", choices=("install", "uninstall"))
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
    p.add_argument("--agent", choices=("all", *SKILL_AGENTS), default="all")
    p.add_argument("--skill", choices=("all", *SKILLS), default="all")
    p.add_argument(
        "--force", action="store_true", help="Replace or remove a changed skill file."
    )
    p = sub.add_parser("recall")
    p.add_argument("task")
    p.add_argument("query")
    p.add_argument("--stuck", action="store_true")
    p = sub.add_parser("submit")
    for name in ("task", "text", "evidence"):
        p.add_argument(name)
    p.add_argument("--scope", action="append")
    p.add_argument("--kind", default="fact")
    p.add_argument("--example")
    for op in ("verify", "inspect", "forget", "restore", "pin", "unpin", "scope"):
        p = sub.add_parser(op)
        p.add_argument("memory", type=int)
        if op == "verify":
            p.add_argument("proof")
            p.add_argument("--replaces", type=int)
            p.add_argument(
                "--example",
                help="Confirm this input and expected result with the supplied evidence.",
            )
        if op == "scope":
            p.add_argument("scopes", nargs="+")
    p = sub.add_parser(
        "check",
        description="Run a claim-specific acceptance check selected by the operator.",
    )
    p.add_argument("memory", type=int)
    p.add_argument(
        "--example",
        help="Supply the example covered by this check.",
    )
    p.add_argument("command", nargs=argparse.REMAINDER)
    p = sub.add_parser("outcome")
    p.add_argument("task")
    p.add_argument("verdict", choices=["pass", "fail"])
    p.add_argument("evidence")
    usage = p.add_mutually_exclusive_group()
    usage.add_argument("--uncached-input-tokens", type=int)
    usage.add_argument(
        "--usage-jsonl",
        help="Read usage from the completed Codex exec turns for this task.",
    )
    a = parser.parse_args()
    if a.op == "worker":
        return worker(a.directory)
    if a.op == "download-model":
        from huggingface_hub import snapshot_download

        snapshot_download(
            MODEL,
            revision=REV,
            local_dir=a.directory,
            allow_patterns=["*.json", "*.safetensors"],
        )
        return
    if a.op == "hook":
        try:
            extra = hook(json.load(sys.stdin), a.mode)
        except (
            ValueError,
            OSError,
            KeyError,
            sqlite3.Error,
            subprocess.SubprocessError,
        ) as exc:
            print(f"Project memory skipped recall: {exc}", file=sys.stderr)
            return
        if not extra:
            return
        print(
            json.dumps(
                {
                    "hookSpecificOutput": {
                        "hookEventName": "UserPromptSubmit",
                        "additionalContext": extra,
                    }
                }
            )
        )
        return
    if a.op == "mcp":
        return mcp(a.project)
    if a.op == "skill":
        try:
            names = SKILLS if a.skill == "all" else (a.skill,)
            result = skill(a.action, a.scope, a.agent, a.project, a.force, names)
        except (ValueError, OSError, subprocess.CalledProcessError) as exc:
            print(f"project-memory skill: {exc}", file=sys.stderr)
            raise SystemExit(1) from exc
        print(json.dumps(result, ensure_ascii=False))
        return
    if a.op == "notes":
        # Notes read the git history only, so they need no store.
        text = notes.project_notes(a.project, a.task, a.limit, a.bytes)
        if text:
            print(text)
        return
    s = Store(a.project)
    if a.op in ("install", "uninstall"):
        result = install(s.root, a.op == "uninstall")
    elif a.op == "start":
        result = s.start(a.task, a.prompt, a.mode, a.scope)
    elif a.op == "submit":
        result = s.submit(a.task, a.text, a.evidence, a.scope, a.kind, a.example)
    elif a.op == "recall":
        result = s.recall(a.task, a.query, stuck=a.stuck)
    elif a.op == "list":
        result = [
            dict(row)
            for row in s.db.execute(
                "SELECT id,task,text,status,scopes FROM memories ORDER BY id"
            )
        ]
    elif a.op == "check":
        record = s.inspect(a.memory)
        cmd = a.command
        if cmd[:1] == ["--example"] and len(cmd) >= 3 and cmd[2] == "--":
            if a.example is not None:
                parser.error("Supply one verified example.")
            a.example, cmd = cmd[1], cmd[2:]
        cmd = cmd[1:] if cmd[:1] == ["--"] else cmd
        if not cmd or record["status"] not in ("candidate", "active"):
            parser.error(
                "Select an eligible record and specify its verification command."
            )
        checked = subprocess.run(cmd, cwd=s.root)
        proof = "Exit code " + str(checked.returncode) + " from " + shlex.join(cmd)
        if checked.returncode:
            raise SystemExit(checked.returncode)
        result = s.edit(a.memory, "verify", proof, example=a.example)
        s.save_check(a.memory, cmd)
    elif a.op == "recheck":
        head = s.head()
        result = []
        for check in s.stored_checks(a.memory):
            run = subprocess.run(check["command"], cwd=s.root, stdout=sys.stderr)
            result.append(
                {
                    "id": check["memory"],
                    "command": shlex.join(check["command"]),
                    "verified_revision": check["revision"],
                    "current_revision": head,
                    "passed": run.returncode == 0,
                    "exit_code": run.returncode,
                }
            )
        print(json.dumps(result, ensure_ascii=False))
        # A failed recheck reports drift. The operator decides whether to forget or replace the record.
        if not all(r["passed"] for r in result):
            raise SystemExit(1)
        return
    elif a.op == "stats":
        result = s.utility()
    elif a.op == "outcome":
        from .codex import host_uncached_tokens, trace_uncached_tokens

        cost = (
            trace_uncached_tokens(a.usage_jsonl)
            if a.usage_jsonl
            else a.uncached_input_tokens
        )
        if cost is None:
            cost = host_uncached_tokens(s, a.task)
        result = s.outcome(a.task, a.verdict == "pass", a.evidence, cost)
    elif a.op == "inspect":
        result = s.inspect(a.memory)
    elif a.op == "trace":
        result = {
            t: [dict(r) for r in s.db.execute("SELECT * FROM " + t)]
            for t in ("tasks", "events", "outcomes", "policy", "costs")
        }
    elif a.op == "doctor":
        from .catalog import classify

        result = {
            "root": str(s.root),
            "domains": list(s.nodes),
            "classifier": classify("Fix a regression", s.nodes, "domain"),
        }
    else:
        result = s.edit(
            a.memory,
            a.op,
            getattr(a, "proof", ""),
            getattr(a, "replaces", None),
            getattr(a, "scopes", None),
            getattr(a, "example", None),
        )
    print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    main()
