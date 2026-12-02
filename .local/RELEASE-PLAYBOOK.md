# Playlist Manager — local release playbook

**Not for git.** This file lives under `.local/` (gitignored). Working context so release order and authorship stay stable across sessions.

## Hard rules

1. **Author = whalephisher only.** Match this repo's history: `Gabriel <15713577+whalephisher@users.noreply.github.com>`. Never set Cursor, Composer, Auto, or any tool as author. Never add `Co-authored-by:` trailers for Cursor or any AI. Never change `git config`.
2. **Do not commit straight to `main`.** Branch → PR → merge → then tag on `main`.
3. **Do not invent process.** No permanent GitFlow, CoC, SECURITY.md, or hosted deploy unless explicitly requested.
4. **Do not name other projects** in public docs (README, changelog user-facing text).
5. **`gh` account.** Use `whalephisher` (`gh auth switch --user whalephisher`). Pushing `.github/workflows/*` needs the `workflow` OAuth scope. Re-auth if keyring tokens are invalid (`gh auth refresh -h github.com`).
6. **Shell comments go above commands**, never trailing on the same line. Applies to README, DEVELOPMENT.md, and any docs with command blocks.
7. **Never commit `.env`, `data/`, or real Spotify tokens.** Client ID belongs in each user's local `.env` only. Public docs tell strangers to create their own Spotify Developer app.

## Current state

| Item | Status |
|------|--------|
| MIT LICENSE, CHANGELOG, user README, DEVELOPMENT.md | Done — PR #1 |
| `.local/` gitignored | Done — PR #1 |
| CI (GitHub Actions) | Done — PR #2 |
| First git tag `v0.1.0` + GitHub Release | Done — https://github.com/whalephisher/playlist-manager/releases/tag/v0.1.0 |
| GitHub repo About (description + topics) | Done |
| Screenshots / product icon in README | Skipped (optional; revisit later) |
| CI badge in README | Done — PR #4 (after public) |
| Repo public | Done — https://github.com/whalephisher/playlist-manager |
| Spotify extended quota / published app | Later, explicit ask only |
| `develop` branch | Ahead of baseline with "upgraded" work; merge `main` into `develop` before continuing so docs/CI/badge don't conflict |

App is a **local** tool. Release = tagged source (`git clone` + `./start.sh`). No binary asset.

Public baseline is **`main` @ v0.1.0**. `develop` is the next upgraded line.

## Working order

### Phase A — Land docs — DONE (PR #1)
### Phase B — CI — DONE (PR #2)
### Phase C — First release tag — DONE (PR #3 + tag/release + About)
### Phase D — Public-facing polish + public — DONE (public + PR #4 badge; screenshots/icon skipped)

### Later (explicit ask only)

- Screenshots / icon
- Fold `develop` into `0.2.0`
- Spotify app extended quota / leaving development mode
- Hosted demo (changes threat model)
- Branch protection on `main`
- Issue / PR templates

## Pre-public security scrub

- [x] `.env` not tracked; only `.env.example` with empty Client ID
- [x] `data/` and `*.db` gitignored; no DB in history
- [x] No personal playlist dumps / real tokens in fixtures (tests use fake A1/R1)
- [x] Servers bind `127.0.0.1` in default scripts
- [x] README states each user creates their own Spotify app

## Branch naming

- `docs/…` — documentation / license / changelog
- `ci/…` — automation
- `feature/…` — new behavior
- `fix/…` — bugfixes
- `release/…` — release prep

## Semver reminder

- `0.1.x` — fixes/docs for the public baseline on `main`
- `0.2.0+` — upgraded feature set from `develop`
- `1.0.0` — only when calling the set stable to support

## When adding features later

1. Merge `main` into `develop` (or rebase) so public docs/CI land first
2. Put notes under `[Unreleased]` in CHANGELOG while working
3. On ship: move to a version section, PR into `main`, merge, tag `vX.Y.Z`
