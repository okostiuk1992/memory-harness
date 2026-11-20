# Memory harness

Keep project memory scoped to its Git repository. Linked worktrees share the same store.
Keep a memory out of retrieval until a verifier or the user confirms it.

## Development

For a substantial change, identify the affected entry points and checks before editing.
Use the read-only `explorer` role for a bounded investigation when delegation is authorized.
Run `.venv/bin/python -m unittest discover -s tests -v` for code changes.
For benchmark changes, also run the affected evaluation against temporary project stores.
After validation, use the read-only `reviewer` role when delegation is authorized.
Confirm each finding against the source. Rerun affected checks after a fix.

## Writing

Use ASD-STE100 guidance for technical English. On this Mac, read `~/.codex/skills/asd-ste100/SKILL.md` before writing.
Use active voice, complete sentences, and one instruction per sentence.
Limit procedural sentences to 20 words and descriptive sentences to 25 words when meaning permits.
Keep temporary investigation notes and transcripts out of Git.
