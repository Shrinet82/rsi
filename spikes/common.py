"""Spike-local helpers (Stage 0 does not import Stage 1 code): prompt rendering, policy truth, Bedrock calls."""
from __future__ import annotations

import json
import re
import time
from pathlib import Path

import boto3
import yaml
from botocore.config import Config

ROOT = Path(__file__).resolve().parents[1]
PROFILE = "new-account"
REGION = "us-east-1"
CLASSIFIER = "us.amazon.nova-lite-v1:0"
PROPOSER = "mistral.mistral-large-3-675b-instruct"
PRICES = {CLASSIFIER: (0.06, 0.24), PROPOSER: (0.50, 1.50)}  # USD per million tokens, input and output

TOKEN = re.compile(r"\{\{(AREAS|PRIORITIES|EXAMPLES|TICKET)\}\}")


def load_yaml(name: str):
    return yaml.safe_load((ROOT / "data" / name).read_text())


def load_jsonl(path: Path):
    return [json.loads(x) for x in path.read_text().splitlines() if x.strip()]


def client():
    sess = boto3.Session(profile_name=PROFILE, region_name=REGION)
    return sess.client("bedrock-runtime", config=Config(retries={"max_attempts": 1}, read_timeout=60))


def render(template: str, team: dict, ticket: str) -> tuple[str, str]:
    areas = "\n".join(f"- {n}: {a['description']}" for n, a in team["areas"].items())
    values = {"AREAS": areas, "PRIORITIES": "P1, P2, P3", "EXAMPLES": "", "TICKET": ticket.replace('"""', "")}
    text = TOKEN.sub(lambda m: values[m.group(1)], template)
    lines = text.split("\n")
    idx = max(i for i, line in enumerate(lines) if line == "Message:")
    return "\n".join(lines[:idx]), "\n".join(lines[idx:])


def schema_for(team: dict) -> dict:
    return {
        "type": "object",
        "additionalProperties": False,
        "required": ["is_ticket", "area", "priority"],
        "properties": {
            "is_ticket": {"type": "boolean"},
            "area": {"enum": list(team["areas"]) + ["none"]},
            "priority": {"enum": ["P1", "P2", "P3"]},
        },
    }


def parse(text: str):
    try:
        return json.loads(text[text.index("{") : text.rindex("}") + 1])
    except (ValueError, json.JSONDecodeError):
        return None


def converse(rt, model: str, system: str, user: str, max_tokens: int = 200):
    """One Bedrock Converse call at temperature 0. Returns (text, in_tokens, out_tokens, seconds)."""
    t0 = time.time()
    r = rt.converse(
        modelId=model,
        system=[{"text": system}],
        messages=[{"role": "user", "content": [{"text": user}]}],
        inferenceConfig={"maxTokens": max_tokens, "temperature": 0},
    )
    blocks = [b["text"] for b in r["output"]["message"]["content"] if "text" in b]
    u = r["usage"]
    return (blocks[-1] if blocks else ""), u["inputTokens"], u["outputTokens"], time.time() - t0


def cost(model: str, tin: int, tout: int) -> float:
    pin, pout = PRICES[model]
    return (tin * pin + tout * pout) / 1e6


def policy_truth(policy: dict):
    """Return a function (component, severity) -> (area, priority) for one policy file."""
    comp_to_area = {c: a for a, v in policy["areas"].items() for c in v["components"]}
    sev = policy["severity_to_priority"]

    def truth(component: str, severity: str):
        area = comp_to_area.get(component)
        if area is None:
            return None
        return area, sev.get(severity, sev["*"])

    return truth
