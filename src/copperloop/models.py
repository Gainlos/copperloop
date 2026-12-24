"""Opt-in credential resolution for the official DeepSeek endpoint."""

import os
from pathlib import Path

import yaml
from pydantic_ai.models.openai import OpenAIChatModel
from pydantic_ai.providers.deepseek import DeepSeekProvider

DEFAULT_MODEL = "deepseek:deepseek-flash"


def dsh_key() -> str:
    home = Path(os.environ.get("DSH_HOME") or Path.home() / ".dsh").expanduser()
    try:
        data = yaml.safe_load((home / ".credentials.yaml").read_text(encoding="utf-8"))
        key = data["refs"]["DEEPSEEK_API_KEY"]
        if isinstance(key, str) and key.strip():
            return key.strip()
    except (OSError, UnicodeError, yaml.YAMLError, KeyError, TypeError):
        pass  # YAML diagnostics can contain the entire credential line.
    raise ValueError("No readable DeepSeek key in dsh. Set DEEPSEEK_API_KEY and omit --dsh.")


def live_model(identifier: str, *, dsh: bool):
    if identifier.startswith("deepseek:"):
        name = identifier.removeprefix("deepseek:")
        if not name or not all(c.isalnum() or c in "-._" for c in name):
            raise ValueError("Expected deepseek:MODEL_NAME")
        key = dsh_key() if dsh else os.getenv("DEEPSEEK_API_KEY")
        if not key:
            raise ValueError("Set DEEPSEEK_API_KEY or pass --dsh to read the local dsh key.")
        return OpenAIChatModel(name, provider=DeepSeekProvider(api_key=key))
    if dsh:
        raise ValueError("--dsh is restricted to the official deepseek: provider")
    return identifier
