# Learning replay plan

This plan measures MemConstruct in its intended use.
The agent works through real commits of one repository in date order.
MemConstruct learns from the agent's earlier tasks and gives that knowledge to later tasks.

## Why the current replays do not measure this

The repository replay of 2026-11-29 gives each task 60 records of earlier commit messages.
These records are a map of files that changed together. A real agent can read the same data with `git log`.
The written issues already name the files, the exports, and the signatures, so the file map adds little.
In the hidden-test run, both arms had the same accuracy, and MemConstruct used about 2% less uncached input.

MemConstruct targets a different kind of knowledge.
At the end of a task, the Stop hook asks the agent for a project convention, a business rule, or the cause of a failure.
A verifier must verify the claim before retrieval can deliver it.
None of the current replays exercises this loop.

The app repository of the replay has no store that we can replay.
Its MemConstruct store has 3 active records and 1 candidate.
Its Codex sessions cover only 2026-11-18 to 2026-11-29, and most user corrections in them are UI feedback that the e2e tests check.

## Evidence that earlier work matters

In the hidden-test run, all 6 attempts of task `027fcf3ef039` fail the same test.
The commit added that test, but the parent code already passes it.
The test enforces an earlier rule: migrations must also apply to old exercise IDs in saved user data.
The issue does not state the rule, because the rule is not part of the change.
An agent that broke this rule in an earlier task, and learned from the failure, could keep it in the next task.

12 of the 30 pilot tasks add tests that the parent code already passes.
The agents broke such a test in only 1 of these 12 tasks.
So most tasks do not depend on earlier rules, and the expected effect is small.
The plan uses all usable tasks to find enough dependent tasks.

## Design

### Tasks

Use all 92 usable commits of the screen as hidden-test tasks, in commit date order.
Prepare them with `--tests hidden` and write one issue for each task.
The issue describes only the behavior that the failing tests expect.
It does not describe rules that the parent code already satisfies.

### Arms

- **`learned`:** MemConstruct runs with its hooks and its MCP server. The store starts empty and continues across the tasks of one chain.
- **`off`:** The agent works without memory.

Each arm gets the same base, issue, budget, and model.

### Learning and verification

1. The agent solves the task in one turn.
2. The grader adds the hidden tests and records the verdict. This verdict is the task result.
3. The grader gives the agent one feedback turn with the names of the tests that fail. It does not give the test code.
4. The Stop hook asks the agent to submit what it learned.
5. The harness verifies a submitted memory only when the evidence holds. For a rule of a passed task, the hidden tests are the evidence. For the cause of a failure, the failing test names are the evidence.
6. A memory that the harness does not verify stays a candidate. Retrieval does not deliver it.

The feedback turn copies a real user who reports a broken behavior. The report shows its cost apart from the task cost.

### Chains and attempts

- Run 3 independent chains of the `learned` arm. Each chain runs the 92 tasks in date order with its own store.
- Run 3 attempts of the `off` arm for each task. These attempts are independent, so they run in parallel.

### Measures

- **Main measure:** the verified rate on the later half of each chain, tasks 47 to 92. Memory has the most content there.
- Verified rate on all tasks, with a percentile bootstrap over tasks.
- Uncached input for each verified fix. Report it without and with the learning turns.
- Repeat searches for each task.
- The memories that each chain submits, verifies, and delivers. For each delivered memory, record the earlier task that submitted it.
- Tasks where a delivered memory states the rule of a failing test in the `off` arm.

### Contamination check

The current check matches any output that contains the source repository path.
A dev server from that repository runs on this Mac, so `lsof` and `ps` output matches without a read.
Change the check to match commands that name the path, and file paths under it.

## Cost and time

- The runs have 552 task attempts, plus up to 276 learning turns.
- At the current rate of 75,000 uncached input tokens for each attempt, the task attempts use about 41 million uncached input tokens.
- A chain runs its tasks one at a time. With about 5 minutes for each task, a chain takes about 8 hours. The 3 chains and the `off` attempts can run at the same time.

## Order

1. Fix the contamination check.
2. Prepare the 92 tasks and write the 62 new issues. Review a sample of the issues.
3. Build the `learned` arm: a store that persists across tasks, the hooks, the feedback turn, and the verifier.
4. Run a pilot with one chain over the first 15 tasks. Check that the agent submits memories, that the verifier works, and that later tasks receive them.
5. Run the full comparison.

## Limits

- The repository is a small app. Its rules may not represent larger projects.
- One early wrong memory can harm many later tasks in a chain. The gate must stop it, and the report must show it.
- The verifier uses test results. It cannot verify a convention that no test checks.
