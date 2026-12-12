"""Insert a candidate's editable text into the incumbent's fixed lines, so fixed lines cannot change by construction."""
from __future__ import annotations

from rsi.triage.prompt import replace_editable, validate_template


def assemble(incumbent_prompt: str, editable: str) -> str:
    """Raises TemplateError if the result is not a valid prompt template."""
    out = replace_editable(incumbent_prompt, editable.strip())
    validate_template(out)
    return out
