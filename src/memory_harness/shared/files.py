"""Hash files and modules, and read and write the JSON files of a run."""

import hashlib
import inspect
import json
from collections.abc import Sequence
from pathlib import Path
from types import ModuleType
from typing import Any


def file_sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def files_sha256(paths: Sequence[Path]) -> str:
    """Return one hash of the bytes of the files, joined in the given order."""
    digest = hashlib.sha256()
    for path in paths:
        digest.update(path.read_bytes())
    return digest.hexdigest()


def module_sha256(module: ModuleType) -> str:
    return file_sha256(Path(inspect.getfile(module)))


def modules_sha256(modules: Sequence[ModuleType]) -> dict[str, str]:
    """Return the hash of each module file, by module name, in the given order."""
    return {m.__name__: module_sha256(m) for m in modules}


def read_json(path: Path) -> Any:
    return json.loads(path.read_text())


def read_json_object(path: Path) -> dict[str, Any]:
    """Read a JSON file that must hold one object."""
    data = read_json(path)
    if not isinstance(data, dict):
        raise ValueError(f"{path} does not hold a JSON object.")
    return data


def write_json(path: Path, value: object) -> None:
    """Write the value with an indent of 2 and a final line break."""
    path.write_text(json.dumps(value, indent=2) + "\n")


def replace_json(path: Path, value: object) -> None:
    """Write UTF-8 JSON through a temporary file, so a reader never sees a partial file."""
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(value, indent=2, ensure_ascii=False) + "\n")
    temp.replace(path)
