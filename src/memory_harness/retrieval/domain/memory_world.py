"""Generate labeled fixtures for offline screens of memory components.

The world has three projects. Each project has a domain catalog and verified records.
Topics recur across domains, so a topic alone is often ambiguous. Each topic has
paraphrases that share no informative word with its records. The fixtures label every
retrieval query and every qualifier prompt. They contain no model output.

Version 2 adds harder lookups. In a rank-two query, a note without the value outranks
the needed rule. In a split query, the fact needs a rule and its exception.

The text is synthetic. It tests ranking and labeling behavior under stated conditions.
It does not replace live Codex runs or external benchmarks.
"""

import hashlib
import json
import random
import re
from collections.abc import Callable
from typing import Any

# Return the words of a text that count as retrieval evidence.
Informative = Callable[[str], set[str]]

VERSION = 1
RANK_TWO_VERSION = 2
VERSIONS = (VERSION, RANK_TWO_VERSION)
SEED = 2026

# Each domain has catalog fields and a paraphrase that avoids its name and aliases.
PROJECTS: dict[str, list[dict[str, Any]]] = {
    "commerce": [
        {
            "id": "billing",
            "name": "Billing",
            "aliases": ["invoice", "invoicing"],
            "description": "Customer invoices, charges, and payment collection",
            "paraphrase": "charging shoppers for their orders",
        },
        {
            "id": "refunds",
            "parent": "billing",
            "name": "Refunds",
            "aliases": ["refund"],
            "description": "Money returned to customers",
            "paraphrase": "giving shoppers their money back",
        },
        {
            "id": "subscriptions",
            "parent": "billing",
            "name": "Subscriptions",
            "aliases": ["subscription", "plans"],
            "description": "Recurring plans and renewals",
            "paraphrase": "the monthly membership program",
        },
        {
            "id": "shipping",
            "name": "Shipping",
            "aliases": ["delivery", "deliveries"],
            "description": "Parcel dispatch and carriers",
            "paraphrase": "getting parcels to shoppers",
        },
        {
            "id": "returns",
            "parent": "shipping",
            "name": "Returns",
            "aliases": ["rma"],
            "description": "Items that customers send back",
            "paraphrase": "goods that shoppers mail back to us",
        },
        {
            "id": "inventory",
            "name": "Inventory",
            "aliases": ["stock"],
            "description": "Goods on hand in the warehouse",
            "paraphrase": "how many units sit on the warehouse shelves",
        },
        {
            "id": "support",
            "name": "Support",
            "aliases": ["helpdesk", "tickets"],
            "description": "Customer help requests",
            "paraphrase": "answering shopper questions and complaints",
        },
        {
            "id": "compliance",
            "name": "Compliance",
            "aliases": ["audit"],
            "description": "Regulatory record keeping",
            "paraphrase": "staying within the law and regulator rules",
        },
    ],
    "clinic": [
        {
            "id": "appointments",
            "name": "Appointments",
            "aliases": ["booking", "bookings"],
            "description": "Patient visit scheduling",
            "paraphrase": "when patients come in to see a doctor",
        },
        {
            "id": "billing",
            "name": "Billing",
            "aliases": ["invoice", "claims"],
            "description": "Patient invoices and insurance claims",
            "paraphrase": "charging patients and their insurers",
        },
        {
            "id": "prescriptions",
            "name": "Prescriptions",
            "aliases": ["rx", "medication"],
            "description": "Medicine orders written by doctors",
            "paraphrase": "the drugs a doctor orders for a patient",
        },
        {
            "id": "records",
            "name": "Records",
            "aliases": ["chart", "charts"],
            "description": "Patient medical history",
            "paraphrase": "the stored history of each patient",
        },
        {
            "id": "staffing",
            "name": "Staffing",
            "aliases": ["shifts", "rota"],
            "description": "Nurse and doctor work schedules",
            "paraphrase": "who is on duty on the ward each week",
        },
        {
            "id": "notifications",
            "parent": "appointments",
            "name": "Notifications",
            "aliases": ["reminders", "sms"],
            "description": "Messages sent to patients",
            "paraphrase": "texts and emails that patients receive",
        },
    ],
    "museum": [
        {
            "id": "loans",
            "name": "Loans",
            "aliases": ["loan", "courier"],
            "description": "Objects lent to other institutions",
            "paraphrase": "pieces we lend to other galleries",
        },
        {
            "id": "conservation",
            "name": "Conservation",
            "aliases": ["preservation"],
            "description": "Care and repair of objects",
            "paraphrase": "keeping old pieces from decaying",
        },
        {
            "id": "exhibitions",
            "name": "Exhibitions",
            "aliases": ["gallery", "shows"],
            "description": "Displays open to visitors",
            "paraphrase": "what visitors see on the walls",
        },
        {
            "id": "security",
            "name": "Security",
            "aliases": ["guards", "alarms"],
            "description": "Protection of the building and objects",
            "paraphrase": "keeping thieves away from the pieces",
        },
        {
            "id": "education",
            "name": "Education",
            "aliases": ["tours", "workshops"],
            "description": "Visitor learning programs",
            "paraphrase": "classes and walks for school groups",
        },
    ],
}

# Each paraphrase avoids the topic words, the unit, and the identifier parts.
TOPICS: list[dict[str, Any]] = [
    {
        "phrase": "settlement window",
        "unit": "days",
        "paraphrases": ["how long before funds are paid out", "the payout delay"],
    },
    {
        "phrase": "rounding quantum",
        "unit": "cents",
        "paraphrases": [
            "the increment that amounts snap to",
            "the smallest step for totals",
        ],
    },
    {
        "phrase": "grace period",
        "unit": "hours",
        "paraphrases": [
            "how long lateness is tolerated",
            "the leeway before penalties",
        ],
    },
    {
        "phrase": "batch size",
        "unit": "items",
        "paraphrases": ["how many entries go into one run", "the chunk count per job"],
    },
    {
        "phrase": "retry limit",
        "unit": "attempts",
        "paraphrases": [
            "how many times a failed call is repeated",
            "the cap on repeated tries",
        ],
    },
    {
        "phrase": "approval threshold",
        "unit": "dollars",
        "paraphrases": [
            "the amount above which a manager signs off",
            "the cutoff that needs a supervisor",
        ],
    },
    {
        "phrase": "escalation delay",
        "unit": "minutes",
        "paraphrases": [
            "the wait before an issue goes to a senior person",
            "how soon a case is handed upward",
        ],
    },
    {
        "phrase": "retention horizon",
        "unit": "months",
        "paraphrases": [
            "how long data is kept before deletion",
            "the keep-for duration",
        ],
    },
    {
        "phrase": "label prefix",
        "unit": "characters",
        "paraphrases": [
            "the code at the start of each tag",
            "the leading letters on stickers",
        ],
    },
    {
        "phrase": "reminder interval",
        "unit": "days",
        "paraphrases": [
            "how often a nudge goes out",
            "the spacing between follow-up messages",
        ],
    },
    {
        "phrase": "credit ceiling",
        "unit": "dollars",
        "paraphrases": [
            "the most an account may owe",
            "the maximum allowed balance owed",
        ],
    },
    {
        "phrase": "sampling rate",
        "unit": "percent",
        "paraphrases": [
            "the share of cases that get spot-checked",
            "what fraction is reviewed by hand",
        ],
    },
    {
        "phrase": "temperature limit",
        "unit": "degrees",
        "paraphrases": ["the warmest allowed storage", "how hot the room may get"],
    },
    {
        "phrase": "humidity alarm",
        "unit": "percent",
        "paraphrases": [
            "the moisture level that triggers a warning",
            "the dampness alert point",
        ],
    },
    {
        "phrase": "queue timeout",
        "unit": "seconds",
        "paraphrases": [
            "how long waiting work may sit idle",
            "the idle cutoff for pending jobs",
        ],
    },
    {
        "phrase": "discount cap",
        "unit": "percent",
        "paraphrases": [
            "the largest price reduction allowed",
            "the deepest markdown permitted",
        ],
    },
    {
        "phrase": "weight limit",
        "unit": "kilograms",
        "paraphrases": ["the heaviest parcel accepted", "the maximum mass per package"],
    },
    {
        "phrase": "session expiry",
        "unit": "minutes",
        "paraphrases": ["how long a login stays valid", "the sign-in lifetime"],
    },
    {
        "phrase": "backup frequency",
        "unit": "hours",
        "paraphrases": [
            "how often copies of the data are made",
            "the snapshot cadence",
        ],
    },
    {
        "phrase": "overbooking margin",
        "unit": "slots",
        "paraphrases": ["how many extra places may be sold", "the oversell allowance"],
    },
    {
        "phrase": "handling fee",
        "unit": "dollars",
        "paraphrases": ["the charge added for processing", "the processing surcharge"],
    },
    {
        "phrase": "cooldown period",
        "unit": "minutes",
        "paraphrases": [
            "the pause required between two actions",
            "the rest gap before repeating",
        ],
    },
]
TOPICS_PER_DOMAIN = 5
RULE_TEMPLATES = (
    "{Domain} {topic} is {value} {unit}.",
    "The {topic} for {domain} is {value} {unit}.",
    "Use a {topic} of {value} {unit}.",
    "{Topic} must not exceed {value} {unit} in {domain}.",
)
QUERY_VERBS = ("Fix", "Implement", "Update", "Check")
NO_MEMORY_PROMPTS = (
    "Fix the typo in the README heading.",
    "Rename the variable `tmp` in `utils.py` to `buffer`.",
    "Add a docstring to `log()` in `logging_helper.py`.",
    "Sort the imports in `setup.py`.",
    "Update the copyright year in the license header.",
    "Remove the unused import from `helpers.py`.",
)
EXPLICIT_KIND = {
    "fix": "Fix the {topic} for {target}.",
    "feature": "Add a {topic} setting for {target}.",
    "refactor": "Refactor the {topic} code for {target}.",
    "test": "Test the {topic} boundaries for {target}.",
    "documentation": "Document how the {topic} works for {target}.",
}
IMPLICIT_KIND = {
    "fix": "Since the last release, {target} shows the wrong {topic}.",
    "feature": "Staff should be able to change the {topic} for {target} themselves.",
    "refactor": "The {topic} logic for {target} is copied into three modules. Merge the copies without changing behavior.",
    "test": "Nothing checks what happens at the {topic} edges for {target}. Cover the boundary cases.",
    "documentation": "New hires keep asking how the {topic} works for {target}. Write it up for the wiki.",
    "other": "Look into why {target} jobs slow down at night.",
}
# These tasks touch a topic and a domain but need no rule value.
RELATED_NO_MEMORY = (
    "Rename `{fn}()` to `{fn}_value()` in `{module}.py` and update its callers.",
    "Add type hints to `{fn}()` in `{module}.py`.",
    "Move `{fn}()` from `{module}.py` into a new module without changing behavior.",
)
DOMAIN_STYLES = ("name", "alias", "paraphrase", "file", "none", "multi")
# A rank-two query and its note share a context word that the needed rule does not have.
# No context word is a domain name or alias.
RANK_TWO_CONTEXTS = ("export", "dashboard", "nightly", "archive", "mobile")
RANK_TWO_NOTE = "The {domain} {topic} screen moved to the {context} page after the {context} redesign."
RANK_TWO_QUERY = "{verb} the {topic} for {Domain} on the {context} page."
SPLIT_EXCEPTION = "During the {context} run, the {domain} {topic} doubles."
SPLIT_QUERY = "{verb} the {topic} for {Domain} during the {context} run."


def identifier(phrase: str) -> str:
    return re.sub(r"\W+", "_", phrase).strip("_")


def reference(rng: random.Random, used: set[str]) -> str:
    while True:
        ref = "".join(rng.choice("ABCDEFGHJKLMNPQRSTUVWXYZ") for _ in range(2))
        ref += str(rng.randrange(1000, 9999))
        if ref not in used:
            used.add(ref)
            return ref


def split_of(key: str) -> str:
    # A stable hash keeps a record and all of its queries in one split.
    return (
        "dev" if int(hashlib.sha256(key.encode()).hexdigest(), 16) % 5 < 2 else "test"
    )


def catalog(project: str) -> dict[str, Any]:
    fields = ("id", "name", "aliases", "description", "parent")
    domains = [{k: d[k] for k in fields if k in d} for d in PROJECTS[project]]
    return {"version": 1, "domains": domains}


def rank_two_cases(
    rules: list[tuple[dict[str, Any], dict[str, Any], dict[str, Any]]],
    rng: random.Random,
    used: set[str],
    first_id: int,
    first_query: int,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Return a rank-two case and a split case for each domain of one project."""
    records: list[dict[str, Any]] = []
    queries: list[dict[str, Any]] = []
    by_domain: dict[
        str, list[tuple[dict[str, Any], dict[str, Any], dict[str, Any]]]
    ] = {}
    for rule in rules:
        by_domain.setdefault(rule[1]["id"], []).append(rule)

    for domain_rules in by_domain.values():
        for style, (record, domain, topic) in zip(
            ("rank_two", "split"), rng.sample(domain_rules, 2)
        ):
            context = rng.choice(RANK_TWO_CONTEXTS)
            words = {
                "verb": rng.choice(QUERY_VERBS),
                "Domain": domain["name"],
                "domain": domain["name"].lower(),
                "topic": topic["phrase"],
                "context": context,
            }
            note = RANK_TWO_NOTE if style == "rank_two" else SPLIT_EXCEPTION
            # The store verifies a rule only with a concrete example.
            ref = None if style == "rank_two" else reference(rng, used)
            added = {
                "id": first_id + len(records),
                "project": record["project"],
                "kind": "pitfall" if style == "rank_two" else "rule",
                "scopes": list(record["scopes"]),
                "text": note.format(**words),
                "example": f"{ref}: the {context} run doubles it." if ref else None,
                "topic": topic["phrase"],
                "ref": ref,
            }
            records.append(added)
            text = (RANK_TWO_QUERY if style == "rank_two" else SPLIT_QUERY).format(
                **words
            )
            expected = (
                [record["id"]]
                if style == "rank_two"
                else sorted([record["id"], added["id"]])
            )
            queries.append(
                {
                    "id": f"q{first_query + len(queries):04d}",
                    "project": record["project"],
                    "type": style,
                    "split": split_of(f"{style}:{record['ref']}"),
                    "text": text,
                    "expected": expected,
                    "shared_topic": False,
                }
            )
    return records, queries


def build(
    informative: Informative, seed: int = SEED, version: int = VERSION
) -> dict[str, Any]:
    """Return the fixture for the seed. informative() returns the words that count as evidence.

    The store defines these words, so the caller supplies the function.
    Version 2 keeps each record and query of version 1 and adds the rank-two cases.
    """
    if version not in VERSIONS:
        raise ValueError(f"Unknown memory world version {version}.")
    rng = random.Random(seed)
    project_rules: dict[
        str, list[tuple[dict[str, Any], dict[str, Any], dict[str, Any]]]
    ] = {}
    used: set[str] = set()
    records: list[dict[str, Any]] = []
    queries: list[dict[str, Any]] = []
    prompts: list[dict[str, Any]] = []
    next_id = 1

    for project, domains in PROJECTS.items():
        by_id = {d["id"]: d for d in domains}
        rules: list[tuple[dict[str, Any], dict[str, Any], dict[str, Any]]] = []
        for domain in domains:
            for topic in rng.sample(TOPICS, TOPICS_PER_DOMAIN):
                value = rng.randrange(2, 98)
                ref = reference(rng, used)
                template = rng.choice(RULE_TEMPLATES)
                text = template.format(
                    Domain=domain["name"],
                    domain=domain["name"].lower(),
                    Topic=topic["phrase"].capitalize(),
                    topic=topic["phrase"],
                    value=value,
                    unit=topic["unit"],
                )
                record = {
                    "id": next_id,
                    "project": project,
                    "kind": "rule",
                    "scopes": [domain["id"]],
                    "text": text,
                    "example": f"{ref}: {value} {topic['unit']} applies.",
                    "topic": topic["phrase"],
                    "ref": ref,
                }
                next_id += 1
                records.append(record)
                rules.append((record, domain, topic))

            for kind, text in (
                (
                    "procedure",
                    f"Run `make seed-{domain['id']}` before you change {domain['name']} code.",
                ),
                (
                    "pitfall",
                    f"The {domain['name']} cache keeps old values until the worker restarts.",
                ),
            ):
                records.append(
                    {
                        "id": next_id,
                        "project": project,
                        "kind": kind,
                        "scopes": [domain["id"]],
                        "text": text,
                        "example": None,
                        "topic": None,
                        "ref": None,
                    }
                )
                next_id += 1

        project_rules[project] = rules
        shared: dict[str, set[str]] = {}
        for record, domain, topic in rules:
            shared.setdefault(topic["phrase"], set()).add(domain["id"])

        for record, domain, topic in rules:
            split = split_of(record["ref"])
            verb = rng.choice(QUERY_VERBS)
            styles = ["id", "named", "paraphrase", "file"]
            if domain.get("aliases"):
                styles.append("alias")

            for style in rng.sample(styles, 3):
                if style == "id":
                    text = f"{verb} the handling for case {record['ref']}."
                elif style == "named":
                    text = f"{verb} the {topic['phrase']} for {domain['name']}."
                elif style == "alias":
                    text = f"{verb} the {topic['phrase']} in the {rng.choice(domain['aliases'])} code."
                elif style == "file":
                    text = f"{verb} `{identifier(topic['phrase'])}()` in `{domain['id']}.py`."
                else:
                    text = f"{verb} {rng.choice(topic['paraphrases'])} for {domain['paraphrase']}."
                    overlap = informative(text) & informative(
                        record["text"] + " " + record["example"]
                    )
                    if overlap - {verb.lower()}:
                        raise AssertionError(
                            f"Paraphrase shares words {overlap}: {text}"
                        )

                queries.append(
                    {
                        "id": f"q{len(queries) + 1:04d}",
                        "project": project,
                        "type": style,
                        "split": split,
                        "text": text,
                        "expected": [record["id"]],
                        "shared_topic": len(shared[topic["phrase"]]) > 1,
                    }
                )

        for _ in range(12):
            (a, da, ta), (b, db, tb) = rng.sample(rules, 2)
            if da["id"] == db["id"]:
                continue
            queries.append(
                {
                    "id": f"q{len(queries) + 1:04d}",
                    "project": project,
                    "type": "multi",
                    "split": split_of(a["ref"] + b["ref"]),
                    "text": f"Combine the {ta['phrase']} for {da['name']} with the {tb['phrase']} for {db['name']} in one report.",
                    "expected": sorted([a["id"], b["id"]]),
                    "shared_topic": False,
                }
            )

        for index, (record, domain, topic) in enumerate(rules[::TOPICS_PER_DOMAIN]):
            text = RELATED_NO_MEMORY[index % len(RELATED_NO_MEMORY)].format(
                fn=identifier(topic["phrase"]), module=domain["id"]
            )
            queries.append(
                {
                    "id": f"q{len(queries) + 1:04d}",
                    "project": project,
                    "type": "none_related",
                    "split": split_of("none:" + record["ref"]),
                    "text": text,
                    "expected": [],
                    "shared_topic": False,
                }
            )

        for index, text in enumerate(NO_MEMORY_PROMPTS):
            queries.append(
                {
                    "id": f"q{len(queries) + 1:04d}",
                    "project": project,
                    "type": "none",
                    "split": "dev" if index < 2 else "test",
                    "text": text,
                    "expected": [],
                    "shared_topic": False,
                }
            )

        for index in range(50):
            record, domain, topic = rules[rng.randrange(len(rules))]
            style = DOMAIN_STYLES[index % len(DOMAIN_STYLES)]
            explicit = index % 2 == 0
            kinds = EXPLICIT_KIND if explicit else IMPLICIT_KIND
            kind = rng.choice(sorted(kinds))

            if style == "multi":
                other = rng.choice([d for d in domains if d["id"] != domain["id"]])
                target = f"{domain['name']} and {other['name']}"
                scopes = sorted([domain["id"], other["id"]])
            elif style == "none":
                target, scopes = "the app", ["unknown"]
            else:
                target = {
                    "name": domain["name"],
                    "alias": rng.choice(domain.get("aliases") or [domain["name"]]),
                    "paraphrase": domain["paraphrase"],
                    "file": f"the code in `{domain['id']}.py`",
                }[style]
                scopes = [domain["id"]]

            # Prompts use the canonical topic. Topic paraphrases do not fit the noun slots.
            text = kinds[kind].format(topic=topic["phrase"], target=target)
            prompts.append(
                {
                    "id": f"p{len(prompts) + 1:04d}",
                    "project": project,
                    "kind_style": "explicit" if explicit else "implicit",
                    "domain_style": style,
                    "split": "dev" if index % 5 < 2 else "test",
                    "text": text,
                    "expected_kind": kind,
                    "expected_scopes": scopes,
                }
            )
        del by_id

    if version == RANK_TWO_VERSION:
        # A separate generator keeps the version 1 part of the fixture unchanged.
        extra_rng = random.Random(f"{seed}:rank-two")
        for rules in project_rules.values():
            added, extra = rank_two_cases(
                rules, extra_rng, used, next_id, len(queries) + 1
            )
            records.extend(added)
            queries.extend(extra)
            next_id += len(added)

    fixture = {
        "version": version,
        "seed": seed,
        "catalogs": {p: catalog(p) for p in PROJECTS},
        "records": records,
        "queries": queries,
        "prompts": prompts,
    }
    fixture["fixture_sha256"] = hashlib.sha256(
        json.dumps(fixture, sort_keys=True).encode()
    ).hexdigest()

    return fixture
