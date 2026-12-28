import os
from dataclasses import dataclass, field
from pathlib import Path


def _flag(name: str, default: str = "false") -> bool:
    return os.getenv(name, default).strip().lower() in {"1", "true", "yes", "on"}


@dataclass
class Settings:
    data_dir: Path = field(default_factory=lambda: Path(os.getenv("DATA_DIR", "../data")))
    static_dir: Path = field(default_factory=lambda: Path(os.getenv("STATIC_DIR", "../frontend/dist")))
    default_playlist_url: str = field(default_factory=lambda: os.getenv("DEFAULT_PLAYLIST_URL", "").strip())
    refresh_minutes: int = field(default_factory=lambda: max(1, int(os.getenv("REFRESH_MINUTES", "30"))))
    admin_username: str = field(default_factory=lambda: os.getenv("ADMIN_USERNAME", "").strip() or "admin")
    admin_password: str = field(default_factory=lambda: os.getenv("ADMIN_PASSWORD", ""))
    cookie_secure: bool = field(default_factory=lambda: _flag("COOKIE_SECURE"))
    proxy_streams: bool = field(default_factory=lambda: _flag("PROXY_STREAMS", "true"))
    allow_loopback: bool = field(default_factory=lambda: _flag("ALLOW_LOOPBACK"))
