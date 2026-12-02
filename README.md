# Playlist Manager

A local web app for finding and cleaning up duplicate tracks in your Spotify playlists. It runs entirely on your Mac, talks to the official Spotify Web API, and uses no paid or external AI services.

What it does:

- Scans the playlists you own or collaborate on, caching them locally so unchanged playlists aren't downloaded again.
- Groups tracks into five classes: exact duplicate, same recording, likely duplicate, alternate version (live, acoustic, remix, sped up, re-recording...) and possibly related (same title by another artist).
- Each match gets a heuristic 0 to 100 score with plain-language reasons. Thresholds are adjustable in the UI.
- Browse every track from **Playlists → View tracks**, with search and view-only sorting by title, artist, album, duration, or date added.
- Move individual entries to a chosen position and explicitly save the move to Spotify. Moves preserve existing entries and added dates; stale playlist snapshots are rejected.
- Customize duplicate version rules, including acoustic/unplugged/stripped, and add your own version phrases. Defaults continue to classify these as alternates.
- Review modes: within a playlist, across playlists, alternate versions and similar songs.
- Removes only what you select, after a preview and explicit confirmation. Every cleanup is backed up first and can be restored.
- Exports backups (JSON/CSV) and removal history (CSV).
- Demo mode with mock playlists works without any Spotify credentials.

## Architecture

```
frontend/  React + TypeScript + Vite + Tailwind (dev server on 127.0.0.1:5173, proxies /api)
backend/   FastAPI on 127.0.0.1:8000
  app/spotify_client.py   Web API client: pagination, 429/Retry-After, token refresh, retries
  app/auth.py             OAuth 2.0 Authorization Code with PKCE, sessions
  app/library.py          Playlist and item cache (skips playlists whose snapshot_id is unchanged)
  app/matching/           Normalization, scoring rules (RapidFuzz) and grouping
  app/cleanup.py          Removal preview, revalidation, apply, verification
  app/backups.py          Backups, exports, history, restore
  app/fake_spotify.py     In-process fake of the Spotify API used by demo mode and tests
data/      SQLite database (created on first run, git-ignored)
```

Tokens live only in the backend's SQLite file (permissions 0600). The browser gets an httpOnly session cookie and never sees Spotify tokens. PKCE means no client secret is needed.

## Prerequisites

- macOS with Python 3.10+ and Node.js 20.19+ (or 22.12+)
- A Spotify account. For your own app in development mode, the app owner's account needs **Spotify Premium**.

## Spotify Developer Dashboard setup

1. Go to <https://developer.spotify.com/dashboard> and create an app.
2. Under **Redirect URIs** add exactly: `http://127.0.0.1:8000/api/auth/callback`
   Spotify does not accept `localhost`; it must be the loopback IP.
3. Under **Which API/SDKs are you planning to use?** select **Web API**.
4. Save, then open **Settings** and copy the **Client ID**.
5. Under **User Management**, add the name and email of every Spotify account that will log in (yours included if it's not the owner). Development mode allows up to 5 users.

Permissions (scopes) requested at login:

| Scope | Why |
| --- | --- |
| `playlist-read-private` | Read your private playlists |
| `playlist-read-collaborative` | Read collaborative playlists |
| `playlist-modify-private` | Remove, restore, or reorder tracks in private playlists |
| `playlist-modify-public` | Remove, restore, or reorder tracks in public playlists |

## Configuration

`./start.sh` creates `.env` from `.env.example` on first run. Set your client ID:

| Variable | Default | Notes |
| --- | --- | --- |
| `SPOTIFY_CLIENT_ID` | empty | Empty means demo mode only |
| `SPOTIFY_REDIRECT_URI` | `http://127.0.0.1:8000/api/auth/callback` | Must match the dashboard exactly |
| `FRONTEND_URL` | `http://127.0.0.1:5173` | Where you're sent after login |
| `DATABASE_PATH` | `data/playlist_manager.db` | Relative to the project root |

`.env` is git-ignored. Don't commit it.

## Install and run

```bash
./start.sh
```

The first run creates `backend/.venv`, installs Python and npm dependencies, and creates `.env`. Then open **<http://127.0.0.1:5173>** (use `127.0.0.1`, not `localhost`, or the session cookie won't match). Press Ctrl+C to stop both servers.

If you change `.env`, restart `./start.sh`.

## Matching rules and playlist browsing

Open **Review duplicates → Matching rules** to choose which alternate versions should count as likely duplicates. To include acoustic recordings, check **Acoustic / unplugged / stripped**, then **Apply & re-analyze**. Matching still requires a matching title and artist; selected version differences can bypass duration tolerance. Rules are saved per user and apply to future scans and cached analysis.

Custom phrases extend the default version labels. Enter one phrase per line, such as `Campfire take`; it will be recognized in `Song (Campfire take)` or `Song - Campfire take`. Check **Custom phrases below** if those versions should count as duplicates. Otherwise they appear as alternates. Main title words are preserved. You can configure rules before your first scan.

**View tracks** loads the full playlist without requiring a duplicate scan. Search covers song titles, artists, and albums; results are paginated in groups of 100. Sorting affects only the displayed list. **Move** accepts a destination position in the saved playlist, even while viewing sorted or filtered results. **Save move to Spotify** sends the change; demo mode changes only the mock playlist. Refresh if another editor has changed the playlist. Moves clear pending cleanup selections for that playlist because their positions may have changed.

## Tests

```bash
./start.sh test
```

Runs the backend test suite (pytest) and the frontend type check. Backend tests use the fake Spotify API, so they need no network or credentials.

## Known Spotify API limitations

These come from the Web API itself (including the February 2026 development-mode changes), not from this app:

- **Only owned or collaborative playlists can be read.** Spotify returns 403 for the contents of playlists you merely follow, so those are listed but not scanned.
- **Removal is per track, not per position.** `DELETE /playlists/{id}/items` removes every copy of a URI. To remove just one copy of a repeated track, the app removes all copies and re-adds the ones you keep at their original positions. Re-added copies get a new "date added". The preview tells you when this will happen.
- **Local files can't be added through the API**, so the app never removes them (it couldn't restore them) and skips them when restoring.
- **Restored tracks get today's date as "date added".** Original dates can't be written back.
- **Development mode limits:** the app owner needs Premium, and at most 5 users can be authorized. Quota is shared across your apps, and heavy use can hit `429` rate limits (the app waits and retries, and stops a scan if the wait is too long).
- **Refresh tokens expire about six months after authorization.** You'll be asked to log in again.
- **Tracks unavailable in your market** are still listed and matched, but may show greyed out in Spotify.
- **Fields removed from the API** for development-mode apps (popularity, available markets, linked tracks) aren't used. ISRC (`external_ids`) is still available and used for recording matches.
