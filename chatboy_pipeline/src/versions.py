"""Scorer versions are immutable once they have produced scores.

A version = its config file + the prompt files it points to. We hash all of them.
After a run finishes the version is locked. If anything about it changes later, scoring refuses to run:
make a new version file (V2.json, new prompt files) instead of editing the old one.
"""
from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
REGISTRY = ROOT / "scorer_versions" / "registry.json"
# Kept for reference/backward compatibility; load_version no longer depends on this fixed
# list -- it reads whichever *_system / *_user keys a given version file actually declares,
# so a version can use a different rubric's prompt files (e.g. the holistic rubric's
# holistic_system / holistic_user) without changing this module.
PROMPT_KEYS = ["detection_system", "detection_user", "reasoning_system", "reasoning_user"]


def load_version(name: str) -> dict:
    path = ROOT / "scorer_versions" / f"{name}.json"
    if not path.exists():
        raise FileNotFoundError(f"No version file {path}")
    cfg = json.loads(path.read_text(encoding="utf-8"))
    prompt_keys = [k for k in cfg if k.endswith("_system") or k.endswith("_user")]
    cfg["prompts"] = {k: (ROOT / cfg[k]).read_text(encoding="utf-8") for k in prompt_keys}
    cfg["hash"] = version_hash(cfg)
    return cfg


def version_hash(cfg: dict) -> str:
    material = {k: v for k, v in cfg.items() if k not in ("hash", "notes")}
    blob = json.dumps(material, sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()[:16]


def _read_registry() -> dict:
    return json.loads(REGISTRY.read_text(encoding="utf-8")) if REGISTRY.exists() else {}


def check_and_register(cfg: dict) -> None:
    """Raise if a locked version has been edited; otherwise record its hash."""
    reg = _read_registry()
    entry = reg.get(cfg["version"])
    if entry and entry["locked"] and entry["hash"] != cfg["hash"]:
        raise RuntimeError(
            f"Version {cfg['version']} has already produced scores and has since been edited "
            f"(registered {entry['hash']}, now {cfg['hash']}). Create a new version instead of editing it."
        )
    if not entry or entry["hash"] != cfg["hash"]:
        reg[cfg["version"]] = {"hash": cfg["hash"], "locked": False,
                               "registered_at": datetime.now(timezone.utc).isoformat()}
        REGISTRY.write_text(json.dumps(reg, indent=2), encoding="utf-8")


def lock(cfg: dict) -> None:
    reg = _read_registry()
    reg[cfg["version"]]["locked"] = True
    REGISTRY.write_text(json.dumps(reg, indent=2), encoding="utf-8")
