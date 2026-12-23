"""Nyx: a local, voice-driven desktop assistant with an animated 3D avatar."""
__version__ = "1.0.0"

from .config import _load_dotenv as _env

_env()          # .env settings (her name for you, the model...) apply before anything reads them
