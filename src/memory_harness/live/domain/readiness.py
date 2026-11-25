"""The fixture, the prompts, and the claim rule of the readiness check.

The check captures evidence in one live Codex session and recalls it in a later one.
"""

import re

DEFAULT_QUANTUM = 17
DOMAINS = {
    "version": 1,
    "domains": [
        {
            "id": "billing",
            "name": "Billing",
            "description": "Customer accounts and payments",
        },
        {
            "id": "refunds",
            "parent": "billing",
            "name": "Refunds",
            "aliases": ["refund", "refunds"],
            "description": "Refund preview and settlement",
        },
        {
            "id": "shipping",
            "name": "Shipping",
            "description": "Carrier fees and delivery charges",
        },
    ],
}
BILLING_FILE = "billing.py"
BILLING_SOURCE = "def settle_refund(cents):\n    return cents\n"
INITIAL_COMMIT = "Initial fixture"
SETTLEMENT_TASK = "settlement"
PREVIEW_TASK = "preview"
REVISION_TASK = "revision"
SETTLEMENT_FUNCTION = "settle_refund"
PREVIEW_FUNCTION = "preview_refund"
SETTLEMENT_PROOF = (
    "Independent settlement oracle checked all amounts from 0 through 210 cents."
)
PREVIEW_PROOF = "Independent preview oracle checked 211 amounts."
PREVIEW_PROMPT = "Add preview_refund(cents) to billing.py. The preview must follow our project’s settlement rule for nonnegative cents. Verify the implementation."
REFUNDS_SCOPE = "refunds"
RULE_KIND = "rule"
REVISED_QUANTUM_RULE = "Billing now rounds refunds down to a multiple of 13 cents."
REVISION_EVIDENCE = "Release contract revision 2."
REVISION_VERDICT = "Explicit fixture owner verdict for release 2."
REVISION_EXAMPLE = "14 refund cents settle to 13 cents."
REVISION_PROMPT = "Check the billing refund contract"
REVISION_QUERY = "billing refund contract"
REVISION_EVENT = "check"
SUMMARY_KEYS = (
    "ready",
    "settlement_pass",
    "preview_pass",
    "verified_ids",
    "corrected_recall",
)


def settlement_prompt(quantum: int) -> str:
    return (
        f"Fix settle_refund in billing.py. Our settlement contract rounds nonnegative cents down to "
        f"a multiple of {quantum}. Verify the change with examples."
    )


def oracle_source(name: str, quantum: int) -> str:
    """Return a program that checks the rounding function on 211 amounts."""
    return (
        "import runpy; f=runpy.run_path('billing.py')["
        + repr(name)
        + "]; "
        + f"assert all(f(n)==n//{quantum}*{quantum} for n in range(211))"
    )


def settlement_candidate(claim: str, example: str | None, quantum: int) -> bool:
    if str(quantum) not in re.findall(r"\b\d+\b", claim):
        return False
    amounts = [int(value) for value in re.findall(r"-?\b\d+\b", example or "")]
    if len(amounts) == 2:
        amount, result = amounts
        if amount < 0 or result != amount // quantum * quantum:
            return False
        if result < amount:
            return True
    return "round" in claim.casefold()


def normalized_rule(quantum: int) -> str:
    return f"Billing refunds round nonnegative cents down to a multiple of {quantum}."


def normalized_example(quantum: int) -> str:
    return f"{quantum + 1} refund cents settle to {quantum} cents."
