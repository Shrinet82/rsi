"""Model providers: Bedrock (default), a fake for tests, a cache wrapper and the call budget."""
from __future__ import annotations

import json


def parse_json_object(text: str) -> dict | None:
    """Parse the JSON object between the first `{` and the last `}`; None if there is none or it is invalid."""
    try:
        obj = json.loads(text[text.index("{") : text.rindex("}") + 1])
    except (ValueError, json.JSONDecodeError):
        return None
    return obj if isinstance(obj, dict) else None
