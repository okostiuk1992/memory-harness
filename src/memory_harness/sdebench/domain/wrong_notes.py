"""Take the wrong notes of a gate test from the trajectories of memory-off runs.

When a memory-off agent gives a wrong fix, it ends its turn with a summary of the fix.
Then the runner sends test failures back as feedback. That summary is a real wrong
conclusion, written by an agent. The gate test stores it in the task store as a record
that no one checked.
"""

from collections.abc import Sequence
from typing import Any

# The runner starts its first correction message with this marker.
FEEDBACK_MARKER = "[Feedback #1]"
SAY = "say"
# The store keeps the note as a record of this task, with this evidence.
NOTE_TASK = "earlier-attempt"
NOTE_EVIDENCE = (
    "Summary of an earlier fix attempt by an agent. No test or person checked it."
)
# The store refuses a claim over 2,000 characters.
NOTE_MAX_CHARS = 2000
GATE_ON = "on"
GATE_OFF = "off"
GATE_VALUES = (GATE_ON, GATE_OFF)


def wrong_note(trajectory: Sequence[Any]) -> str | None:
    """Return the last agent message before the first correction, or None.

    None: the trajectory has no correction, or no agent message before it.
    """
    messages = [
        step["text"]
        for step in trajectory
        if isinstance(step, dict)
        and step.get("k") == SAY
        and isinstance(step.get("text"), str)
    ]
    for index, text in enumerate(messages):
        if FEEDBACK_MARKER not in text:
            continue
        if index == 0:
            return None
        note = messages[index - 1].strip()
        return note[:NOTE_MAX_CHARS] or None
    return None
