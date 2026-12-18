# Playlist Manager

[![CI](https://github.com/whalephisher/playlist-manager/actions/workflows/ci.yml/badge.svg)](https://github.com/whalephisher/playlist-manager/actions/workflows/ci.yml)

Local web app for finding and cleaning up duplicate tracks in your Spotify playlists. Runs on your machine, talks to the official Spotify Web API, and uses no paid or external AI services.

**Requirements:** macOS (or any machine with Python 3.10+ and Node.js 20.19+ / 22.12+). A Spotify account. For a development-mode Spotify app, the app owner needs **Spotify Premium**.

## Features

- Scans playlists you own or collaborate on, caching them locally so unchanged playlists aren't downloaded again
- Groups tracks into five classes: exact duplicate, same recording, likely duplicate, alternate version (live, acoustic, remix, sped up, re-recording…), and possibly related (same title by another artist)
- Heuristic 0–100 match scores with plain-language reasons; thresholds adjustable in the UI
- Matching rules live on the Dashboard next to Scan all, including opt-in version labels (studio, live, acoustic, spontaneous, and more) and custom phrases
- Browse playlist tracks with field search (`song:`, `artist:`, `album:`), sortable columns, rearrange (drag/drop or up/down) with Save order, and in-view delete
- Review modes: within a playlist, across playlists, alternate versions, similar songs
- Removes only what you select, after a preview and explicit confirmation; every change is backed up first and can be restored
- Exports backups (JSON/CSV) and removal history (CSV)
- Demo mode with mock playlists works without any Spotify credentials

## Install and run

```sh
git clone https://github.com/whalephisher/playlist-manager.git
cd playlist-manager

# first run: creates venv, installs deps, copies .env.example → .env
./start.sh
```

Open **http://127.0.0.1:5173** (use `127.0.0.1`, not `localhost`, or the session cookie won't match). Press Ctrl+C to stop both servers.

For real Spotify login (not demo), set `SPOTIFY_CLIENT_ID` in `.env` after creating an app in the [Spotify Developer Dashboard](https://developer.spotify.com/dashboard). Details below. Restart `./start.sh` after changing `.env`.

## Spotify Developer Dashboard setup

1. Go to <https://developer.spotify.com/dashboard> and create an app.
2. Under **Redirect URIs** add exactly: `http://127.0.0.1:8000/api/auth/callback`  
   Spotify does not accept `localhost`; it must be the loopback IP.
3. Under **Which API/SDKs are you planning to use?** select **Web API**.
4. Save, then open **Settings** and copy the **Client ID** into `.env` as `SPOTIFY_CLIENT_ID`.
5. Under **User Management**, add every Spotify account that will log in (yours included if it's not the owner). Development mode allows up to 5 users.

Each person running a non-demo copy needs their own Spotify app and Client ID. Do not commit `.env`.

Permissions (scopes) requested at login:

| Scope | Why |
| --- | --- |
| `playlist-read-private` | Read your private playlists |
| `playlist-read-collaborative` | Read collaborative playlists |
| `playlist-modify-private` | Remove, restore, or reorder tracks in private playlists |
| `playlist-modify-public` | Remove, restore, or reorder tracks in public playlists |

## Configuration

| Variable | Default | Notes |
| --- | --- | --- |
| `SPOTIFY_CLIENT_ID` | empty | Empty means demo mode only |
| `SPOTIFY_REDIRECT_URI` | `http://127.0.0.1:8000/api/auth/callback` | Must match the dashboard exactly |
| `FRONTEND_URL` | `http://127.0.0.1:5173` | Where you're sent after login |
| `DATABASE_PATH` | `data/playlist_manager.db` | Relative to the project root |

Tokens live only in the backend SQLite file (permissions 0600). The browser gets an httpOnly session cookie and never sees Spotify tokens. PKCE means no client secret is needed.

## Architecture

```
frontend/  React + TypeScript + Vite + Tailwind (127.0.0.1:5173, proxies /api)
backend/   FastAPI on 127.0.0.1:8000
  app/spotify_client.py   Web API client: pagination, 429/Retry-After, token refresh, retries
  app/auth.py             OAuth 2.0 Authorization Code with PKCE, sessions
  app/library.py          Playlist and item cache (skips unchanged snapshot_id)
  app/matching/           Normalization, scoring (RapidFuzz), grouping
  app/cleanup.py          Removal preview, revalidation, apply, verification
  app/backups.py          Backups, exports, history, restore
  app/fake_spotify.py     In-process fake used by demo mode and tests
data/      SQLite database (created on first run, git-ignored)
```

## Tests

```sh
./start.sh test
```

Runs the backend test suite (pytest) and the frontend type check. Backend tests use the fake Spotify API, so they need no network or credentials.

## Known Spotify API limitations

These come from the Web API itself (including development-mode rules), not from this app:

- **Only owned or collaborative playlists can be read.** Spotify returns 403 for playlists you merely follow, so those are listed but not scanned.
- **Removal is per track, not per position.** `DELETE /playlists/{id}/items` removes every copy of a URI. To remove just one copy of a repeated track, the app removes all copies and re-adds the ones you keep at their original positions. Re-added copies get a new "date added". The preview tells you when this will happen.
- **Local files can't be added through the API**, so the app never removes them (it couldn't restore them) and skips them when restoring.
- **Restored tracks get today's date as "date added".** Original dates can't be written back.
- **Saving a full playlist reorder** may use Spotify's replace endpoint when every item has a Spotify URI, which can reset "date added". Playlists with local files use position moves instead.
- **Development mode limits:** the app owner needs Premium, and at most 5 users can be authorized. Quota is shared across your apps, and heavy use can hit `429` rate limits (the app waits and retries, and stops a scan if the wait is too long).
- **Refresh tokens expire about six months after authorization.** You'll be asked to log in again.
- **Tracks unavailable in your market** are still listed and matched, but may show greyed out in Spotify.
- **Fields removed from the API** for development-mode apps (popularity, available markets, linked tracks) aren't used. ISRC (`external_ids`) is still available and used for recording matches.

## Development

Layout, auth notes, and matching overview: [docs/DEVELOPMENT.md](docs/DEVELOPMENT.md).

See [CHANGELOG.md](CHANGELOG.md) for version history. Current version: **0.1.0**.

## License

[MIT](LICENSE) © whalephisher
