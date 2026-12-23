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


def _default_data_dir() -> Path:
    base = os.environ.get("LOCALAPPDATA") or str(Path.home() / ".local" / "share")
    return Path(base) / "Cortana"


@dataclass
class Config:
    model: str = "qwen3:4b-instruct-2507-q4_K_M"
    ollama_url: str = "http://localhost:11434"
    num_ctx: int = 8192
    temperature: float = 0.4
    max_tool_steps: int = 6
    history_messages: int = 16

    whisper_model: str = "base.en"
    voice: str = "af_heart"
    voice_speed: float = 0.98
    wake_word: str = "cortana"

    ui_port: int = 8765
    home_city: str = ""
    data_dir: Path = field(default_factory=_default_data_dir)

    @property
    def db_path(self) -> Path:
        return self.data_dir / "cortana.db"

    @property
    def audit_path(self) -> Path:
        return self.data_dir / "audit.jsonl"

    @classmethod
    def from_env(cls) -> "Config":
        _load_dotenv()
        c = cls()
        e = os.environ.get
        c.model = e("CORTANA_MODEL", c.model)
        c.ollama_url = e("OLLAMA_URL", c.ollama_url).rstrip("/")
        c.num_ctx = int(e("CORTANA_NUM_CTX", c.num_ctx))
        c.whisper_model = e("CORTANA_WHISPER", c.whisper_model)
        c.voice = e("CORTANA_VOICE", c.voice)
        c.ui_port = int(e("CORTANA_PORT", c.ui_port))
        c.home_city = e("CORTANA_CITY", c.home_city)
        if e("CORTANA_DATA"):
            c.data_dir = Path(e("CORTANA_DATA"))
        return c
