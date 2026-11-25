"""Write the three files of a catalog draft into the output folder."""

import json
from pathlib import Path
from typing import Any


def write_proposal(
    out: Path, draft: dict[str, Any], modules: dict[str, str], evidence: str
) -> tuple[Path, Path, Path]:
    """Write domains.json, modules.json, and evidence.md. Return their paths."""
    paths = (out / "domains.json", out / "modules.json", out / "evidence.md")
    out.mkdir(parents=True, exist_ok=True)
    paths[0].write_text(json.dumps(draft, indent=2) + "\n")
    paths[1].write_text(json.dumps(modules, indent=2) + "\n")
    paths[2].write_text(evidence)
    return paths
