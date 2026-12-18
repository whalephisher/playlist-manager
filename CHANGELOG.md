# Changelog

All notable changes to this project are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [0.1.0] - 2026-12-02

### Added

- Local Spotify playlist duplicate finder (FastAPI + React)
- Playlist cache keyed on Spotify `snapshot_id` (unchanged playlists skip re-download)
- Match classes: exact duplicate, same recording, likely duplicate, alternate version, possibly related
- Heuristic 0–100 scores with adjustable thresholds
- Review modes: within playlist, across playlists, alternate versions, similar songs
- Preview + confirm cleanup; backups before every change; restore and CSV/JSON export
- OAuth Authorization Code with PKCE (no client secret); tokens stay in local SQLite
- Demo mode with mock playlists when `SPOTIFY_CLIENT_ID` is empty
- `./start.sh` for setup/run and `./start.sh test` for pytest + frontend typecheck
