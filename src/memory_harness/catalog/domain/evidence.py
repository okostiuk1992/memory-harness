"""Collect candidate business domains from the text of a repository.

The rules work for any programming language: they use no parser and no framework-specific
rule. The evidence comes from signals that every stack has: folder and file names, package
declarations, type and table names, URL-like literals, commit scopes, and documentation.
"""

import re
from collections import Counter, defaultdict
from dataclasses import dataclass, field

from memory_harness.catalog.domain.words import Key, business_words, normalize

# Each kind of evidence belongs to one family. A domain needs two families.
FAMILY = {
    "dir": "structure",
    "module": "structure",
    "namespace": "structure",
    "type": "data",
    "table": "data",
    "route": "interface",
    "scope": "history",
    "commit": "history",
    "doc": "docs",
    "owner": "docs",
}
KINDS = tuple(FAMILY)
# Evidence that can create a candidate. Docs and commit words only support one.
CREATING = {"dir", "module", "namespace", "type", "table", "route", "scope"}
DOC_EXT = {".md", ".mdx", ".rst", ".adoc", ".txt"}
# In reverse-domain package names (com.acme.shop), the part after these names an organization.
TLDS = {
    "com",
    "org",
    "net",
    "io",
    "dev",
    "co",
    "ai",
    "app",
    "de",
    "fr",
    "es",
    "uk",
    "nl",
    "eu",
    "us",
    "ua",
    "pl",
    "it",
    "ch",
    "be",
    "se",
    "no",
    "dk",
    "fi",
    "at",
    "cz",
    "jp",
    "cn",
    "in",
    "br",
    "ca",
    "au",
}
# A folder name that occurs in more than this share of file paths is a root, not a domain.
ROOT_SHARE = 0.4
# A repository with fewer source files has no project root folders.
MIN_FILES_FOR_ROOTS = 20
# Each kind keeps at most this many example locations for the evidence report.
SAMPLES_PER_KIND = 4
# A commit subject is cut to this length when it is an example.
SUBJECT_SAMPLE_CHARS = 80
# The first heading of the top README names the project, not a domain.
README_TITLE = re.compile(r"^(?:#|=)\s+(.+)$", re.M)
DOC_HEADING = re.compile(r"^(?:#{1,3}|={2,3})\s+(.+)$", re.M)
MAX_HEADING_WORDS = 3

# Declarations that name a type in most languages: Python, Java, Kotlin, Scala, C#, Go, Rust,
# Swift, TypeScript, PHP, Ruby, Elixir, Protobuf, GraphQL, Prisma, and SQL-like schemas.
TYPE = re.compile(
    r"\b(?:class|struct|interface|trait|enum|record|object|protocol|message|model|entity|"
    r"type|union|actor|schema|aggregate|table|resource)\s+([A-Z][A-Za-z0-9_]*)"
)
# Package, namespace, and module declarations. Dotted, colon, and backslash forms are split.
NAMESPACE = re.compile(
    r"^\s*(?:package|namespace|module|defmodule|mod|library|unit)\s+([A-Za-z_][\w.:\\]*)",
    re.M,
)
# Table and collection names in SQL, ORMs, and query builders of any language.
TABLE = [
    re.compile(
        r"create\s+table\s+(?:if\s+not\s+exists\s+)?(?:[\w\"`\[\]]+\.)?[\"`\[]?(\w+)",
        re.I,
    ),
    re.compile(r"""\bschema\s*\(?\s*['"](\w+)['"]"""),
    re.compile(
        r"(?:table|collection|tablename|table_name|tableName|TableName)\w*\s*(?:\(|=|:|=>)\s*"
        r"(?:name\s*=\s*)?['\"`](\w+)['\"`]"
    ),
]
# A string literal that starts like a URL path names a route in any web framework.
ROUTE = re.compile(r"""['"`](/[A-Za-z][\w-]*(?:/[^'"`\s]*)?)['"`]""")
NOT_ROUTE = (
    "/usr",
    "/etc",
    "/tmp",
    "/dev",
    "/bin",
    "/var",
    "/home",
    "/opt",
    "/proc",
    "/sys",
    "/Users",
    "/mnt",
)
SCOPE = re.compile(r"^\w+\(([^)]+)\)!?:")
MAX_ROUTE_SEGMENTS = 2


class Evidence:
    """The evidence of each candidate key: counts by kind, examples, and folders."""

    def __init__(self) -> None:
        self.kinds: dict[Key, Counter[str]] = defaultdict(Counter)
        self.samples: dict[Key, dict[str, list[str]]] = defaultdict(
            lambda: defaultdict(list)
        )
        self.surface: dict[Key, Counter[str]] = defaultdict(Counter)
        self.dirs: dict[Key, Counter[str]] = defaultdict(Counter)

    def add(
        self, kind: str, identifier: str, where: str, folder: str | None = None
    ) -> None:
        key = normalize(identifier)
        if key is None:
            return
        self.kinds[key][kind] += 1
        samples = self.samples[key][kind]
        if len(samples) < SAMPLES_PER_KIND and where not in samples:
            samples.append(where)
        self.surface[key][" ".join(business_words(identifier))] += 1
        if folder is not None:
            self.dirs[key][folder] += 1


@dataclass
class MinedRepository:
    """The evidence of a repository and the facts that the selection needs."""

    evidence: Evidence = field(default_factory=Evidence)
    stats: Counter[str] = field(default_factory=Counter)
    docs: list[tuple[str, str]] = field(default_factory=list)
    subjects: list[str] = field(default_factory=list)
    segment_files: Counter[Key] = field(default_factory=Counter)
    roots: set[Key] = field(default_factory=set)


def project_name_keys(repo_name: str, readme: str | None) -> set[Key | None]:
    """Return the keys of the repository name and of the first README heading."""
    skip = {normalize(repo_name)}
    if readme is not None:
        title = README_TITLE.search(readme)
        if title:
            skip.add(normalize(title.group(1).strip()))
    return skip


def route_segments(route: str) -> list[str]:
    if route.startswith(NOT_ROUTE) or re.search(r"\.\w{1,5}$", route.split("?")[0]):
        return []
    parts = []
    for part in route.split("?")[0].strip("/").split("/"):
        if (
            not part
            or part.startswith((":", "{", "[", "<", "*", "$"))
            or part == "api"
            or re.fullmatch(r"v\d+", part)
        ):
            continue
        parts.append(part)
    return parts[:MAX_ROUTE_SEGMENTS]


def add_codeowners(ev: Evidence, rel: str, text: str) -> None:
    for line in text.splitlines():
        owned = line.split("#")[0].split()
        if owned:
            for segment in owned[0].strip("/").split("/"):
                if "*" not in segment and "." not in segment:
                    ev.add("owner", segment, rel)


def add_document(mined: MinedRepository, rel: str, text: str) -> None:
    mined.stats["doc files"] += 1
    mined.docs.append((rel, text))
    for heading in DOC_HEADING.findall(text):
        for chunk in re.split(r"[:/,&()=-]| and ", heading):
            if 0 < len(chunk.split()) <= MAX_HEADING_WORDS:
                mined.evidence.add("doc", chunk.strip(), rel)


def add_folders(mined: MinedRepository, parts: list[str]) -> None:
    """Add each folder of a source file. A folder after a top-level domain is an organization."""
    seen = set()
    for depth, segment in enumerate(parts[:-1]):
        if segment.startswith(("[", "@", "_")) or (depth and parts[depth - 1] in TLDS):
            continue
        folder = "/".join(parts[: depth + 1]) + "/"
        mined.evidence.add("dir", segment.strip("()"), folder, folder)
        key = normalize(segment.strip("()"))
        if key and key not in seen:
            mined.segment_files[key] += 1
            seen.add(key)


def add_declarations(ev: Evidence, rel: str, text: str) -> None:
    """Add the type, namespace, table, and route names that a source file declares."""
    for name in TYPE.findall(text):
        ev.add("type", name, rel)
    for declared in NAMESPACE.findall(text):
        names = re.split(r"[.:\\]+", declared)
        for n, part in enumerate(names):
            if not (n and names[n - 1].lower() in TLDS):
                ev.add("namespace", part, rel)
    for pattern in TABLE:
        for name in pattern.findall(text):
            ev.add("table", name, rel)
    for literal in ROUTE.findall(text):
        for segment in route_segments(literal):
            ev.add("route", segment, rel)


def add_file(
    mined: MinedRepository, rel: str, name: str, suffix: str, text: str
) -> None:
    """Add the evidence of one text file. rel is its path relative to the repository."""
    if name == "CODEOWNERS":
        add_codeowners(mined.evidence, rel, text)
        return
    if suffix.lower() in DOC_EXT:
        add_document(mined, rel, text)
        return

    mined.stats["source files"] += 1
    mined.stats[f"*{suffix.lower() or name}"] += 1
    add_folders(mined, rel.split("/"))
    stem = name.split(".")[0]
    # The file path places the module inside its folders, so the folders can become its parent.
    mined.evidence.add("module", stem, rel, rel)
    add_declarations(mined.evidence, rel, text)


def add_commit_subjects(mined: MinedRepository, subjects: list[str]) -> None:
    mined.subjects = subjects
    mined.stats["commit subjects"] = len(subjects)
    for subject in subjects:
        match = SCOPE.match(subject)
        if match:
            for scope in re.split(r"[,/ ]+", match.group(1)):
                mined.evidence.add("scope", scope, subject[:SUBJECT_SAMPLE_CHARS])


def find_roots(mined: MinedRepository, skip: set[Key | None]) -> None:
    """Mark folder names under nearly every file as project roots, with the project names.

    Such folders are project roots, such as com/acme or the repository name.
    """
    total = max(mined.stats["source files"], 1)
    roots = {
        key
        for key, n in mined.segment_files.items()
        if total >= MIN_FILES_FOR_ROOTS and n / total > ROOT_SHARE
    }
    roots |= {k for k in skip if k}
    mined.roots = roots
