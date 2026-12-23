"""Settings, read once from the environment (or a .env file next to the repo).

Everything has a sensible default, so a fresh clone runs with no setup beyond
Ollama and a pulled model.
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path


def _load_dotenv() -> None:
    env = Path(__file__).resolve().parent.parent / ".env"
    if not env.is_file():
        return
    for line in env.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


def _base() -> Path:
    return Path(os.environ.get("LOCALAPPDATA") or str(Path.home() / ".local" / "share"))


def _default_data_dir() -> Path:
    return _base() / "Nyx"


def migrate_old_data(data_dir: Path) -> None:
    """The project used to be called Cortana: move that data folder over, memories and all."""
    old = _base() / "Cortana"
    if data_dir != _default_data_dir() or not old.is_dir() or data_dir.exists():
        return
    try:
        old.rename(data_dir)
        for a, b in (("cortana.db", "nyx.db"), ("cortana.log", "nyx.log")):
            if (data_dir / a).exists() and not (data_dir / b).exists():
                (data_dir / a).rename(data_dir / b)
    except OSError:
        pass


@dataclass
class Config:
    model: str = "qwen3:4b-instruct-2507-q4_K_M"
    ollama_url: str = "http://localhost:11434"
    # the brain: "ollama" (local, the default), "anthropic", or "openai" (any OpenAI-compatible API)
    provider: str = "ollama"
    api_key: str = ""
    base_url: str = ""
    num_ctx: int = 8192
    temperature: float = 0.7          # her wit needs a little room
    max_tool_steps: int = 6
    history_messages: int = 16

    whisper_model: str = "base.en"
    voice: str = "af_heart:0.6+af_kore:0.4|fx"    # a blend of stock voices, with shimmer
    voice_speed: float = 0.95
    name: str = "Nyx"                 # what she's called; the wake word unless NYX_WAKE_WORD says otherwise
    wake_word: str = "nyx"

    ui_port: int = 8765
    home_city: str = ""
    data_dir: Path = field(default_factory=_default_data_dir)

    @property
    def db_path(self) -> Path:
        return self.data_dir / "nyx.db"

    @property
    def audit_path(self) -> Path:
        return self.data_dir / "audit.jsonl"

    @classmethod
    def from_env(cls) -> "Config":
        _load_dotenv()
        c = cls()
        e = os.environ.get
        c.provider = e("NYX_PROVIDER", c.provider).strip().lower()
        if c.provider in ("anthropic", "claude"):
            c.api_key = e("NYX_API_KEY") or e("ANTHROPIC_API_KEY") or ""
            c.base_url = e("NYX_BASE_URL", "https://api.anthropic.com")
            c.model = "claude-haiku-5-5"            # quick and cheap; any Claude model works
        elif c.provider != "ollama":
            c.api_key = e("NYX_API_KEY") or e("OPENAI_API_KEY") or ""
            c.base_url = e("NYX_BASE_URL", "https://api.openai.com/v1")
            c.model = ""                            # no safe default: name one with NYX_MODEL
        c.base_url = c.base_url.rstrip("/")
        c.model = e("NYX_MODEL", c.model)
        c.ollama_url = e("OLLAMA_URL", c.ollama_url).rstrip("/")
        c.num_ctx = int(e("NYX_NUM_CTX", c.num_ctx))
        c.whisper_model = e("NYX_WHISPER", c.whisper_model)
        c.voice = e("NYX_VOICE", c.voice)
        c.ui_port = int(e("NYX_PORT", c.ui_port))
        c.home_city = e("NYX_CITY", c.home_city)
        c.name = e("NYX_NAME", c.name).strip() or "Nyx"
        c.wake_word = e("NYX_WAKE_WORD", c.name).strip().lower()
        if e("NYX_DATA"):
            c.data_dir = Path(e("NYX_DATA"))
        return c
