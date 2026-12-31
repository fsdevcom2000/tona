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
    ffmpeg: str = field(default_factory=lambda: os.getenv("FFMPEG", "ffmpeg"))
    record_max_minutes: int = field(default_factory=lambda: min(120, max(1, int(os.getenv("RECORD_MAX_MINUTES", "120")))))
    record_quota_mb: int = field(default_factory=lambda: int(os.getenv("RECORD_QUOTA_MB", "1024")))
    record_keep_days: int = field(default_factory=lambda: max(1, int(os.getenv("RECORD_KEEP_DAYS", "7"))))
    record_max_concurrent: int = field(default_factory=lambda: max(1, int(os.getenv("RECORD_MAX_CONCURRENT", "4"))))
    user_max_playlists: int = field(default_factory=lambda: int(os.getenv("USER_MAX_PLAYLISTS", "20")))
    user_max_stations: int = field(default_factory=lambda: int(os.getenv("USER_MAX_STATIONS", "5000")))
    cookie_secure: bool = field(default_factory=lambda: _flag("COOKIE_SECURE"))
    proxy_streams: bool = field(default_factory=lambda: _flag("PROXY_STREAMS", "true"))
    allow_loopback: bool = field(default_factory=lambda: _flag("ALLOW_LOOPBACK"))
