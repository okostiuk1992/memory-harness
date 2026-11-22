# Agent skills

This package installs three skills for Codex and Claude Code. It needs Python 3.11 or later and has no dependencies.

| Skill | What it does |
|---|---|
| `project-notes` | Tells the agent to run `agent-skills notes` at the start of a coding task. The notes show recent work from the git history of the repository. |
| `project-commits` | Tells the agent to write commit messages that `@commitlint/config-conventional` accepts, such as `fix(billing): round invoice totals to cents`. The rules of a repository come first. |
| `asd-ste100` | Writes and reviews technical English with ASD-STE100 rules. `project-commits` requires it. It includes the `scripts/ste-lint.py` linter. |

## Install

Install the command for your user:

```sh
uv tool install "git+ssh://git@github.com/okostiuk1992/memory-harness.git#subdirectory=agent-skills"
```

`pipx install` accepts the same address. Then install the skills for your user, or for one repository:

```sh
agent-skills install --global
agent-skills install --project
```

| Option | Codex | Claude Code |
|---|---|---|
| `--global` | `$CODEX_HOME/skills/<skill>`, default `~/.codex` | `~/.claude/skills/<skill>` |
| `--project` | `<repository>/.agents/skills/<skill>` | `<repository>/.claude/skills/<skill>` |

`--project` is the default, and `--repo PATH` selects the repository. Use `--agent codex` or `--agent claude` for one agent, and `--skill NAME` for one skill. A skill also installs the skills that it requires. `agent-skills uninstall` removes skills.

The installer copies each skill folder. It does not change a skill folder that differs from the packaged one, unless you add `--force`. It never changes a skill folder that is a link to another folder. It checks all folders before the first change, so a refusal changes nothing.

After an install, the installer warns about each command that a skill runs and that is not on `PATH`: `agent-skills`, `git`, and `python3`.

## Project notes

```sh
agent-skills notes --task "Fix the rounding in billing.py"
```

The command reads the first-parent git history before `HEAD`. It prefers the latest commits that change a file that the task names, and fills with the latest commits. It groups the commit titles by top-level folder, newest first, within 2,048 bytes. It writes nothing. Commit titles in the `project-commits` format make the notes more useful.

## Development

Run the tests from the repository root:

```sh
PYTHONPATH=agent-skills/src python3 -m unittest discover -s agent-skills/tests
```

In the memory harness repository, `make test` also runs them.

## The asd-ste100 skill

`src/agent_skills/skills/asd-ste100` is an adaptation for Codex of the [asd-ste100 skill](https://github.com/danyuchn/asd-ste100-skill) by Dustin Yuchen Teng. It keeps the MIT license of that skill in its `LICENSE` file. Copy it without changes, because the linters and formatters of this repository do not check it. Its text mentions the concise output rules of Honey. Agents that do not use Honey can ignore that sentence.
