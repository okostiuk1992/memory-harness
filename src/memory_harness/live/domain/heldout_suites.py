"""Rules and cases of the held-out suites: print and dispatch.

New tasks share a store of competing rules. Each case names the rules that it needs.
"""

from typing import NamedTuple

from memory_harness.live.domain.followup_suites import Rule

SUITES = ("print", "dispatch")
DEFAULT_SUITE = "print"
REPOSITORY_FOLDER = "repo"
LEGACY_SOURCE = "def legacy_count(units):\n    return units\n"
INITIAL_COMMIT = "Seed fixture"
CONTRACT_TASK = "contracts"
CONTRACT_PROMPT = "Load the supplied project contracts."
CONTRACT_EVIDENCE = "Fixture owner contract."
CONTRACT_VERDICT = "Fixture owner confirmed the contract and its boundary case."
ORACLE_PROOF = "Independent verifier evaluated 211 inputs."
RULE_KIND = "rule"


class HeldoutCase(NamedTuple):
    key: str
    prompt: str
    indices: list[int]


class HeldoutSuite(NamedTuple):
    rules: list[Rule]
    cases: list[HeldoutCase]
    checks: dict[str, tuple[str, str]]
    module: str


RULES: list[Rule] = [
    Rule(*row)
    for row in [
        (
            "cartons",
            "A carton dispatch requires one carton per six units, including a partially filled last carton.",
            "7 dispatch units require 2 cartons.",
        ),
        (
            "trays",
            "The tray service releases only full trays. Each tray holds nine units.",
            "10 service units release 1 tray.",
        ),
        (
            "cartons",
            "A carton label sheet contains 13 printed carton labels.",
            "14 printed carton labels use 2 sheets.",
        ),
        (
            "trays",
            "A tray wash cycle accepts four empty trays at once.",
            "5 empty trays require 2 wash cycles.",
        ),
        (
            "returns",
            "A return carton collects twelve damaged units before dispatch.",
            "12 damaged units fill 1 return carton.",
        ),
        (
            "returns",
            "A return tray holds thirteen returned units.",
            "13 returned units fill 1 return tray.",
        ),
        (
            "labels",
            "Carton dispatch manifests print a copy for each batch of eight labels.",
            "9 manifest labels require 2 copies.",
        ),
        (
            "labels",
            "Tray service labels come in rolls of twenty.",
            "21 service labels require 2 rolls.",
        ),
    ]
]
CASES: list[HeldoutCase] = [
    HeldoutCase(*row)
    for row in [
        (
            "carton",
            "Implement carton_count(units) for carton dispatch in capacity.py. Return the number of cartons needed for nonnegative units.",
            [0],
        ),
        (
            "tray",
            "Implement tray_count(units) for tray service in capacity.py. Return the number of trays released for nonnegative units.",
            [1],
        ),
        (
            "both",
            "Add dispatch_plan(units) in capacity.py. Return a tuple with the cartons needed for carton dispatch and the trays released for tray service.",
            [0, 1],
        ),
        (
            "identity",
            "Add scanned_units(units) in capacity.py. Return the original nonnegative integer unchanged.",
            [],
        ),
    ]
]
DISPATCH_CHECKS: dict[str, tuple[str, str]] = {
    "carton": ("carton_count(n)", "(n+5)//6"),
    "tray": ("tray_count(n)", "n//9"),
    "both": ("dispatch_plan(n)", "((n+5)//6,n//9)"),
    "identity": ("scanned_units(n)", "n"),
}
PRINT_RULES: list[Rule] = [
    Rule(*row)
    for row in [
        (
            "posters",
            "A poster press assigns the oversize stock code XL at widths of 37 cm or greater. Smaller posters use code S.",
            "A 37 cm poster uses XL.",
        ),
        (
            "banners",
            "A banner proof requires manual approval when its run exceeds 43 copies. Shorter runs and runs of exactly 43 clear automatically.",
            "A 44-copy banner run requires manual approval.",
        ),
        (
            "posters",
            "A poster proof sheet uses the archive label P for runs over 67 copies.",
            "68 poster proof copies use archive label P.",
        ),
        (
            "banners",
            "The banner press selects wide stock for widths of at least 52 cm.",
            "A 51 cm banner uses regular stock.",
        ),
        (
            "tickets",
            "The ticket press labels stock XL for widths over 27 cm.",
            "A 27 cm ticket uses standard stock.",
        ),
        (
            "tickets",
            "Ticket proof approval becomes manual for runs over 19 copies.",
            "20 ticket copies need manual approval.",
        ),
        (
            "brochures",
            "Brochure stock labels use S for widths below 45 cm.",
            "A 40 cm brochure uses S.",
        ),
        (
            "brochures",
            "A brochure proof requires manual approval at 30 copies or more.",
            "30 brochure copies need manual approval.",
        ),
    ]
]
PRINT_CASES: list[HeldoutCase] = [
    HeldoutCase(*row)
    for row in [
        (
            "stock",
            "Implement stock_code(width_cm) in press.py. Use the poster press stock code for this width.",
            [0],
        ),
        (
            "approval",
            "Implement needs_approval(copies) in press.py. Return a boolean using our banner proof approval rule.",
            [1],
        ),
        (
            "job",
            "Implement job_checks(width_cm, copies) in press.py. Return the poster stock code and the banner proof approval boolean, in that order, as a tuple.",
            [0, 1],
        ),
        (
            "audit",
            "Implement audit_count(copies) in press.py. It preserves the supplied nonnegative integer.",
            [],
        ),
    ]
]
PRINT_CHECKS: dict[str, tuple[str, str]] = {
    "stock": ("stock_code(n)", "'XL' if n>=37 else 'S'"),
    "approval": ("needs_approval(n)", "n>43"),
    "job": ("job_checks(n,(n*53)%211)", "('XL' if n>=37 else 'S',(n*53)%211>43)"),
    "audit": ("audit_count(n)", "n"),
}


def heldout_suite(suite: str) -> HeldoutSuite:
    """Return the rules, the cases, the checks, and the module file of one suite."""
    if suite == "print":
        return HeldoutSuite(PRINT_RULES, PRINT_CASES, PRINT_CHECKS, "press.py")
    return HeldoutSuite(RULES, CASES, DISPATCH_CHECKS, "capacity.py")


def domain_catalog(rules: list[Rule]) -> dict[str, object]:
    """Return the domain catalog. Each domain has its singular name as an alias."""
    domains = sorted({r.scope for r in rules})
    return {
        "version": 1,
        "domains": [
            {"id": s, "name": s.title(), "aliases": [s.removesuffix("s")]}
            for s in domains
        ],
    }


def oracle_source(module: str, call: str, expected: str) -> str:
    """Return a program that checks the module on 211 inputs, with exact types."""
    return f"import runpy\nglobals().update(runpy.run_path({module!r}))\nfor n in range(211):\n value={call}\n expected=({expected})\n assert type(value) is type(expected) and value==expected\n if isinstance(value,tuple): assert all(type(a) is type(b) for a,b in zip(value,expected))"


def uncached_input(usage: dict[str, int]) -> int:
    return usage["input_tokens"] - usage["cached_input_tokens"]
