import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parents[2]

load_dotenv(PROJECT_ROOT / ".env")

SPOTIFY_SCOPES = [
    "playlist-read-private",
    "playlist-read-collaborative",
    "playlist-modify-private",
    "playlist-modify-public",
]


@dataclass(frozen=True)
class Settings:
    spotify_client_id: str
    redirect_uri: str
    frontend_url: str
    database_path: Path

    @property
    def spotify_configured(self) -> bool:
        return bool(self.spotify_client_id)


def load_settings() -> Settings:
    db_path = Path(os.getenv("DATABASE_PATH", "data/playlist_manager.db"))
    if not db_path.is_absolute():
        db_path = PROJECT_ROOT / db_path
    return Settings(
        spotify_client_id=os.getenv("SPOTIFY_CLIENT_ID", "").strip(),
        redirect_uri=os.getenv(
            "SPOTIFY_REDIRECT_URI", "http://127.0.0.1:8000/api/auth/callback"
        ).strip(),
        frontend_url=os.getenv("FRONTEND_URL", "http://127.0.0.1:5173").strip().rstrip("/"),
        database_path=db_path,
    )


settings = load_settings()
