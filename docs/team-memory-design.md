# Design: team memory through git

Status: proposal, revision 2. No code exists for this design yet. An independent review of revision 1 found 12 problems against the code. This revision fixes each of them. The section "Review changes" at the end lists them.

## Goal

A team that works in one repository shares its verified records through git. Each member installs the harness once. After a member fetches the default branch, the next task of that member receives the new records.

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
- The hook runs on each prompt. It gives the agent the records as "Verified records" in `MEMORY_POLICY` (`src/project_memory/cli.py`).
- `project-memory install` writes the Codex hooks and the MCP config. The MCP config passes only the names of the settings in `FORWARDED`, not their values. No command exports or imports records.

## Decisions

1. Share verified records as text, not as the SQLite file. A binary file cannot merge, and the store holds the prompts of each member.
2. Import only from a trusted ref, not from `HEAD`. The default trusted ref is `origin/HEAD`. A line that reached that ref went through the review of the default branch. A member can check out an untrusted branch, so `HEAD` is not a confirmation.
3. The shared file at the trusted ref is the only source of a shared record. The local row of a shared record is a cache of the line. `Store` refuses every local change to that row.
4. Tasks, events, outcomes, costs, policy values, learned wording, and check commands stay local.
5. The guarded settings stay an opt-in profile. The default profile keeps lexical retrieval.

## The shared file

The file is `.memory/records.jsonl`. Each line holds one record as a JSON object. `share` keeps the lines in `id` order, so two new records rarely touch the same line.

| Field | Content |
|---|---|
| `id` | The first 16 hex digits of the SHA-256 of a canonical JSON array: `[kind, sorted scopes, stripped text, stripped example or null]`. The JSON has no spaces and uses UTF-8 text. |
| `kind` | One of the record kinds in `store.KINDS`. These are not the task kinds of `catalog.KINDS`. |
| `scopes` | Domain IDs from `.memory/domains.json`. |
| `text` | The claim, at most 2,000 characters. |
| `example` | The verified example, at most 320 characters, or `null`. A `rule` needs one. |
| `evidence` | The evidence of the claim, at most 4,000 characters. |
| `proof` | The verification proof, after `share` removes commands and paths. See "Security and privacy". |
| `submitted_at` | The commit at which the member submitted the record. The store records this commit, not the commit of the verification. It can be `unborn`, or a commit that a squash merge removes. |
| `status` | `active`, `superseded`, or `forgotten`. |
| `replaced_by` | The content ID of the replacement, for a `superseded` record. |

A record leaves the team by a status change, not by a removed line. Then each store can change its cache.

Limits: a line has at most 8,000 bytes, and the file has at most 2,000 lines. The import refuses a file that exceeds a limit, and `doctor` reports it.

Duplicate IDs: two members can verify the same claim. Then two lines have the same `id` and different proofs. The import keeps the first line in file order and reports the other lines in `doctor`. `share` refuses to add a line with an ID that the file already holds.

## Record lifecycle

1. A member records a candidate with `submit`, as now.
2. The member verifies it with `edit ... verify`, as now. The record is then active in the local store only.
3. The member runs `project-memory share <memory>`. The command prints the line and writes it into `.memory/records.jsonl`. It never commits.
4. The member commits the file and opens a pull request. A reviewer checks the claim, the example, and the evidence.
5. After the merge, each member fetches the default branch. The next task of that member imports the line.

To supersede or forget a shared record, a member runs `share` with the replacement or with `--forget`. The change goes through review again.

The author keeps the local row until the merge. On the first import that holds a line with the same content ID, the import links the local row to the line. It sets `shared_id` on that row and does not insert a second row. So the team decision reaches the author too. If the review rejects the line, the local row stays a local record.

## Import

`Store.import_shared()` runs in `hook` before `start`, only for a new task. A task has no events yet when its first prompt arrives. So the records do not change in the middle of a task. The policy state also depends on the number of active records.

1. Find the blob with `git rev-parse --verify -q <trusted ref>:.memory/records.jsonl`. No blob means an empty file. A missing ref, an unborn repository, and a detached `HEAD` also mean an empty file. The import never raises into the hook.
2. Compute the import key: the blob ID plus the SHA-256 of the catalog that `Store` loaded. Stop when the key equals the key of the last import. Most tasks end here.
3. Read the blob with `git cat-file blob`. Refuse the file if it exceeds a limit.
4. Check each line at this boundary: JSON, field types, the limits of `submit`, a known `store.KINDS` value, and the content ID. Skip an invalid line.
5. Drop each scope ID that the catalog does not contain. Use `["unknown"]` only when no ID remains. A later change of the catalog changes the import key, so the import runs again.
6. Check the `replaced_by` chains. A chain must end at a line in the file and must not have a cycle. Skip each line of a bad chain.
7. In one short `BEGIN IMMEDIATE` transaction, do two passes:
   - Pass 1: upsert each line by `shared_id`, or link a local row with the same content ID. For a new row, insert the `search` row before the example row. The `index_new_example` trigger only updates an existing `search` row.
   - Pass 2: set `replaced_by` from the content IDs. The foreign key on `replaced_by` needs the target row to exist.
8. In the same transaction, set `forgotten` on each shared row whose line the file no longer holds. Save the import key and the list of skipped lines with the reason for each.

The import is idempotent, so a retry or a second process changes nothing. Two processes take turns through the immediate transaction. A failure in the transaction changes nothing, and the next task tries again.

Branch switches and linked worktrees do not change the shared rows, because the trusted ref does not change with them. Only a fetch changes the trusted ref. The hook never fetches.

With hybrid retrieval, the import embeds no text inside the transaction. After the transaction, the hook embeds at most one batch of new active records. The hook has a 15-second timeout, and one embed request can take 8 seconds. Each later task embeds the next batch, and `index_vectors()` can embed the rest at once.

## Store changes

- Add a nullable column `memories.shared_id` with `CREATE UNIQUE INDEX` on it. Add a table `shared_imports(path TEXT PRIMARY KEY, import_key TEXT NOT NULL, skipped TEXT NOT NULL)`.
- Run the migration inside the existing `user_version` gate, at version 2, in `BEGIN IMMEDIATE`. Two processes that open an older store at once then do not both run `ALTER TABLE`.
- Refuse these operations on a row with a `shared_id`: `verify` again, `verify --replaces` of a shared row, `forget`, `restore`, `scope`, `pin`, and `unpin`. The error names `project-memory share` as the way to change the record.
- Leave shared rows out of the recall actions `consolidate` and `forget`. These actions change rows without a member.
- Record the source of an imported row in `proof`, for example `Shared record 3f2a... at origin/HEAD`. Keep the proof of the line in the evidence of the row.

These changes keep the verification and persistence rules in `Store`. The CLI and the hook only check their own input.

Payloads: `inspect` returns every column of `memories`, so the MCP `inspect` result gains `shared_id`. For an imported row, `task` is `null`. These are additive changes. The recall payload stays the same, because it names its fields.

## Security and privacy

- The trusted ref is the confirmation, so a protected default branch is a requirement. `doctor` warns when the trusted ref does not exist.
- `share` removes the check command from the proof. `project-memory check` writes a proof in the form `Exit code 0 from <command>`. `share` keeps only `Exit code 0 from a stored check`.
- `share` replaces each path in the home folder of the member with `~`. It refuses a line that still names a home folder, an email address, a private key, a token, or an assignment such as `password=`. A scan cannot find every secret, so the review stays necessary.
- Check commands never enter the file. An imported command would run code from another member on the next `recheck`.
- Prompts, events, outcomes, and learned wording stay local. These hold the words of each member.

## Installer profile

The guarded profile means these settings:

| Setting | Value |
|---|---|
| `MEMORY_CLASSIFIER` | `rules-modules` |
| `MEMORY_RETRIEVAL` | `hybrid` |
| `MEMORY_VECTOR_GUARD` | `on` |
| `MEMORY_ADAPTIVE_INITIAL` | `learned` (the default) |
| `MEMORY_ADAPTIVE_POLICY` | `ucb` (the default) |

`project-memory install --profile guarded` writes these values into the hook command. It also writes them into a `[mcp_servers.project_memory.env]` table, because `env_vars` passes only names. It adds `MEMORY_CLASSIFIER` to `FORWARDED`.

Before it writes anything, it does these checks:

1. It checks that the Python of the harness loads `sqlite-vec`. The macOS system Python cannot load SQLite extensions.
2. It checks that the Python of the harness loads the `laya` extra.
3. It names the two models, their sources, and their sizes, and it asks before it downloads them. `download-model` downloads only Laya now. The worker sets `HF_HUB_OFFLINE`, so it cannot download the embedder itself.
4. It checks that the worker answers an embed request.

If a check fails, the installer changes nothing and names the failed check. Without a worker, hybrid retrieval acts as lexical retrieval, so `doctor` reports a missing worker for this profile. The hook also catches the `RuntimeError` of `_open_vectors` and skips recall with a message.

The default profile stays as it is now.

## Compatibility

- An older store opens without a change in behavior. Without the shared file at the trusted ref, the import does nothing.
- The benchmarks create no shared file, so their results do not change.
- `make eval-retrieval` and the screens must give the same deliveries before and after the change.

## Tests

- Use raw CLI input for `share` and for the hook, as AGENTS.md requires.
- Cover an older store at `user_version` 1, and two processes that open it at once.
- Cover a retry, two concurrent imports, and an import that fails during the transaction.
- Cover a missing file, a missing ref, an unborn repository, and a detached `HEAD`. Each gives an empty import, and the hook still recalls local records.
- Cover an invalid line, a duplicate ID, an unknown scope, and a catalog change.
- Cover a chain with a cycle and a chain with a missing target.
- Cover an untrusted branch: its lines never enter retrieval.
- Cover the author: the import links the local row, and a later team `--forget` reaches it.
- Cover each refused operation on a shared row, and check that `consolidate` and `forget` skip shared rows.
- Cover project isolation: a shared file in one repository never changes the store of another repository.
- Check that `share` removes commands and home paths, and that it refuses a line with a secret.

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
- Does Claude Code need its own hook for the import?
- Is `origin/HEAD` the right trusted ref for each team, or must `install` ask for it?

## Review changes

| Finding of the review | Change in this revision |
|---|---|
| 1. The import trusted any `HEAD`, so an untrusted branch could inject records. | Import from a trusted ref, `origin/HEAD`. |
| 2. The author's row and the imported row were not linked. | The import links a local row with the same content ID. |
| 3. Other operations could still change a shared row. | `Store` refuses each change, and recall actions skip shared rows. |
| 4. The content ID left out the example and had no canonical form. | The ID hashes canonical JSON with the example. A rule handles duplicate IDs. |
| 5. Superseded chains could fail the foreign key or loop. | Check the chains, then insert in two passes. |
| 6. A missing file or an unborn repository raised and stopped recall. | Use `git rev-parse --verify -q`. No blob means an empty file. |
| 7. Unknown scopes broke `scope_ids`, and catalog changes did not import again. | Drop unknown IDs. The import key includes the catalog. |
| 8. The proof held check commands and home paths, and the name `revision` did not match its content. | `share` removes both. The field is now `submitted_at`. |
| 9. The migration could race, the upsert had no unique index, and payloads changed. | Use the `user_version` gate and a unique index. Name the payload changes. |
| 10. The installer profile had no way to set values or download the embedder. | List the values, write them into the hook and the MCP env table, and download both models. |
| 11. Records could change in the middle of a task, and the first embed could exceed the hook timeout. | Import only for a new task. Embed one batch per task. |
| 12. Diagnostics, the confirmation step, and `KINDS` were not defined. | `shared_imports` stores skipped lines. `share` never commits. The kind uses `store.KINDS`. |
