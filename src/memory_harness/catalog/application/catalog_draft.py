"""Propose a domain catalog for a repository from its own evidence, and write the draft."""

from collections.abc import Callable
from pathlib import Path
from typing import NamedTuple

from memory_harness.catalog.domain.evidence import (
    MinedRepository,
    add_commit_subjects,
    add_file,
    find_roots,
    project_name_keys,
)
from memory_harness.catalog.domain.selection import CatalogDraft, draft_catalog
from memory_harness.catalog.infrastructure.catalog_check import check_with_store
from memory_harness.catalog.infrastructure.proposal_files import write_proposal
from memory_harness.catalog.infrastructure.repository import (
    commit_subjects,
    readme_text,
    text_files,
)

MAX_DOMAINS = 30
MIN_FAMILIES = 2
COMMITS = 2000
MAX_FILES = 50_000

# Render the evidence report from the draft, the repository, and the check result.
EvidenceRenderer = Callable[[CatalogDraft, Path, str], str]


class WrittenDraft(NamedTuple):
    draft: CatalogDraft
    check: str
    paths: tuple[Path, Path, Path]


def mine_repository(repo: Path, commits: int, limit: int) -> MinedRepository:
    """Collect the evidence of every text file and of the commit subjects."""
    mined = MinedRepository()
    skip = project_name_keys(repo.name, readme_text(repo))
    for file in text_files(repo, limit):
        add_file(mined, file.rel, file.name, file.suffix, file.text)
    add_commit_subjects(mined, commit_subjects(repo, commits))
    find_roots(mined, skip)
    return mined


def propose_catalog(
    repo: Path,
    max_domains: int = MAX_DOMAINS,
    min_families: int = MIN_FAMILIES,
    commits: int = COMMITS,
    limit: int = MAX_FILES,
) -> CatalogDraft:
    """Propose a catalog. The repository is read only."""
    mined = mine_repository(repo, commits, limit)
    return draft_catalog(mined, max_domains, min_families)


def write_catalog_draft(
    repo: Path,
    out: Path,
    render_evidence: EvidenceRenderer,
    max_domains: int = MAX_DOMAINS,
    min_families: int = MIN_FAMILIES,
    commits: int = COMMITS,
    limit: int = MAX_FILES,
) -> WrittenDraft:
    """Propose a catalog, check it with the store's loader, and write the three files."""
    draft = propose_catalog(repo, max_domains, min_families, commits, limit)
    check = check_with_store(draft["catalog"])

    evidence = render_evidence(draft, repo, check)
    paths = write_proposal(out, draft["catalog"], draft["modules"], evidence)
    return WrittenDraft(draft, check, paths)
