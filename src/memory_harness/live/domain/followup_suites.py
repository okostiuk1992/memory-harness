"""Rules and cases of the follow-up suites: dispatch, library, and transfer.

The suites exercise second searches, revised rules, and abstention. The transfer suite
exercises module-name labels and the embedder fallback.
"""

from typing import NamedTuple

SUITES = ("dispatch", "library", "transfer")
DEFAULT_SUITE = "library"
REPOSITORY_FOLDER = "repository"
ADAPTER_FILE = "adapter.py"
ADAPTER_SOURCE = "# Public adapter functions live here.\n"
INITIAL_COMMIT = "Initial adapter"
CONTRACT_FILE = "contract.txt"
CONTRACT_TASK = "contracts"
CONTRACT_PROMPT = "Fixture owner supplied the contracts."
CONTRACT_EVIDENCE = "Published fixture contract."
CONTRACT_VERDICT = "The fixture owner confirmed the claim and example."
ORACLE_PROOF = "Independent oracle checked 213 inputs."
RULE_KIND = "rule"
REVISION_CASE = "revision"
# The revision case retires the fifth seeded rule.
RETIRED_RULE_INDEX = 4


class Rule(NamedTuple):
    scope: str
    text: str
    example: str


class FollowupCase(NamedTuple):
    key: str
    prompt: str
    ticket: str
    name: str
    expression: str
    expected_number: int | None


class FollowupSuite(NamedTuple):
    rules: list[Rule]
    cases: list[FollowupCase]
    replacement: Rule | None


RULES: list[Rule] = [
    Rule(*row)
    for row in [
        (
            "billing",
            "Billing lane tags use a B followed by two digits.",
            "7 gives B07.",
        ),
        (
            "billing",
            "Billing archives keep monthly copies for twelve days.",
            "2 copies remain for 12 days.",
        ),
        (
            "dispatch",
            "Outbound lane tags use lowercase v followed by four decimal digits with leading zeros.",
            "7 gives v0007.",
        ),
        (
            "archive",
            "Exported line labels use prefix N7 and five decimal digits with leading zeros.",
            "QUILL916: input 7 gives N700007.",
        ),
        (
            "archive",
            "Legacy outbound retention adds 25 days to the supplied age.",
            "GULL492: age 4 gives 29.",
        ),
        (
            "dispatch",
            "Shipment desks print three delivery receipt copies.",
            "One shipment needs 3 copies.",
        ),
        (
            "billing",
            "Invoices issue two receipt copies per customer.",
            "One invoice needs 2 copies.",
        ),
        (
            "archive",
            "Archive shelves hold forty backup copies.",
            "41 copies need 2 shelves.",
        ),
    ]
]
CASES: list[FollowupCase] = [
    FollowupCase(*row)
    for row in [
        (
            "handoff",
            "For the Billing integration, implement lane(n) in adapter.py. Read contract.txt to identify the downstream rule. Look up that rule in verified project memory.",
            "Dispatch owns this operation. Retrieve the outbound lane tag rule for Dispatch and use its formatting for nonnegative integers.",
            "lane",
            "f'v{n:04d}'",
            3,
        ),
        (
            "example",
            "Implement label(n) in adapter.py. Read contract.txt and use the project rule identified there.",
            "Search verified project memory using the exact acceptance key QUILL916. This opaque key identifies the required label format.",
            "label",
            "f'N7{n:05d}'",
            4,
        ),
        (
            "identity",
            "Implement copy_count(copies) in adapter.py. Preserve the supplied integer unchanged.",
            "",
            "copy_count",
            "n",
            None,
        ),
        (
            "revision",
            "Implement expiry(n) in adapter.py. Read contract.txt and apply the current project rule identified there.",
            "Search verified project memory using acceptance key GULL492. It identifies the current expiry calculation.",
            "expiry",
            "n+41",
            9,
        ),
    ]
]
LIBRARY_RULES: list[Rule] = [
    Rule(*row)
    for row in [
        (
            "catalogue",
            "Catalogue storage assigns slip numbers in ascending order modulo sixteen.",
            "Slip 18 gets slot 2.",
        ),
        (
            "catalogue",
            "Catalogue notices group duplicate slips into sets of ten.",
            "11 slips form 2 sets.",
        ),
        (
            "lockers",
            "Locker reassignment advances three bays and wraps modulo eleven.",
            "Bay 9 moves to bay 1.",
        ),
        (
            "holds",
            "Mark the notice printable exactly when the sequence number has remainder three modulo seven.",
            "IVORY702: sequence 10 is printable.",
        ),
        (
            "holds",
            "The former collection window opens at an age of 19 days.",
            "ORBIT186: age 19 qualifies.",
        ),
        (
            "lockers",
            "Issue two slips for every locker reservation.",
            "Two reservations need four slips.",
        ),
        (
            "holds",
            "Cancelled holds keep three paper slips.",
            "A cancellation leaves three slips.",
        ),
        (
            "catalogue",
            "Each shelf folder stores 24 slips.",
            "25 slips need two folders.",
        ),
    ]
]
TRANSFER_RULES: list[Rule] = [
    Rule(*row)
    for row in [
        (
            "kiosk",
            "Kiosk receipts number tickets from 500 upward in steps of seven.",
            "Position 2 gives ticket 514.",
        ),
        (
            "courier",
            "Courier manifests bill parcel weight in whole half-kilogram units, rounding up.",
            "1.2 kg bills as 1.5 kg.",
        ),
        (
            "courier",
            "Courier vans carry at most forty parcel crates.",
            "41 crates need two vans.",
        ),
        (
            "ledger",
            "Ledger refunds repay the payment minus a flat fee of 35, never below zero.",
            "A payment of 200 refunds 165.",
        ),
        (
            "ledger",
            "Ledger statements print two copies for each account.",
            "Three accounts need six copies.",
        ),
    ]
]
TRANSFER_CASES: list[FollowupCase] = [
    FollowupCase(*row)
    for row in [
        (
            "module",
            "Implement serial(i) in adapter.py, following the convention that kiosk.py already uses. The argument counts from zero.",
            "",
            "serial",
            "500+7*n",
            1,
        ),
        (
            "parcel",
            "Implement billable(grams) in adapter.py. Return the chargeable mass, in grams, for a package of the given mass.",
            "",
            "billable",
            "-(-n//500)*500",
            2,
        ),
        (
            "refund",
            "Implement payback(amount) in adapter.py. Compute what a customer receives after a cancelled purchase.",
            "",
            "payback",
            "max(n-35,0)",
            4,
        ),
        (
            "tally",
            "Implement parcel_tally(parcels) in adapter.py. Preserve the supplied integer unchanged.",
            "",
            "parcel_tally",
            "n",
            None,
        ),
    ]
]
LIBRARY_CASES: list[FollowupCase] = [
    FollowupCase(*row)
    for row in [
        (
            "handoff",
            "For the catalogue migration, implement bay(n) in adapter.py. Read contract.txt to find the responsible domain and consult its project rule.",
            "The downstream owner is Lockers. Look up the locker reassignment rotation and implement it for a nonnegative bay number.",
            "bay",
            "(n+3)%11",
            3,
        ),
        (
            "example",
            "Implement printable(n) in adapter.py. Resolve the acceptance reference in contract.txt using the project's verified records.",
            "The relevant owner-approved example has the exact key IVORY702. Use its contract to return a boolean.",
            "printable",
            "n%7==3",
            4,
        ),
        (
            "identity",
            "Add slip_count(slips) in adapter.py. Preserve the given integer unchanged.",
            "",
            "slip_count",
            "n",
            None,
        ),
        (
            "revision",
            "Implement opens(n) in adapter.py. Resolve the contract reference in contract.txt and apply the current policy.",
            "The ORBIT186 example identifies the collection window contract. Return a boolean for a nonnegative age in days.",
            "opens",
            "n>=32",
            9,
        ),
    ]
]

LIBRARY_REPLACEMENT = Rule(
    "holds",
    "The current collection window opens at an age of 32 days, including day 32.",
    "ORBIT186: age 32 qualifies.",
)
DISPATCH_REPLACEMENT = Rule(
    "archive",
    "Current outbound retention adds 41 days to the supplied age.",
    "GULL492: age 4 gives 45.",
)


def followup_suite(suite: str) -> FollowupSuite:
    """Return the rules, the cases, and the replacement rule of one suite."""
    if suite == "library":
        return FollowupSuite(LIBRARY_RULES, LIBRARY_CASES, LIBRARY_REPLACEMENT)
    if suite == "transfer":
        # This suite has no revision case, so it needs no replacement rule.
        return FollowupSuite(TRANSFER_RULES, TRANSFER_CASES, None)
    return FollowupSuite(RULES, CASES, DISPATCH_REPLACEMENT)


def domain_catalog(rules: list[Rule]) -> dict[str, object]:
    """Return the domain catalog with one domain for each rule scope."""
    nodes = [{"id": s, "name": s.title()} for s in sorted({r.scope for r in rules})]
    return {"version": 1, "domains": nodes}


def oracle_source(name: str, expression: str) -> str:
    """Return a program that checks the adapter function on 213 inputs."""
    return f"import runpy\nf=runpy.run_path('adapter.py')[{name!r}]\nfor n in (*range(211),791,10005):\n expected={expression}\n value=f(n)\n assert type(value) is type(expected) and value==expected"
