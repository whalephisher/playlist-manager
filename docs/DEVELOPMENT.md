# Development

Local web app: FastAPI backend + React/Vite frontend. Spotify Web API only. No paid AI services.

Marketing version for the first public cut is **0.1.0**. Keep [CHANGELOG.md](../CHANGELOG.md) and git tags (`v0.1.0`, …) in sync when you ship.

## Layout

| Path | Role |
|------|------|
| `backend/app/` | FastAPI app: auth, library cache, scan, matching, cleanup, backups |
| `backend/app/matching/` | Normalize, score (RapidFuzz), group tracks |
| `backend/app/fake_spotify.py` | In-process Spotify fake for demo mode and tests |
| `backend/tests/` | pytest (no network; uses the fake) |
| `frontend/src/` | React UI (Login, Dashboard, Playlists, Review, History) |
| `start.sh` | Create venv/npm deps, run both servers, or `test` |
| `data/` | SQLite DB (gitignored): cache, session, tokens, backups |
| `.env` | Local config from `.env.example` (gitignored) |

## Run

```sh
# first run creates backend/.venv, installs deps, copies .env.example → .env
./start.sh
```

Open **http://127.0.0.1:5173** (use `127.0.0.1`, not `localhost`, or the session cookie won't match). Ctrl+C stops both processes.

```sh
# backend pytest + frontend tsc
./start.sh test
```

Restart `./start.sh` after changing `.env`.

## Config

| Variable | Default | Notes |
| --- | --- | --- |
| `SPOTIFY_CLIENT_ID` | empty | Empty = demo mode only |
| `SPOTIFY_REDIRECT_URI` | `http://127.0.0.1:8000/api/auth/callback` | Must match the Spotify dashboard exactly |
| `FRONTEND_URL` | `http://127.0.0.1:5173` | Post-login redirect |
| `DATABASE_PATH` | `data/playlist_manager.db` | Relative to repo root |

Each person running a real (non-demo) instance needs their own Spotify Developer app and Client ID. Do not commit `.env`.

## Auth and tokens

- OAuth 2.0 Authorization Code + PKCE (no client secret).
- Access/refresh tokens live only in SQLite (`chmod` 0600). Browser gets an httpOnly session cookie.
- Backend and Vite bind to `127.0.0.1` so the app is not exposed on the LAN by default.

## Matching (short)

1. Normalize titles/artists (strip featuring, version tags, punctuation).
2. Score pairs with RapidFuzz + rules (ISRC, duration, version keywords).
3. Group into exact / same recording / likely / alternate / possibly related.
4. UI thresholds decide what shows in each review mode.

## Spotify constraints that affect code

Owned/collaborative playlists only for contents. Removals are by URI (all copies), so single-copy deletes remove-all + re-add keepers. Local files are never removed (API can't restore them). Development-mode Spotify apps: owner needs Premium, max 5 users. See the user README for the full list.

## CI

Preferred check locally and in CI: `./start.sh test` (pytest + `tsc`). When a GitHub Actions workflow is present, it should use that same command on Ubuntu with Python 3.12 and Node 22.

## License

MIT. See [LICENSE](../LICENSE).
