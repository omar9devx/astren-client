"""High-speed JSON helpers backed by orjson (Rust) with transparent stdlib json fallback."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

try:
    import orjson  # type: ignore[import-not-found]
    JSON_BACKEND = "orjson"
except ImportError:
    orjson = None
    JSON_BACKEND = "stdlib"


def loads(raw: str | bytes | bytearray | memoryview) -> Any:
    """Parse JSON from str or bytes using orjson when available, else stdlib json."""
    if orjson is not None:
        return orjson.loads(raw)
    if isinstance(raw, (bytes, bytearray, memoryview)):
        return json.loads(bytes(raw).decode("utf-8"))
    return json.loads(raw)


def dumps(obj: Any, *, indent: bool = False) -> str:
    """Serialize obj to a UTF-8 JSON string using orjson when available, else stdlib json."""
    if orjson is not None:
        opts = orjson.OPT_INDENT_2 if indent else 0
        try:
            return orjson.dumps(obj, option=opts).decode("utf-8")
        except TypeError:
            pass
    if indent:
        return json.dumps(obj, indent=2, ensure_ascii=False)
    return json.dumps(obj, separators=(",", ":"), ensure_ascii=False)


def load_file(path: Path | str) -> Any:
    """Read and parse a JSON file from disk."""
    p = Path(path)
    if orjson is not None:
        return orjson.loads(p.read_bytes())
    return json.loads(p.read_text(encoding="utf-8"))


def dump_file(path: Path | str, obj: Any, *, indent: bool = True) -> None:
    """Serialize obj as UTF-8 JSON and write to path."""
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(dumps(obj, indent=indent), encoding="utf-8")
