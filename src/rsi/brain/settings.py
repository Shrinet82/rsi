"""Brain settings: rsi.app's defaults, overridden by environment variables (product_design.md section 11)."""
from __future__ import annotations

import os
from typing import Mapping

from rsi.app import DEFAULTS
from rsi.config import Config


class SettingsError(Exception):
    pass


def load(env: Mapping[str, str] = os.environ) -> Config:
    """RSI_BRAIN_TOKEN (at least 32 characters) is required; AWS_REGION is required for Bedrock."""
    values = dict(DEFAULTS)
    values.update({"call_timeout_s": 20, "provider_retries": 1, "workers": 4})  # Go's job backoff does the retrying
    token = env.get("RSI_BRAIN_TOKEN", "")
    if len(token) < 32:
        raise SettingsError("RSI_BRAIN_TOKEN must be at least 32 characters (openssl rand -hex 32)")
    provider = env.get("RSI_BRAIN_PROVIDER", "bedrock")
    if provider not in ("bedrock", "fake"):
        raise SettingsError("RSI_BRAIN_PROVIDER must be bedrock or fake")
    if provider == "bedrock":
        region = env.get("AWS_REGION", "")
        if not region:
            raise SettingsError("AWS_REGION is required")
        values["aws_region"], values["aws_regions"] = region, [region]
    if env.get("RSI_MODEL"):
        values["model"] = env["RSI_MODEL"]
    values.update({"provider": provider, "brain_token": token, "aws_profile": env.get("AWS_PROFILE") or None})
    return Config(values)
