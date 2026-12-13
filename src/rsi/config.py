"""Configuration loading. Keys are unique across the four files, so `--set key=value` addresses any key.

Precedence: file defaults, then the `small` profile, then `weeks` / `drift_week` flags, then `--set`.
An unknown key is an error.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml

REPO_ROOT = Path(__file__).resolve().parents[2]
CONFIG_FILES = ("experiment.yaml", "gate.yaml", "providers.yaml", "prereg.yaml")
PROFILES = ("small", "long")


class ConfigError(Exception):
    pass


class Config:
    """Flat key-value view with attribute access."""

    def __init__(self, values: dict[str, Any]):
        object.__setattr__(self, "_v", dict(values))

    def __getattr__(self, name: str) -> Any:
        try:
            return self._v[name]
        except KeyError:
            raise AttributeError(name) from None

    def __setattr__(self, name: str, value: Any) -> None:
        raise AttributeError("Config is read-only")

    def __contains__(self, name: str) -> bool:
        return name in self._v

    def get(self, name: str, default: Any = None) -> Any:
        return self._v.get(name, default)

    def as_dict(self) -> dict[str, Any]:
        return dict(self._v)


def _coerce(raw: str, like: Any) -> Any:
    if isinstance(like, bool):
        return raw.lower() in ("1", "true", "yes")
    if isinstance(like, int):
        return int(raw)
    if isinstance(like, float):
        return float(raw)
    return yaml.safe_load(raw)


def load_config(
    root: Path = REPO_ROOT,
    profile: str | None = None,
    weeks: int | None = None,
    drift_week: int | None = None,
    overrides: list[str] | dict[str, Any] | None = None,
) -> Config:
    values: dict[str, Any] = {}
    profiles: dict[str, dict[str, Any]] = {}
    for fname in CONFIG_FILES:
        data = yaml.safe_load((root / "config" / fname).read_text()) or {}
        for key, val in data.items():
            if key in PROFILES:
                profiles[key] = val
                continue
            if key in values:
                raise ConfigError(f"duplicate key {key!r} in {fname}")
            values[key] = val
    if profile is not None:
        if profile not in profiles:
            raise ConfigError(f"unknown profile {profile!r}")
        for key, val in profiles[profile].items():
            if key not in values:
                raise ConfigError(f"profile {profile!r} sets unknown key {key!r}")
            values[key] = val
    for key, val in (("weeks", weeks), ("drift_week", drift_week)):
        if val is not None:
            values[key] = val
    items: list[tuple[str, Any]] = []
    if isinstance(overrides, dict):
        items = list(overrides.items())
    elif overrides:
        for spec in overrides:
            if "=" not in spec:
                raise ConfigError(f"--set expects key=value, got {spec!r}")
            key, raw = spec.split("=", 1)
            if key not in values:
                raise ConfigError(f"unknown key {key!r}")
            items.append((key, _coerce(raw, values[key])))
    for key, val in items:
        if key not in values:
            raise ConfigError(f"unknown key {key!r}")
        values[key] = val
    return Config(values)
