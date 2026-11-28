"""Build the memory world with the evidence words of the MemConstruct store."""

from typing import Any

from mem_construct.classification.domain.catalog import terms
from mem_construct.memory.application.store import INSTRUCTION_WORDS, STOP_WORDS

from memory_harness.retrieval.domain.memory_world import SEED, VERSION, build

# Question words carry no topic, so a paraphrase can share them with its record.
QUESTION_WORDS = {"how", "what"}


def informative(text: str) -> set[str]:
    return set(terms(text)) - STOP_WORDS - INSTRUCTION_WORDS - QUESTION_WORDS


def build_world(seed: int = SEED, version: int = VERSION) -> dict[str, Any]:
    return build(informative, seed, version)
