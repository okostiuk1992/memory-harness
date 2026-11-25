"""Propose a domain catalog (.memory/domains.json) for a repository from its own evidence.

The script reads the repository and never writes to it. It works for any programming
language: it uses no parser and no framework-specific rule. It collects candidate business
domains from signals that every stack has:

- structure: folder names, file names, and package, namespace, or module declarations;
- data: declared type names (class, struct, record, enum, trait, message, model, and
  others) and table or collection names;
- interface: URL-like string literals, which name routes in any web framework;
- history: conventional-commit scopes and commit subjects in the git log;
- docs: documentation headings and CODEOWNERS paths.

A candidate becomes a domain when two different families support it. A folder and a
package declaration with the same name are one family, so they count once. The output
folder receives three files:

- domains.json: the proposed catalog, in the format that the store validates.
- modules.json: folder prefixes mapped to domain IDs, for module-name evidence.
- evidence.md: where each domain and alias came from, and what needs review.

The keyword labeler matches a domain when every word of its name or of one alias occurs in
the prompt. Words are split on non-letters, and CamelCase stays one word. So the script adds
singular and plural forms, and a joined form such as "purchaseorder" for each phrase.

A person must review the proposal before it goes into a project. A wrong alias mislabels
every task that contains it.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import re
import subprocess
import sys
import tempfile
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SKIP_DIRS = {
    ".git",
    "node_modules",
    ".next",
    "dist",
    "build",
    "out",
    "target",
    "vendor",
    "coverage",
    ".venv",
    "venv",
    "env",
    "__pycache__",
    ".turbo",
    ".cache",
    ".idea",
    ".vscode",
    ".pytest_cache",
    ".mypy_cache",
    ".ruff_cache",
    ".gradle",
    ".terraform",
    "site-packages",
    "storybook-static",
    ".vercel",
    ".output",
    ".nuxt",
    ".svelte-kit",
    "tmp",
    "logs",
    "third_party",
    "external",
    "vendored",
    "generated",
    "__generated__",
    "fixtures",
    "bower_components",
    "Pods",
    "obj",
    "bin",
}
DOC_EXT = {".md", ".mdx", ".rst", ".adoc", ".txt"}
# Files that hold no business names: lock files, minified bundles, media, and snapshots.
SKIP_NAMES = {
    "package-lock.json",
    "yarn.lock",
    "pnpm-lock.yaml",
    "poetry.lock",
    "Pipfile.lock",
    "go.sum",
    "Cargo.lock",
    "Gemfile.lock",
    "composer.lock",
    "mix.lock",
    "packages.lock.json",
    "LICENSE",
}
SKIP_SUFFIXES = (
    ".min.js",
    ".min.css",
    ".map",
    ".snap",
    ".svg",
    ".png",
    ".jpg",
    ".jpeg",
    ".gif",
    ".ico",
    ".pdf",
    ".zip",
    ".gz",
    ".jar",
    ".woff",
    ".woff2",
    ".ttf",
    ".lock",
    ".csv",
    ".tsv",
    ".ipynb",
)
# Words that name code structure, language features, or framework parts, not business domains.
TECH = set(
    """
    src lib libs app apps pages page api apis server client clients common shared core config configs
    configuration util utils utility utilities helper helpers hook hooks component components ui view views
    layout layouts style styles css asset assets public static test tests spec specs e2e mock mocks fixture
    fixtures type types typing interface interfaces model models schema schemas service services controller
    controllers repository repositories repo dao dto dtos entity entities route routes router routers handler
    handlers middleware middlewares provider providers context contexts store stores slice slices reducer
    reducers action actions selector selectors module modules package packages internal cmd main index init
    base default constant constants enum enums error errors exception exceptions log logger logging script
    scripts tool tools bin doc docs example examples sample samples demo template templates migration
    migrations seed seeds db database data sql query queries generated gen dist build env setting
    settings feature features domain domains infra infrastructure deploy deployment docker k8s helm terraform
    ci cd github workflow workflows job jobs worker workers task tasks event events lambda function
    functions resource resources web www http https rest graphql grpc proto openapi swagger v1 v2 v3
    java kotlin python node js ts tsx jsx py go rs tmp temp old new legacy misc other wrapper wrappers
    adapter adapters port ports usecase usecases application presentation impl abstract manager managers
    factory factories builder builders option options param params arg args request response req res
    name names value values file files source sources property properties parameter parameters check checks
    run runs mapping mappings transform transforms formatter formatters serializer serializers deserializer
    deserializers validation validations validator validators integration integrations documentation
    quickstart condition conditions statistic statistics primitive primitives pattern patterns format formats
    parser parsers string strings number numbers object objects array arrays list lists map maps set sets
    item items key keys id ids date dates time times status state states result results output outputs
    input inputs field fields record records entry entries node nodes tree trees path paths url urls link
    links text texts message messages content contents info detail details summary summaries step steps
    stage stages version versions cache caches queue queues lock locks session sessions token tokens secret
    secrets credential credentials auth authentication authorization permission permissions role roles
    table tables card cards form forms modal modals dialog dialogs panel panels section sections button
    buttons icon icons screen screens widget widgets container containers wrapper resolver resolvers mapper
    mappers spec client server program startup kernel console concerns mailer mailers channel channels
    pkg crate mod mods com org net io dev prod staging local global globals vendor live plugin plugins
    extension extensions addon addons dependency dependencies di ioc container bootstrap boot setup
    teardown runner runners command commands cli bot bots dashboard dashboards admin home landing
    """.split()
)
STOP = set(
    """
    a an and are as at be by for from in into is it its of on or that the this to with without not no
    add added adds update updated updates fix fixed fixes remove removed removes use used using make
    change changes changed refactor refactored improve improved support initial wip merge bump chore
    feat docs style perf release minor major patch more less true false null none nil self this
    """.split()
)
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
ID_PATTERN = re.compile(r"[\w.-]+")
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


def terms(text: str) -> list[str]:
    """Split words the way the store does: on non-letters, keeping CamelCase as one word."""
    return re.findall(r"[^\W_]+", text.casefold())


def words_of(identifier: str) -> list[str]:
    """Split an identifier into lower-case words: snake, kebab, and CamelCase."""
    spaced = re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", identifier)
    spaced = re.sub(r"([A-Z]+)([A-Z][a-z])", r"\1 \2", spaced)
    return [w for w in re.split(r"[^A-Za-z0-9]+", spaced.lower()) if w]


def singular(word: str) -> str:
    if len(word) <= 3 or word.endswith(("ss", "us", "is")):
        return word
    if word.endswith("ies"):
        return word[:-3] + "y"
    if word.endswith(("ses", "xes", "ches", "shes", "zes")):
        return word[:-2]
    if word.endswith("s"):
        return word[:-1]
    return word


def plural(word: str) -> str:
    if word.endswith(("ing", "ness", "ware", "data", "info", "ics")):
        return word
    if word.endswith("y") and len(word) > 2 and word[-2] not in "aeiou":
        return word[:-1] + "ies"
    if word.endswith(("s", "x", "ch", "sh", "z")):
        return word + "es"
    return word + "s"


def normalize(identifier: str) -> tuple[str, ...] | None:
    """Turn an identifier into a singular key of one to three business words, or None."""
    words = [w for w in words_of(identifier) if not w.isdigit()]
    words = [w for w in words if w not in TECH and w not in STOP and len(w) > 1]
    if not words or len(words) > 3:
        return None
    key = tuple(words[:-1]) + (singular(words[-1]),)
    if all(w in TECH for w in key) or len("".join(key)) < 3:
        return None
    return key


class Evidence:
    def __init__(self) -> None:
        self.kinds: dict[tuple, Counter] = defaultdict(Counter)
        self.samples: dict[tuple, dict[str, list[str]]] = defaultdict(
            lambda: defaultdict(list)
        )
        self.surface: dict[tuple, Counter] = defaultdict(Counter)
        self.dirs: dict[tuple, Counter] = defaultdict(Counter)

    def add(
        self, kind: str, identifier: str, where: str, folder: str | None = None
    ) -> None:
        key = normalize(identifier)
        if key is None:
            return
        self.kinds[key][kind] += 1
        if len(self.samples[key][kind]) < 4 and where not in self.samples[key][kind]:
            self.samples[key][kind].append(where)
        kept = [
            w
            for w in words_of(identifier)
            if w not in TECH and w not in STOP and not w.isdigit()
        ]
        self.surface[key][" ".join(kept)] += 1
        if folder is not None:
            self.dirs[key][folder] += 1


def tracked(repo: Path) -> list[str] | None:
    """List the files that git tracks or would track, so ignored and generated files stay out."""
    try:
        out = subprocess.run(
            [
                "git",
                "-C",
                str(repo),
                "ls-files",
                "-z",
                "--cached",
                "--others",
                "--exclude-standard",
            ],
            capture_output=True,
            check=True,
        ).stdout
    except (OSError, subprocess.CalledProcessError):
        return None

    return sorted(p for p in out.decode(errors="ignore").split("\0") if p)


def is_text(path: Path) -> bool:
    name = path.name
    if name in SKIP_NAMES or name.lower().endswith(SKIP_SUFFIXES):
        return False
    try:
        with path.open("rb") as handle:
            return b"\0" not in handle.read(8192)
    except OSError:
        return False


def walk(repo: Path, limit: int):
    """Yield the text files of the repository: the files git tracks, or every file without git."""
    files = tracked(repo)
    if files is None:
        files = []
        for folder, subdirs, names in os.walk(repo):
            subdirs[:] = sorted(
                d for d in subdirs if d not in SKIP_DIRS and not d.startswith(".")
            )
            files += [
                (Path(folder) / n).relative_to(repo).as_posix() for n in sorted(names)
            ]

    count = 0
    for rel in files:
        parts = rel.split("/")
        if any(p in SKIP_DIRS or p.startswith(".") for p in parts[:-1]):
            continue
        path = repo / rel
        try:
            if (
                not path.is_file()
                or path.stat().st_size > 1_000_000
                or not is_text(path)
            ):
                continue
        except OSError:
            continue
        yield path
        count += 1
        if count >= limit:
            return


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
    return parts[:2]


def mine(repo: Path, commits: int, limit: int) -> tuple[Evidence, dict]:
    ev = Evidence()
    stats = Counter()
    docs_text: list[tuple[str, str]] = []
    segment_files = Counter()
    skip = {normalize(repo.name)}

    # The first heading of the top README names the project, not a domain.
    for readme in ("README.md", "README.rst", "README.adoc", "README.txt", "README"):
        if (repo / readme).is_file():
            title = re.search(
                r"^(?:#|=)\s+(.+)$", (repo / readme).read_text(errors="ignore"), re.M
            )
            if title:
                skip.add(normalize(title.group(1).strip()))
            break

    for path in walk(repo, limit):
        rel = path.relative_to(repo).as_posix()
        parts = rel.split("/")
        try:
            text = path.read_text(errors="ignore")
        except OSError:
            continue

        if path.name == "CODEOWNERS":
            for line in text.splitlines():
                owned = line.split("#")[0].split()
                if owned:
                    for segment in owned[0].strip("/").split("/"):
                        if "*" not in segment and "." not in segment:
                            ev.add("owner", segment, rel)
            continue
        if path.suffix.lower() in DOC_EXT:
            stats["doc files"] += 1
            docs_text.append((rel, text))
            for heading in re.findall(r"^(?:#{1,3}|={2,3})\s+(.+)$", text, re.M):
                for chunk in re.split(r"[:/,&()=-]| and ", heading):
                    if 0 < len(chunk.split()) <= 3:
                        ev.add("doc", chunk.strip(), rel)
            continue

        stats["source files"] += 1
        stats[f"*{path.suffix.lower() or path.name}"] += 1
        folders = []
        seen = set()
        for depth, segment in enumerate(parts[:-1]):
            if segment.startswith(("[", "@", "_")) or (
                depth and parts[depth - 1] in TLDS
            ):
                continue
            folder = "/".join(parts[: depth + 1]) + "/"
            folders.append(folder)
            ev.add("dir", segment.strip("()"), folder, folder)
            key = normalize(segment.strip("()"))
            if key and key not in seen:
                segment_files[key] += 1
                seen.add(key)

        stem = path.name.split(".")[0]
        # The file path places the module inside its folders, so the folders can become its parent.
        ev.add("module", stem, rel, rel)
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

    subjects = []
    if commits:
        try:
            subjects = subprocess.run(
                [
                    "git",
                    "-C",
                    str(repo),
                    "log",
                    "--no-merges",
                    "--format=%s",
                    "-n",
                    str(commits),
                ],
                capture_output=True,
                text=True,
                check=True,
            ).stdout.splitlines()
        except (OSError, subprocess.CalledProcessError):
            subjects = []
    stats["commit subjects"] = len(subjects)
    for subject in subjects:
        match = SCOPE.match(subject)
        if match:
            for scope in re.split(r"[,/ ]+", match.group(1)):
                ev.add("scope", scope, subject[:80])

    # Folder names under nearly every file are project roots, such as com/acme or the repository name.
    total = max(stats["source files"], 1)
    roots = {
        key
        for key, n in segment_files.items()
        if total >= 20 and n / total > ROOT_SHARE
    }
    roots |= {k for k in skip if k}
    return ev, {"stats": stats, "docs": docs_text, "subjects": subjects, "roots": roots}


def phrase_forms(key: tuple[str, ...]) -> list[str]:
    """Singular, plural, and joined forms of a key, as the labeler will match them."""
    head = " ".join(key[:-1])
    forms = []
    for last in (key[-1], plural(key[-1])):
        phrase = f"{head} {last}".strip()
        forms.append(phrase)
        if len(key) > 1:
            forms.append(phrase.replace(" ", ""))
    return list(dict.fromkeys(forms))


def choose(
    ev: Evidence, extra: dict, max_domains: int, min_families: int
) -> tuple[list[dict], list[dict], dict[str, float]]:
    """Keep candidates with creating evidence from enough families, best first."""
    subjects = [set(terms(s)) for s in extra["subjects"]]
    subjects = [words | {singular(w) for w in words} for words in subjects]

    rows = []
    for key, found in ev.kinds.items():
        kinds = Counter(found)
        joined = "".join(key)
        # A commit subject supports a key when it holds every word of the key, or the joined form.
        hits = sum(1 for words in subjects if set(key) <= words or joined in words)
        if hits:
            kinds["commit"] = hits
        creating = [k for k in kinds if k in CREATING]
        families = sorted({FAMILY[k] for k in kinds if kinds[k]})
        score = (
            len(families)
            + len([k for k in kinds if kinds[k]]) / 10
            + math.log1p(sum(kinds.values())) / 4
        )
        rows.append(
            {
                "key": key,
                "kinds": kinds,
                "creating": creating,
                "families": families,
                "score": score,
                "commit_share": hits / len(subjects) if subjects else 0.0,
            }
        )

    rows.sort(key=lambda r: (-r["score"], r["key"]))
    chosen, dropped = [], []
    for row in rows:
        reason = None
        if domain_id(row["key"]) in ("project", "unknown"):
            reason = "a name that the store reserves"
        elif row["key"] in extra["roots"]:
            reason = "a project root folder or the repository name"
        elif not row["creating"]:
            reason = "only documentation or commit words"
        elif len(row["families"]) < min_families:
            reason = f"one family of evidence ({row['families'][0]})"
        elif len(chosen) >= max_domains:
            reason = "below the domain limit"
        if reason:
            if len(dropped) < 40:
                dropped.append({**row, "reason": reason})
            continue
        chosen.append(row)

    broad = {
        domain_id(r["key"]): r["commit_share"]
        for r in chosen
        if r["commit_share"] > 0.05
    }
    return chosen, dropped, broad


def inside(path: str, folder: str) -> bool:
    return path != folder and path.startswith(folder)


def promote(chosen: list[dict], dropped: list[dict], ev: Evidence) -> list[dict]:
    """Keep a folder that groups two or more domains, even with structure evidence alone.

    A Go package "billing" that holds invoice.go and payment.go names the area that
    contains both. It becomes their parent domain.
    """
    out = list(chosen)
    for row in dropped:
        if row["reason"] != "one family of evidence (structure)":
            continue
        folders = [f for f in ev.dirs.get(row["key"], {}) if f.endswith("/")]
        children = [
            c
            for c in chosen
            if any(inside(p, f) for p in ev.dirs.get(c["key"], {}) for f in folders)
        ]
        if len(children) >= 2:
            row = {**row, "reason": None, "groups": [c["key"] for c in children]}
            out.append(row)

    dropped[:] = [r for r in dropped if not any(r["key"] == o["key"] for o in out)]
    return out


def nest(chosen: list[dict], ev: Evidence) -> dict[tuple, tuple]:
    """Make a domain a child when most of its folders sit inside one other domain's folder."""
    paths = {r["key"]: set(ev.dirs.get(r["key"], {})) for r in chosen}
    folders = {k: {f for f in v if f.endswith("/")} for k, v in paths.items()}

    parents = {}
    for row in chosen:
        mine_ = paths[row["key"]]
        if not mine_:
            continue
        best, share = None, 0.0
        for other in chosen:
            theirs = folders[other["key"]]
            if other["key"] == row["key"] or not theirs:
                continue
            within = sum(1 for p in mine_ if any(inside(p, t) for t in theirs))
            if within / len(mine_) > share:
                best, share = other["key"], within / len(mine_)
        if best and share >= 0.6:
            parents[row["key"]] = best
    # The store allows one level of nesting. A parent cannot have a parent.
    for child, parent in list(parents.items()):
        if parent in parents:
            parents[child] = parents[parent] if parents[parent] not in parents else None
            if parents[child] is None or parents[child] == child:
                del parents[child]
    return parents


def domain_id(key: tuple[str, ...]) -> str:
    return "_".join(key)


def describe(row: dict, ev: Evidence, docs: list[tuple[str, str]]) -> str:
    forms = phrase_forms(row["key"])
    sentence = ""
    for _, text in docs:
        for line in re.split(r"(?<=[.!?])\s+|\n", text):
            clean = line.strip(" #*->`")
            if 30 <= len(clean) <= 220 and set(terms(clean)) & set(forms):
                sentence = clean
                break
        if sentence:
            break
    found = ", ".join(f"{k} {row['kinds'][k]}" for k in KINDS if row["kinds"].get(k))
    text = f"{sentence} " if sentence else ""
    return (text + f"Evidence: {found}.").strip()[:400]


def build(
    repo: Path,
    max_domains: int = 30,
    min_families: int = 2,
    commits: int = 2000,
    limit: int = 50_000,
) -> dict:
    ev, extra = mine(repo, commits, limit)
    chosen, dropped, broad = choose(ev, extra, max_domains, min_families)
    chosen = promote(chosen, dropped, ev)
    parents = nest(chosen, ev)

    aliases: dict[tuple, list[str]] = {}
    owners: dict[str, set] = defaultdict(set)
    for row in chosen:
        name = " ".join(row["key"])
        forms = phrase_forms(row["key"]) + [
            s for s, _ in ev.surface[row["key"]].most_common(6)
        ]
        cleaned = []
        for form in forms:
            form = " ".join(terms(form))
            if (
                form
                and form != name
                and form not in cleaned
                and normalize(form.replace(" ", "_")) is not None
            ):
                cleaned.append(form)
        aliases[row["key"]] = cleaned
        for form in [name, *cleaned]:
            owners[form].add(row["key"])
    conflicts = {
        form: sorted("_".join(k) for k in keys)
        for form, keys in owners.items()
        if len(keys) > 1
    }

    domains = []
    for row in chosen:
        key = row["key"]
        entry = {
            "id": domain_id(key),
            "name": " ".join(key).capitalize(),
            "aliases": [a for a in aliases[key] if a not in conflicts],
            "description": describe(row, ev, extra["docs"]),
        }
        if key in parents:
            entry["parent"] = domain_id(parents[key])
        domains.append(entry)
    domains.sort(key=lambda d: (d.get("parent", d["id"]), "parent" in d, d["id"]))

    modules = {}
    for row in chosen:
        for folder, _ in ev.dirs[row["key"]].most_common():
            if not folder.endswith("/"):
                continue
            if (
                folder.rstrip("/").split("/")[-1].strip("()")
                and normalize(folder.rstrip("/").split("/")[-1].strip("()"))
                == row["key"]
            ):
                modules.setdefault(folder, domain_id(row["key"]))

    return {
        "catalog": {"version": 1, "domains": domains},
        "modules": dict(sorted(modules.items())),
        "chosen": chosen,
        "dropped": dropped,
        "broad": broad,
        "conflicts": conflicts,
        "evidence": ev,
        "stats": extra["stats"],
    }


def validate(catalog: dict) -> str:
    """Check the catalog with the store's own loader when it can be imported."""
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "domains.json"
        path.write_text(json.dumps(catalog))
        try:
            # The sibling MemConstruct checkout, as in pyproject.toml.
            sys.path.insert(0, str(ROOT.parent / "MemConstruct" / "src"))
            from mem_construct.classification.infrastructure.catalog_files import (
                catalog as load,
            )

            os.environ["MEMORY_CATALOG"] = str(path)
            load(Path(folder))
            return "The store's catalog loader accepts the file."
        except ImportError:
            pass
        finally:
            os.environ.pop("MEMORY_CATALOG", None)

    ids = [d["id"] for d in catalog["domains"]]
    nodes = {d["id"]: d for d in catalog["domains"]}
    if len(ids) != len(set(ids)):
        raise ValueError("Duplicate domain ID.")
    for d in catalog["domains"]:
        parent = d.get("parent")
        if d["id"] in ("project", "unknown") or not ID_PATTERN.fullmatch(d["id"]):
            raise ValueError(f"Invalid domain: {d['id']}")
        if parent and (parent not in nodes or nodes[parent].get("parent")):
            raise ValueError(f"Invalid parent for {d['id']}")

    return "The built-in checks pass. The store's loader was not importable with this Python."


def report(result: dict, repo: Path, check: str) -> str:
    ev = result["evidence"]
    stats = result["stats"]

    lines = [
        f"# Proposed domain catalog for {repo.name}",
        "",
        f"Source: `{repo}`. Read {stats['source files']} source files, {stats['doc files']} documentation files, "
        f"and {stats['commit subjects']} commit subjects. {check}",
        "",
        "File types read: "
        + ", ".join(
            f"{k[1:]} {v}"
            for k, v in sorted(stats.items(), key=lambda x: -x[1])
            if k.startswith("*")
        )[:400]
        + ".",
        "",
        "Review every domain and alias before you copy `domains.json` to `.memory/domains.json`.",
        "Remove a domain that is not a business area. Remove an alias that ordinary prompts use for other work.",
        "",
        "## Domains",
        "",
        "| ID | Parent | Aliases | Families | Evidence | Examples |",
        "|---|---|---|---|---|---|",
    ]

    by_id = {d["id"]: d for d in result["catalog"]["domains"]}
    for row in result["chosen"]:
        d = by_id[domain_id(row["key"])]
        found = ", ".join(
            f"{k} {row['kinds'][k]}" for k in KINDS if row["kinds"].get(k)
        )
        examples = "; ".join(
            f"{k}: {', '.join(v[:2])}"
            for k, v in ev.samples[row["key"]].items()
            if k in CREATING
        )
        lines.append(
            f"| `{d['id']}` | {d.get('parent', '')} | {', '.join(d['aliases'])} | {', '.join(row['families'])} | {found} | {examples.replace('|', '/')} |"
        )

    if result["broad"]:
        lines += ["", "## Broad words to review", ""]
        lines += [
            f"- `{key}` occurs in {share:.0%} of commit subjects. It may label tasks that are not about this domain."
            for key, share in sorted(result["broad"].items(), key=lambda x: -x[1])
        ]
    if result["conflicts"]:
        lines += ["", "## Aliases removed because two domains share them", ""]
        lines += [
            f"- `{form}`: {', '.join(keys)}"
            for form, keys in sorted(result["conflicts"].items())
        ]

    lines += [
        "",
        "## Candidates not taken",
        "",
        "| Candidate | Reason | Evidence |",
        "|---|---|---|",
    ]
    for row in result["dropped"]:
        found = ", ".join(
            f"{k} {row['kinds'][k]}" for k in KINDS if row["kinds"].get(k)
        )
        lines.append(f"| {' '.join(row['key'])} | {row['reason']} | {found} |")
    lines += [
        "",
        "## Next steps",
        "",
        "1. Edit `domains.json`: merge synonyms, remove technical areas, and add the words people use in tasks.",
        "2. Label 50 to 100 past tasks of this repository by hand with these IDs.",
        "3. Run the keyword labeler on those tasks with this catalog and with the edited one. Compare the domain accuracy.",
        "",
    ]

    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument(
        "repo", type=Path, help="The repository to read. The script does not change it."
    )
    parser.add_argument(
        "--out",
        type=Path,
        required=True,
        help="An output folder outside the repository.",
    )
    parser.add_argument("--max-domains", type=int, default=30)
    parser.add_argument(
        "--min-families",
        type=int,
        default=2,
        help="Families of evidence a domain needs: structure, data, interface, history, docs.",
    )
    parser.add_argument(
        "--commits",
        type=int,
        default=2000,
        help="Commit subjects to read; 0 skips git.",
    )
    parser.add_argument("--max-files", type=int, default=50_000)

    args = parser.parse_args()
    repo, out = args.repo.expanduser().resolve(), args.out.expanduser().resolve()
    if not repo.is_dir():
        parser.error(f"{repo} is not a folder.")
    if out == repo or repo in out.parents:
        parser.error(
            "Write the output outside the repository. The script only reads the repository."
        )

    result = build(
        repo, args.max_domains, args.min_families, args.commits, args.max_files
    )
    check = validate(result["catalog"])

    out.mkdir(parents=True, exist_ok=True)
    (out / "domains.json").write_text(json.dumps(result["catalog"], indent=2) + "\n")
    (out / "modules.json").write_text(json.dumps(result["modules"], indent=2) + "\n")
    (out / "evidence.md").write_text(report(result, repo, check))
    print(
        f"{len(result['catalog']['domains'])} domains, {len(result['modules'])} module prefixes. {check}"
    )
    print(
        f"Wrote {out / 'domains.json'}, {out / 'modules.json'}, and {out / 'evidence.md'}."
    )


if __name__ == "__main__":
    main()
