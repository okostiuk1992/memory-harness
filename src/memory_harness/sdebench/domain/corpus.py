"""Split corpus documents into store records, and name the evidence of each record."""

# The store refuses a claim over 2,000 characters.
RECORD_CHARS = 2000
# Every corpus document becomes a fact. A separate kind for the decision commit would
# tell the store which document holds the answer.
KIND = "fact"
EVIDENCE = "sde-bench corpus document {id}"
CORPUS_TASK = "corpus"
TARGET_TASK = "target"


def evidence_of(document_id: str) -> str:
    return EVIDENCE.format(id=document_id)


def source_of(evidence: str) -> str:
    """Return the corpus document ID that the evidence of a record names."""
    return evidence.removeprefix(evidence_of(""))


def parts(text: str, limit: int = RECORD_CHARS) -> list[str]:
    """Split a document at line breaks into parts of at most `limit` characters.

    A conversation has one turn on each line, so each part keeps whole turns. A line over
    the limit is split at spaces, and a word over the limit is cut.
    """
    pieces: list[str] = []
    for line in text.strip().splitlines():
        line = line.strip()
        while len(line) > limit:
            cut = line.rfind(" ", 0, limit + 1)
            if cut <= 0:
                cut = limit
            pieces.append(line[:cut].strip())
            line = line[cut:].strip()
        if line:
            pieces.append(line)

    chunks: list[str] = []
    current = ""
    for piece in pieces:
        joined = f"{current}\n{piece}" if current else piece
        if len(joined) <= limit:
            current = joined
        else:
            chunks.append(current)
            current = piece
    if current:
        chunks.append(current)
    return chunks


def positive_setting(
    name: str, raw: str, default: int, highest: int | None = None
) -> int:
    """Check the text of a positive integer setting. An empty text gives the default."""
    raw = raw.strip()
    if not raw:
        return default
    if not raw.isdigit() or int(raw) < 1:
        raise ValueError(f"{name} must be a positive integer.")
    value = int(raw)
    if highest is not None and value > highest:
        raise ValueError(f"{name} must be at most {highest}.")
    return value
