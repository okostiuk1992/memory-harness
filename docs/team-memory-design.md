# Design: team memory through git

Status: proposal. No code exists for this design yet.

## Goal

A team that works in one repository shares its verified records through git. Each member installs the harness once. After a merge, every member gets the new records in the first lookup of the next task.

The design also adds an installer profile for the guarded settings, `harness-filenames+minilm-l6-guarded`. That profile stays optional.

## Why

- Memory helped when the same kinds of work repeat in one project. The live 100-task run on a synthetic project passed 100 of 100 tasks in one store.
- Memory did not help on single bugs in unfamiliar repositories. On VibeMemBench, no arm beat no memory by a measurable amount.
- A team repeats more work than one person does. So a shared store gives more repeats to each member.
- All evidence for the guarded settings comes from synthetic suites. A team pilot can give the first evidence from a real repository.

## Current state

- `.memory/domains.json` holds the domain catalog. It is in the repository, so the team already shares it.
- Each member has a private SQLite store in `~/.local/state/project-memory/<digest>`. The digest is the hash of the local path of the git common directory. So two machines never use the same store.
- Records have four states: `candidate`, `active`, `superseded`, and `forgotten`. Only `active` records enter retrieval. `Store.edit(..., "verify")` makes a record active, and it needs proof.
- `project-memory install` writes the Codex hooks and config. `download-model` and `worker` run the embedder. No command exports or imports records.

## Decisions

1. Share verified records as text, not as the SQLite file. A binary file cannot merge, and the store holds the prompts of each member.
2. A committed line is the team confirmation. The import reads the file at `HEAD`, not the working tree. When the team protects the default branch, a line arrives only after review.
3. The shared file is the only source of a shared record. The local row of a shared record is a cache of the line.
4. Tasks, events, outcomes, costs, policy values, learned wording, and check commands stay local.
5. The guarded settings stay an opt-in profile. The default profile keeps lexical retrieval.

## The shared file

The file is `.memory/records.jsonl`. Each line holds one record as a JSON object. `share` keeps the lines in `id` order, so two new records rarely touch the same line.

| Field | Content |
|---|---|
| `id` | The first 16 hex digits of the SHA-256 of `kind`, `scopes`, and `text`. Local row IDs differ on each machine, so the file uses this content ID. |
| `kind` | One of the record kinds in `KINDS`. |
| `scopes` | Domain IDs from `.memory/domains.json`. |
| `text` | The claim, at most 2,000 characters. |
| `example` | The verified example, at most 320 characters, or `null`. A `rule` needs one. |
| `evidence` | The evidence of the claim, at most 4,000 characters. |
| `proof` | The verification proof from `Store.edit`. |
| `revision` | The commit at which the member verified the record. |
| `status` | `active`, `superseded`, or `forgotten`. |
| `replaced_by` | The content ID of the replacement, for a `superseded` record. |

The file holds no names and no email addresses. The git history already records the author of each line.

A record leaves the team by a status change, not by a deleted line. Then each store can change its cache.

## Record lifecycle

1. A member records a candidate with `submit`, as now.
2. The member verifies it with `edit ... verify`, as now. The record is then active in the local store only.
3. The member runs `project-memory share <memory>`. The command writes the line into `.memory/records.jsonl`.
4. The member commits the file and opens a pull request. A reviewer checks the claim and the evidence.
5. After the merge, each store imports the line at the next hook call.

To supersede or forget a shared record, a member runs `share` with the replacement or with `--forget`. The change goes through review again.

## Import

`Store.import_shared()` runs at the start of `hook`, before `start`.

1. Read `.memory/records.jsonl` at `HEAD` with `git show`. Compute its SHA-256.
2. Stop when the hash equals the hash of the last import. Most hook calls end here.
3. Check each line at this boundary. Skip an invalid line, and report it in `doctor`. An invalid line never stops the hook.
4. Map each scope that the catalog does not contain to `unknown`.
5. In one short `BEGIN IMMEDIATE` transaction, upsert each record by its content ID.
6. A shared row that the file at `HEAD` does not contain becomes `forgotten`. It returns to `active` when the line returns.
7. Save the hash of the import in the same transaction.

The import is idempotent, so a retry or a second process changes nothing. Two processes take turns through the immediate transaction.

With hybrid retrieval, the import embeds no text inside the transaction. `index_vectors()` embeds the new active records after the import, outside the transaction.

A branch switch changes the file at `HEAD`. The next import then makes the store match that branch. Linked worktrees share one store, so the last import wins until the next hook call in the other worktree.

## Store changes

- Add a nullable column `memories.shared_id`. Older stores get it through `ALTER TABLE`. A local record keeps `NULL`.
- Add a table `shared_imports(path TEXT PRIMARY KEY, sha256 TEXT NOT NULL)`.
- `Store.edit` refuses `forget`, `restore`, and `scope` on a shared row. The error names `project-memory share` as the way to change the record.
- Retrieval reads shared rows and local rows the same way. The tool payloads stay the same.

These changes keep the verification and persistence rules in `Store`. The CLI and the hook only check their own input.

## Security and privacy

- `share` shows the full line and asks for a confirmation before it writes the file.
- `share` scans the line for secrets: private keys, tokens, and assignments such as `password=`. It refuses a line that matches. A scan cannot find every secret, so the review stays necessary.
- Check commands never enter the file. An imported command would run code from another member on the next `recheck`.
- Prompts, events, outcomes, and learned wording stay local. These hold the words of each member.

## Installer profile

`project-memory install --profile guarded` adds the guarded settings to the hook environment. Before it writes anything, it does these checks:

1. It checks that the Python of the harness loads `sqlite-vec`. The macOS system Python cannot load SQLite extensions.
2. It checks that the Python of the harness loads the `laya` extra.
3. It names the model, its source, and its size, and it asks before `download-model`.
4. It checks that the worker answers an embed request.

If a check fails, the installer changes nothing and names the failed check. Without a worker, hybrid retrieval acts as lexical retrieval. So `doctor` also reports a missing worker for this profile.

The default profile stays as it is now.

## Compatibility

- An older store opens without a change in behavior. Without `.memory/records.jsonl`, the import does nothing.
- The benchmarks create no shared file, so their results do not change.
- `make eval-retrieval` and the screens must give the same deliveries before and after the change.

## Tests

- Use raw CLI input for `share` and for the hook, as AGENTS.md requires.
- Cover an older store without the new column and table.
- Cover a retry, two concurrent imports, and an import that fails during the transaction.
- Cover an invalid line, an unknown scope, a status change, and a branch switch.
- Cover project isolation: a shared file in one repository never changes the store of another repository.
- Check that `share` refuses a line with a secret and never writes a check command.

## Pilot

1. Select one team repository that has a domain catalog and work that repeats.
2. Run shared memory against no memory, at the same time and in alternate order.
3. Run each arm at least 3 times per task.
4. Report verified successes, uncached input per verified success, and repeat searches.
5. In the same pilot, compare the guarded profile with the default profile.

Each live run needs the approval of the user.

## Open questions

- Who reviews a record, and what does a reviewer check?
- Must a shared `rule` have a stored check command on the machine of its author?
- How large can the file get before the import needs a limit or pruning?
- Does Claude Code need its own hook for the import?
