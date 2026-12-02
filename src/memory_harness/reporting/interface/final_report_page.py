"""Assemble the final report page from its sections."""

from memory_harness.reporting.domain.report_inputs import ReportInputs
from memory_harness.reporting.interface.external_sections import (
    external_section,
    phase7_section,
    phase9_section,
    phase10_section,
    sdebench_section,
    stage_a_section,
)
from memory_harness.reporting.interface.leaderboard_sections import (
    decisions,
    leaderboard_section,
)
from memory_harness.reporting.interface.live_sections import (
    impact_section,
    live_section,
    live_summary_section,
)
from memory_harness.reporting.interface.report_html import CSS, JS, esc, pending
from memory_harness.reporting.interface.screen_sections import (
    index_section,
    policy_section,
    qualifier_section,
    retrieval_section,
)
from memory_harness.reporting.interface.tool_sections import tools_section


def render(inputs: ReportInputs) -> str:
    boards, stage_a = inputs.boards, inputs.stage_a
    live, external = inputs.live, inputs.external
    stages = [
        (
            "Live coding evaluation",
            "ok" if inputs.coding_present else "pending",
            "5 configurations × 14 live Codex tasks, with memory off",
        ),
        ("Labeled fixture", "ok", "133 records, 352 queries, 150 prompts"),
        (
            "Model-free screens",
            "ok",
            "Lexical, FTS5, TF-IDF, shipped modes, module-name qualifier",
        ),
        (
            "Model screens",
            "ok" if inputs.models_present else "pending",
            "Embedders, hybrids, reranker, Laya, local LLM",
        ),
        (
            "Leaderboard",
            "ok" if inputs.ledger else "pending",
            "Every configuration tried, ranked on dev with guardrails",
        ),
        ("Vector indexes", "ok", "6 backends at 133, 10,000, and 50,000 records"),
        ("Policy simulation", "ok", "8 variants × 4 assumption sets × 10 seeds"),
        (
            "Paired live runs",
            "part" if live else "pending",
            f"{len(live)} early comparisons" if live else "Needs quota approval",
        ),
        (
            "Other memory systems",
            "part" if stage_a or external else "pending",
            f"Stage A: {len(stage_a['common_cases'])} VibeMemBench cases, arms {', '.join(stage_a['arms'])}"
            if stage_a
            else f"{len(external)} early VibeMemBench runs"
            if external
            else "After freeze",
        ),
    ]

    words = {"ok": "Done", "part": "Partial", "pending": "Pending"}
    status = "".join(
        f'<tr><td>{esc(a)}</td><td class="l"><span class="badge {b}">{words[b]}</span></td><td class="l">{esc(c)}</td></tr>'
        for a, b, c in stages
    )
    model_card = (
        ""
        if inputs.models_present
        else pending(
            "Model screens",
            "Embedders, the hybrid and reranker arms, Laya, and the local LLM run on the Mac. Their results replace the built-in tables in this section.",
            'make screen-models SCREEN_ARGS="--device mps --laya --laya-model .model --llm-url http://127.0.0.1:8080/v1"',
        )
    )

    sections = [
        ("impact", "Impact"),
        ("tools", "Tool effects"),
        ("status", "Status"),
        ("decisions", "Decisions"),
        ("leaderboard", "Leaderboard"),
        ("retrieval", "Retrieval"),
        ("qualifiers", "Qualifiers"),
        ("indexes", "Indexes"),
        ("policy", "Policy"),
        ("live", "Live runs"),
        ("external", "Other systems"),
        ("limits", "Limits"),
    ]
    nav = " · ".join(f'<a href="#{k}">{esc(v)}</a>' for k, v in sections)

    return f"""<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Project memory: component study</title><style>{CSS}</style></head><body><div class="viz-root"><main>
<button class="toggle" id="theme" type="button">Light / dark</button>
<h1>Project memory: component study</h1>
<p class="meta">Generated {inputs.generated_at:%Y-%m-%d %H:%M} UTC · commit {esc(inputs.commit)} · fixture {esc(inputs.retrieval["protocol"]["fixture_sha256"][:12])}</p>
<p>This report tracks how the project memory system improves correctness, token cost, and speed for Codex, which
combination of store, embedder, qualifier, and policy does that best, and how it compares with other memory systems. Each
section names its source. Simulated results are labeled.</p>
<nav class="nav">{nav}</nav>
{impact_section(inputs.impact, live)}
{tools_section(boards)}
<h2 id="status">Status</h2><div class="card"><table><thead><tr><th>Stage</th><th style="text-align:left">State</th>
<th style="text-align:left">Scope</th></tr></thead><tbody>{status}</tbody></table></div>
{decisions(boards, inputs.decision_picks, inputs.chosen)}
{leaderboard_section(boards)}
<h2 id="evidence">Component evidence</h2>
<p>The sections below hold the detail behind the leaderboard: retrieval finalists and query types, qualifier
finalists, vector indexes, and the policy simulation.</p>
{retrieval_section(inputs.retrieval, inputs.retrieval_source, boards, model_card)}
{qualifier_section(inputs.qualifier, inputs.retrieval, inputs.qualifier_source)}
{index_section(inputs.indexes)}
{policy_section(inputs.policy)}
<h2 id="live">Live run details</h2>
{live_summary_section(inputs.pooled)}
{f"<details><summary>Show the measure tables of each paired Codex run</summary>{live_section(live)}</details>" if live else live_section(live)}
<h2 id="external">Comparison with other memory systems</h2>{stage_a_section(stage_a)}
<h3>Phase 7: the notes with the frozen recall</h3>{phase7_section(inputs.phase7)}
<h3>Phase 9: notes from the git history</h3>{phase9_section(inputs.phase9)}
<h3>Phase 10: the git-notes-memory package</h3>{phase10_section(inputs.phase10)}
<h3>sde-bench: memory-off, BM25, Hindsight, and MemConstruct</h3>{sdebench_section(boards.sdebench if boards else [], inputs.b2)}
{f"<details><summary>Show the early VibeMemBench runs with Hindsight</summary>{external_section(external)}</details>" if external else ""}
<h2 id="limits">Method and limits</h2><ul>
<li>The live coding evaluation ran each task once per configuration. Paired intervals come from <code>results/coding/bootstrap.json</code>.</li>
<li>The fixture is synthetic. Its module names match domain IDs, which favors module-name evidence. Real repositories need a live check.</li>
<li>Offline differences are paired by query. Their 95% intervals come from a percentile bootstrap with 10,000 resamples.</li>
<li>Tuning uses the dev split. A configuration advances only after the test split and a second fixture seed confirm it.</li>
<li>Index timings come from the host that ran <code>vector_indexes.py</code>, with random vectors.</li>
<li>The policy results come from a model of the agent. Paired live runs must confirm them.</li>
<li>Stage A makes one attempt per case and arm. Its VibeMemBench bases have no domain catalog, so the frozen arm uses keyword recall and the policy only. The catalog arm adds a generated catalog that no person reviewed.</li>
<li>Stage A runs the containers without network, and the upstream evaluator uses the host network. Two cases need network and stay out.</li></ul>
<p class="note">Regenerate with <code>make final-report</code>. Plan: <code>docs/claude-code-plan.md</code>.</p>
</main></div><div id="tip" hidden></div><script>{JS}</script></body></html>"""
