"""Dataset and chatter loading."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path


def load_dataset(path: Path) -> list[dict]:
    return [json.loads(line) for line in Path(path).read_text().splitlines() if line.strip()]


def dataset_hash(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def load_chatter(path: Path) -> list[str]:
    return [x for x in Path(path).read_text().splitlines() if x.strip()]
