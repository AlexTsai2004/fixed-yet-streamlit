"""OpenAI-compatible AIR client with JSON and text caching."""

from __future__ import annotations

import hashlib
import json
import os
import tempfile
from pathlib import Path
from typing import Any

import requests
from dotenv import load_dotenv

try:
    import streamlit as st
except Exception:
    st = None


load_dotenv()


def _configured_secrets() -> dict:
    try:
        if st is not None and any(Path(path).expanduser().exists() for path in st.get_option("secrets.files")):
            return st.secrets.to_dict()
    except (OSError, ValueError):
        return {}
    return {}


_SECRETS = _configured_secrets()


def _setting(name: str, default: str = "") -> str:
    value = _SECRETS.get(name)
    return str(value) if value is not None else os.getenv(name, default)


AIR_BASE_URL = _setting("AIR_BASE_URL").rstrip("/")
AIR_API_KEY = _setting("AIR_API_KEY")
AIR_MODEL = _setting("AIR_MODEL")
DEMO_MODE = _setting("DEMO_MODE", "0")


def is_available() -> bool:
    """Return whether live AIR requests are enabled."""
    return bool(AIR_BASE_URL and AIR_API_KEY and AIR_MODEL and DEMO_MODE != "1")


def cached_json(system: str, user: str, cache_name: str) -> dict | None:
    """Read a cached classification without making a live request."""
    cached = _read_cache(cache_name, _cache_key(system, user))
    return cached if isinstance(cached, dict) else None


def _cache_path(cache_name: str) -> Path:
    return Path("data/cache") / f"{cache_name}.json"


def _cache_key(system: str, user: str) -> str:
    return hashlib.sha256((system + user).encode("utf-8")).hexdigest()


def _read_cache(cache_name: str, key: str) -> Any:
    try:
        with _cache_path(cache_name).open(encoding="utf-8") as handle:
            payload = json.load(handle)
        if not isinstance(payload, dict):
            return None
        if key in payload:
            return payload[key]
        if payload.get("key") == key:
            return payload.get("result")
    except (OSError, json.JSONDecodeError, AttributeError, TypeError):
        pass
    return None


def _write_cache(cache_name: str, key: str, result: Any) -> None:
    path = _cache_path(cache_name)
    path.parent.mkdir(parents=True, exist_ok=True)
    payload: dict[str, Any] = {}
    try:
        if path.exists():
            with path.open(encoding="utf-8") as handle:
                existing = json.load(handle)
            if isinstance(existing, dict):
                if "key" in existing and "result" in existing:
                    payload[existing["key"]] = existing["result"]
                else:
                    payload.update(existing)
        payload[key] = result
        temporary_path = None
        try:
            with tempfile.NamedTemporaryFile(
                mode="w",
                encoding="utf-8",
                dir=path.parent,
                prefix=f".{path.name}.",
                suffix=".tmp",
                delete=False,
            ) as handle:
                temporary_path = Path(handle.name)
                json.dump(payload, handle, ensure_ascii=False, indent=2)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temporary_path, path)
        finally:
            if temporary_path is not None and temporary_path.exists():
                temporary_path.unlink()
    except (OSError, json.JSONDecodeError, TypeError, ValueError):
        return


def _request(system: str, user: str) -> str | None:
    if not is_available():
        return None

    try:
        response = requests.post(
            f"{AIR_BASE_URL}/chat/completions",
            headers={
                "Authorization": f"Bearer {AIR_API_KEY}",
                "Content-Type": "application/json",
            },
            json={
                "model": AIR_MODEL,
                "messages": [
                    {"role": "system", "content": system},
                    {"role": "user", "content": user},
                ],
                "temperature": 0,
            },
            timeout=60,
        )
        response.raise_for_status()
        data = response.json()
        return str(data["choices"][0]["message"]["content"])
    except (requests.RequestException, KeyError, IndexError, TypeError, ValueError):
        return None


def _strip_json_fence(text: str) -> str:
    marker = "```"
    stripped = text.strip()
    if stripped.lower().startswith("```json") and stripped.endswith(marker):
        return stripped[len("```json") : -len(marker)].strip()
    if stripped.startswith(marker) and stripped.endswith(marker):
        return stripped[len(marker) : -len(marker)].strip()
    return stripped


def chat_json(system: str, user: str, cache_name: str) -> dict | None:
    key = _cache_key(system, user)
    cached = cached_json(system, user, cache_name)
    if cached is not None:
        return cached
    if DEMO_MODE == "1":
        return None

    for _ in range(2):
        text = _request(system, user)
        if text is None:
            continue
        try:
            result = json.loads(_strip_json_fence(text))
        except json.JSONDecodeError:
            continue
        if isinstance(result, dict):
            _write_cache(cache_name, key, result)
            return result
    return None


def chat_text(system: str, user: str, cache_name: str) -> str | None:
    key = _cache_key(system, user)
    cached = _read_cache(cache_name, key)
    if isinstance(cached, str):
        return cached
    if DEMO_MODE == "1":
        return None

    text = _request(system, user)
    if text is None:
        return None
    result = text.strip()
    if not result:
        return None
    _write_cache(cache_name, key, result)
    return result


if __name__ == "__main__":
    print(
        chat_json(
            "只回 JSON。",
            "請回答 ok，格式為 answer 欄位。",
            "main_check",
        )
    )
