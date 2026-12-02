import { useEffect, useMemo, useState, type DragEvent } from "react";
import { api } from "../api";
import { useApp } from "../state";
import type { Playlist, PlaylistContents, PlaylistTrack } from "../types";
import { Artwork, Button, Card, EmptyState, Icon, Spinner, cx } from "./ui";

const PAGE_SIZE = 100;
const duration = (ms: number | null) =>
  ms ? `${Math.floor(ms / 60000)}:${String(Math.floor(ms / 1000) % 60).padStart(2, "0")}` : "—";

type SortKey = "position" | "title" | "artist" | "album" | "duration" | "added";

interface TrackFilters {
  song: string[];
  artist: string[];
  album: string[];
  free: string;
}

/** Field filters: song:/songs:, artist:, album:. Values after a field are comma-separated. Bare text still matches all fields. */
export function parseTrackQuery(input: string): TrackFilters {
  const result: TrackFilters = { song: [], artist: [], album: [], free: "" };
  const re = /(songs?|artist|album):/gi;
  const matches: { field: string; index: number; len: number }[] = [];
  let m: RegExpExecArray | null;
  while ((m = re.exec(input)) !== null) {
    matches.push({ field: m[1].toLowerCase(), index: m.index, len: m[0].length });
  }
  if (!matches.length) {
    result.free = input.trim();
    return result;
  }
  const before = input.slice(0, matches[0].index).trim();
  if (before) result.free = before;
  for (let i = 0; i < matches.length; i++) {
    const start = matches[i].index + matches[i].len;
    const end = i + 1 < matches.length ? matches[i + 1].index : input.length;
    const values = input
      .slice(start, end)
      .split(",")
      .map((s) => s.trim())
      .filter(Boolean);
    const key = matches[i].field.startsWith("song") ? "song" : matches[i].field === "artist" ? "artist" : "album";
    result[key].push(...values);
  }
  return result;
}

function matchesFilters(row: PlaylistTrack, filters: TrackFilters): boolean {
  const name = row.track.name.toLocaleLowerCase();
  const artists = row.track.artists.map((a) => a.name.toLocaleLowerCase());
  const album = (row.track.album_name ?? "").toLocaleLowerCase();
  const includesAny = (hay: string, needles: string[]) =>
    !needles.length || needles.some((n) => hay.includes(n.toLocaleLowerCase()));
  const artistsMatch = (needles: string[]) =>
    !needles.length || needles.some((n) => artists.some((a) => a.includes(n.toLocaleLowerCase())));
  if (!includesAny(name, filters.song)) return false;
  if (!artistsMatch(filters.artist)) return false;
  if (!includesAny(album, filters.album)) return false;
  if (filters.free) {
    const q = filters.free.toLocaleLowerCase();
    if (![name, ...artists, album].some((v) => v.includes(q))) return false;
  }
  return true;
}

function sortValue(row: PlaylistTrack, key: SortKey): string | number {
  if (key === "title") return row.track.name;
  if (key === "artist") return row.track.artists.map((a) => a.name).join(", ");
  if (key === "album") return row.track.album_name ?? "";
  if (key === "duration") return row.track.duration_ms ?? 0;
  if (key === "added") return row.added_at ?? "";
  return row.position;
}

function sortRows(items: PlaylistTrack[], key: SortKey, dir: "asc" | "desc"): PlaylistTrack[] {
  const sorted = [...items].sort((a, b) => {
    const av = sortValue(a, key);
    const bv = sortValue(b, key);
    const cmp =
      typeof av === "number" && typeof bv === "number"
        ? av - bv
        : String(av).localeCompare(String(bv), undefined, { sensitivity: "base", numeric: true });
    return (dir === "desc" ? -cmp : cmp) || a.position - b.position;
  });
  return sorted;
}

function SortHeader({
  label,
  column,
  sortKey,
  sortDir,
  onSort,
  disabled,
}: {
  label: string;
  column: SortKey;
  sortKey: SortKey;
  sortDir: "asc" | "desc";
  onSort: (key: SortKey) => void;
  disabled?: boolean;
}) {
  const active = sortKey === column;
  return (
    <th className="p-3">
      <button
        type="button"
        disabled={disabled}
        onClick={() => onSort(column)}
        className={cx(
          "inline-flex items-center gap-1 text-left hover:text-white disabled:cursor-default disabled:opacity-50",
          active ? "text-white" : "text-muted",
        )}
      >
        {label}
        {active && <span className="text-[10px]">{sortDir === "asc" ? "▲" : "▼"}</span>}
      </button>
    </th>
  );
}

export function PlaylistTracks({ playlist, onBack }: { playlist: Playlist; onBack: () => void }) {
  const { scanJob, isDemo, clearSelection, getCachedTracks, setCachedTracks } = useApp();
  const [contents, setContents] = useState<PlaylistContents | null>(() => getCachedTracks(playlist.id) ?? null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState("");
  const [query, setQuery] = useState("");
  const [sortKey, setSortKey] = useState<SortKey>("position");
  const [sortDir, setSortDir] = useState<"asc" | "desc">("asc");
  const [page, setPage] = useState(0);
  const [rearranging, setRearranging] = useState(false);
  const [draft, setDraft] = useState<PlaylistTrack[] | null>(null);
  const [selected, setSelected] = useState<Set<number>>(() => new Set());
  const [dragIndex, setDragIndex] = useState<number | null>(null);

  const applyContents = (next: PlaylistContents) => {
    setContents(next);
    setCachedTracks(playlist.id, next);
  };

  const load = async (refresh = false, opts?: { quiet?: boolean }) => {
    if (!opts?.quiet) {
      setBusy(true);
      setRearranging(false);
      setDraft(null);
      setSelected(new Set());
    }
    setError(null);
    if (!opts?.quiet) setNotice("");
    try {
      const next = await api.playlistItems(playlist.id, refresh);
      applyContents(next);
      clearSelection([playlist.id]);
      if (!opts?.quiet || refresh || !next.from_cache) {
        setNotice(
          next.from_cache
            ? "Loaded from cache (snapshot unchanged)."
            : refresh
              ? "Refreshed from Spotify."
              : "Downloaded from Spotify and cached.",
        );
      }
    } catch (e) {
      if (!opts?.quiet) setContents(null);
      setError((e as Error).message);
    } finally {
      if (!opts?.quiet) setBusy(false);
    }
  };

  useEffect(() => {
    const cached = getCachedTracks(playlist.id);
    if (cached) {
      setContents(cached);
      void load(false, { quiet: true });
      return;
    }
    void load(false);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [playlist.id]);

  useEffect(() => {
    setPage(0);
  }, [query, sortKey, sortDir, rearranging]);

  const filters = useMemo(() => parseTrackQuery(query), [query]);

  const rows = useMemo(() => {
    if (rearranging && draft) return draft;
    const filtered = (contents?.items ?? []).filter((row) => matchesFilters(row, filters));
    return sortRows(filtered, sortKey, sortDir);
  }, [contents, filters, sortKey, sortDir, rearranging, draft]);

  const toggleSort = (key: SortKey) => {
    if (rearranging && draft) {
      const nextDir = sortKey === key && sortDir === "asc" ? "desc" : "asc";
      setSortKey(key);
      setSortDir(key === sortKey ? nextDir : key === "added" || key === "duration" ? "desc" : "asc");
      setDraft(sortRows(draft, key, key === sortKey ? nextDir : key === "added" || key === "duration" ? "desc" : "asc"));
      return;
    }
    if (sortKey === key) setSortDir((d) => (d === "asc" ? "desc" : "asc"));
    else {
      setSortKey(key);
      setSortDir(key === "added" || key === "duration" ? "desc" : "asc");
    }
  };

  const enterRearrange = () => {
    if (!contents) return;
    setQuery("");
    setSelected(new Set());
    setDraft(sortRows(contents.items, sortKey, sortDir));
    setRearranging(true);
    setNotice(
      "Rearrange mode: drag rows or use ▲▼, then Save order. Saving replaces the Spotify playlist order (Date added may reset when Spotify replace is used).",
    );
  };

  const cancelRearrange = () => {
    setRearranging(false);
    setDraft(null);
    setNotice("");
  };

  const moveDraft = (from: number, to: number) => {
    if (!draft || from === to || to < 0 || to >= draft.length) return;
    setDraft((prev) => {
      if (!prev) return prev;
      const next = [...prev];
      const [row] = next.splice(from, 1);
      next.splice(to, 0, row);
      return next;
    });
  };

  const onDragStart = (index: number) => (e: DragEvent) => {
    setDragIndex(index);
    e.dataTransfer.effectAllowed = "move";
    e.dataTransfer.setData("text/plain", String(index));
  };

  const onDragOver = (index: number) => (e: DragEvent) => {
    e.preventDefault();
    e.dataTransfer.dropEffect = "move";
    if (dragIndex === null || dragIndex === index) return;
  };

  const onDrop = (index: number) => (e: DragEvent) => {
    e.preventDefault();
    const from = dragIndex ?? Number(e.dataTransfer.getData("text/plain"));
    setDragIndex(null);
    if (Number.isInteger(from)) moveDraft(from, index);
  };

  const saveOrder = async () => {
    if (!contents || !draft) return;
    setBusy(true);
    setError(null);
    setNotice("");
    try {
      const order = draft.map((row) => row.position);
      const next = await api.savePlaylistOrder(playlist.id, order, contents.snapshot_id);
      applyContents(next);
      setRearranging(false);
      setDraft(null);
      setSortKey("position");
      setSortDir("asc");
      clearSelection([playlist.id]);
      setNotice(`Saved playlist order${isDemo ? " in demo mode" : " to Spotify"}.`);
    } catch (e) {
      setError(`${(e as Error).message} Refresh tracks before trying again.`);
    } finally {
      setBusy(false);
    }
  };

  const toggleSelected = (position: number) => {
    setSelected((prev) => {
      const next = new Set(prev);
      if (next.has(position)) next.delete(position);
      else next.add(position);
      return next;
    });
  };

  const deleteSelected = async () => {
    if (!contents || selected.size === 0) return;
    const positions = [...selected].sort((a, b) => a - b);
    setBusy(true);
    setError(null);
    setNotice("");
    try {
      const preview = await api.deletePlaylistItems(playlist.id, positions, contents.snapshot_id, false);
      if (preview.has_errors) {
        const msgs = (preview.playlists ?? []).flatMap((p) => p.errors);
        throw new Error(msgs.join(" ") || "Can't delete the selected tracks.");
      }
      const warnings = (preview.playlists ?? []).flatMap((p) => p.warnings);
      const label = `${preview.total_removals} track${preview.total_removals === 1 ? "" : "s"}`;
      const ok = confirm(
        [
          `Remove ${label} from “${playlist.name}”?`,
          warnings.length ? `\n${warnings.join("\n")}` : "",
          "\nSpotify removes by URI, so every copy of a repeated track is affected unless kept copies are re-added.",
        ].join(""),
      );
      if (!ok) {
        setBusy(false);
        return;
      }
      const next = await api.deletePlaylistItems(playlist.id, positions, contents.snapshot_id, true);
      applyContents({ items: next.items, snapshot_id: next.snapshot_id, from_cache: next.from_cache });
      setSelected(new Set());
      clearSelection([playlist.id]);
      setNotice(`Removed ${label}${isDemo ? " in demo mode" : " from Spotify"}.`);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  };

  const scanning = scanJob?.status === "running";
  const pages = Math.max(1, Math.ceil(rows.length / PAGE_SIZE));
  const currentPage = Math.min(page, pages - 1);
  const pageRows = rows.slice(currentPage * PAGE_SIZE, (currentPage + 1) * PAGE_SIZE);
  const canModify = playlist.can_modify && !scanning;

  return (
    <div className="space-y-4">
      <Button variant="ghost" onClick={onBack} disabled={busy}>
        ← All playlists
      </Button>
      <div className="flex flex-wrap items-center gap-4">
        <Artwork src={playlist.image} label={playlist.name} size={64} />
        <div className="flex-1">
          <h1 className="text-2xl font-semibold">{playlist.name}</h1>
          <p className="text-sm text-muted">
            {contents ? `${contents.items.length} tracks` : "Playlist tracks"} · by {playlist.owner_name ?? "unknown"}
            {contents?.from_cache ? " · cached" : ""}
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          <Button onClick={() => load(true)} disabled={busy || rearranging}>
            Refresh tracks
          </Button>
          {!rearranging ? (
            <Button variant="primary" disabled={busy || !canModify || !contents} onClick={enterRearrange}>
              Rearrange
            </Button>
          ) : (
            <>
              <Button variant="primary" disabled={busy || scanning} onClick={saveOrder}>
                {isDemo ? "Save order in demo" : "Save order"}
              </Button>
              <Button disabled={busy} onClick={cancelRearrange}>
                Cancel
              </Button>
            </>
          )}
          <Button
            variant="danger"
            disabled={busy || !canModify || rearranging || selected.size === 0}
            onClick={deleteSelected}
          >
            <Icon name="trash" /> Delete ({selected.size})
          </Button>
        </div>
      </div>
      <p className="text-sm text-muted">
        Filter with <code className="text-zinc-300">song:</code>, <code className="text-zinc-300">artist:</code>, or{" "}
        <code className="text-zinc-300">album:</code> (comma-separated values). Click column headers to sort. Rearrange,
        then Save order to push the current list order to Spotify.
      </p>
      {error && (
        <div role="alert" className="rounded-lg bg-rose-500/10 p-3 text-sm text-rose-300">
          {error}
        </div>
      )}
      {notice && (
        <p role="status" className="text-sm text-emerald-300">
          {notice}
        </p>
      )}
      <div className="flex flex-wrap gap-3">
        <input
          aria-label="Search tracks"
          placeholder='e.g. song: awake, artist: hillsong, album: awake'
          value={query}
          disabled={rearranging || busy}
          onChange={(e) => setQuery(e.target.value)}
          className="min-w-60 flex-1 rounded-lg bg-raised px-3 py-2 ring-1 ring-line disabled:opacity-50"
        />
      </div>
      {busy && !contents && (
        <div role="status" className="py-4">
          <Spinner /> Loading playlist…
        </div>
      )}
      {contents &&
        (rows.length === 0 ? (
          <EmptyState title={contents.items.length ? "No tracks match your search" : "This playlist is empty"} />
        ) : (
          <>
            <div className="text-xs text-muted">
              {rows.length} track{rows.length === 1 ? "" : "s"}
              {rearranging ? " · rearrange mode" : " · click headers to sort"}
              {busy ? " · working…" : ""}
            </div>
            <Card className="overflow-x-auto">
              <table className="w-full text-left text-sm">
                <thead className="border-b border-line text-xs">
                  <tr>
                    {rearranging && <th className="p-3 w-24">Move</th>}
                    {!rearranging && <th className="p-3 w-10" />}
                    <SortHeader label="#" column="position" sortKey={sortKey} sortDir={sortDir} onSort={toggleSort} />
                    <th className="p-3">
                      <span className="inline-flex flex-wrap items-center gap-1">
                        <button
                          type="button"
                          onClick={() => toggleSort("title")}
                          className={cx(
                            "inline-flex items-center gap-1 text-left hover:text-white",
                            sortKey === "title" ? "text-white" : "text-muted",
                          )}
                        >
                          Song
                          {sortKey === "title" && <span className="text-[10px]">{sortDir === "asc" ? "▲" : "▼"}</span>}
                        </button>
                        <span className="text-muted">/</span>
                        <button
                          type="button"
                          onClick={() => toggleSort("artist")}
                          className={cx(
                            "inline-flex items-center gap-1 text-left hover:text-white",
                            sortKey === "artist" ? "text-white" : "text-muted",
                          )}
                        >
                          artist
                          {sortKey === "artist" && <span className="text-[10px]">{sortDir === "asc" ? "▲" : "▼"}</span>}
                        </button>
                      </span>
                    </th>
                    <SortHeader label="Album" column="album" sortKey={sortKey} sortDir={sortDir} onSort={toggleSort} />
                    <SortHeader label="Duration" column="duration" sortKey={sortKey} sortDir={sortDir} onSort={toggleSort} />
                    <SortHeader label="Added" column="added" sortKey={sortKey} sortDir={sortDir} onSort={toggleSort} />
                  </tr>
                </thead>
                <tbody>
                  {pageRows.map((row, localIndex) => {
                    const index = currentPage * PAGE_SIZE + localIndex;
                    return (
                      <tr
                        key={`${row.position}-${row.uri ?? row.track.name}`}
                        className={cx(
                          "border-b border-line",
                          rearranging && "cursor-grab",
                          dragIndex === index && "opacity-50",
                          selected.has(row.position) && "bg-rose-500/5",
                        )}
                        draggable={rearranging && !busy}
                        onDragStart={rearranging ? onDragStart(index) : undefined}
                        onDragOver={rearranging ? onDragOver(index) : undefined}
                        onDrop={rearranging ? onDrop(index) : undefined}
                        onDragEnd={() => setDragIndex(null)}
                      >
                        {rearranging && (
                          <td className="p-2">
                            <div className="flex items-center gap-1">
                              <span className="text-muted px-1" title="Drag to move">
                                <Icon name="grip" />
                              </span>
                              <Button
                                size="sm"
                                disabled={busy || index === 0}
                                onClick={() => moveDraft(index, index - 1)}
                                aria-label="Move up"
                              >
                                <Icon name="up" />
                              </Button>
                              <Button
                                size="sm"
                                disabled={busy || index >= rows.length - 1}
                                onClick={() => moveDraft(index, index + 1)}
                                aria-label="Move down"
                              >
                                <Icon name="down" />
                              </Button>
                            </div>
                          </td>
                        )}
                        {!rearranging && (
                          <td className="p-3">
                            <input
                              type="checkbox"
                              aria-label={`Select ${row.track.name}`}
                              checked={selected.has(row.position)}
                              disabled={busy || !canModify || row.track.is_local}
                              onChange={() => toggleSelected(row.position)}
                            />
                          </td>
                        )}
                        <td className="p-3 text-muted tabular-nums">{rearranging ? index + 1 : row.position + 1}</td>
                        <td className="p-3">
                          <div className="flex items-center gap-3">
                            <Artwork src={row.track.album_image} label={row.track.name} size={40} />
                            <div>
                              {row.track.external_url ? (
                                <a className="hover:underline" href={row.track.external_url} target="_blank" rel="noreferrer">
                                  {row.track.name}
                                </a>
                              ) : (
                                row.track.name
                              )}
                              <div className="text-xs text-muted">
                                {row.track.artists.map((a) => a.name).join(", ") || "Unknown artist"}
                                {row.track.is_local && " · Local file"}
                                {row.track.is_playable === false && " · Unavailable"}
                              </div>
                            </div>
                          </div>
                        </td>
                        <td className="p-3 text-muted">{row.track.album_name ?? "—"}</td>
                        <td className="p-3 tabular-nums">{duration(row.track.duration_ms)}</td>
                        <td className="whitespace-nowrap p-3 text-muted">
                          {row.added_at ? row.added_at.slice(0, 10) : "—"}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </Card>
            <div className="flex items-center justify-between">
              <Button disabled={currentPage === 0 || busy} onClick={() => setPage(currentPage - 1)}>
                Previous
              </Button>
              <span className="text-xs text-muted">
                Page {currentPage + 1} of {pages}
              </span>
              <Button disabled={currentPage + 1 >= pages || busy} onClick={() => setPage(currentPage + 1)}>
                Next
              </Button>
            </div>
          </>
        ))}
    </div>
  );
}
