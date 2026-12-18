import { useEffect, useMemo, useState } from "react";
import { PlaylistTracks } from "../components/PlaylistTracks";
import { api } from "../api";
import { Artwork, Button, Card, Chip, EmptyState, Icon, Spinner, cx } from "../components/ui";
import { relativeTime } from "../format";
import { useApp } from "../state";
import type { Playlist } from "../types";

export function Playlists() {
  const { startScan, scanJob, dataVersion, navigate, setError } = useApp();
  const [opened, setOpened] = useState<Playlist | null>(null);
  const [items, setItems] = useState<Playlist[] | null>(null);
  const [query, setQuery] = useState("");
  const [selected, setSelected] = useState<Set<string>>(new Set());
  const [force, setForce] = useState(false);
  const [refreshing, setRefreshing] = useState(false);

  const load = async (refresh = false) => {
    try {
      if (refresh) setRefreshing(true);
      setItems((await api.playlists(refresh)).playlists);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setRefreshing(false);
    }
  };

  useEffect(() => {
    load();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [dataVersion]);

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase();
    return (items ?? []).filter(
      (p) => !q || p.name.toLowerCase().includes(q) || (p.owner_name ?? "").toLowerCase().includes(q),
    );
  }, [items, query]);

  const scannable = filtered.filter((p) => p.access_status !== "not_owned");
  const scanning = scanJob?.status === "running";
  const allSelected = scannable.length > 0 && scannable.every((p) => selected.has(p.id));

  const toggle = (id: string) =>
    setSelected((prev) => {
      const next = new Set(prev);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });

  if (opened) return <PlaylistTracks key={opened.id} playlist={opened} onBack={() => setOpened(null)} />;

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="text-2xl font-semibold">Playlists</h1>
          <p className="text-sm text-muted">
            {items ? `${items.length} playlists in your library` : "Loading…"}. Only playlists you own or collaborate on
            can be scanned.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <Button onClick={() => navigate("dashboard")}>Matching rules</Button>
          <Button onClick={() => load(true)} disabled={refreshing || scanning}>
            {refreshing ? <Spinner /> : <Icon name="refresh" />} Refresh list
          </Button>
          <Button disabled={scanning || selected.size === 0} onClick={() => startScan([...selected], force)}>
            Scan selected ({selected.size})
          </Button>
          <Button variant="primary" disabled={scanning} onClick={() => startScan(null, force)}>
            Scan all
          </Button>
        </div>
      </div>

      <div className="flex flex-wrap items-center gap-3">
        <div className="relative min-w-60 flex-1">
          <Icon name="search" className="absolute left-3 top-1/2 -translate-y-1/2 text-muted" />
          <input
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Search playlists"
            className="w-full rounded-full bg-raised py-2 pl-9 pr-4 text-sm ring-1 ring-line outline-none focus:ring-accent"
          />
        </div>
        <label className="flex items-center gap-2 text-sm text-zinc-300">
          <input type="checkbox" checked={allSelected} onChange={() =>
            setSelected(allSelected ? new Set() : new Set(scannable.map((p) => p.id)))} />
          Select all scannable
        </label>
        <label className="flex items-center gap-2 text-sm text-zinc-300" title="Ignore the local cache and download every playlist again">
          <input type="checkbox" checked={force} onChange={(e) => setForce(e.target.checked)} />
          Re-download unchanged playlists
        </label>
      </div>

      {!items ? (
        <div className="py-10 text-center"><Spinner /></div>
      ) : filtered.length === 0 ? (
        <EmptyState title="No playlists match your search" />
      ) : (
        <Card className="divide-y divide-line overflow-hidden">
          {filtered.map((p) => {
            const locked = p.access_status === "not_owned";
            return (
              <div
                key={p.id}
                className={cx(
                  "flex flex-wrap items-center gap-4 px-4 py-3 transition-colors hover:bg-raised",
                  locked && "cursor-default opacity-60",
                )}
              >
                <input type="checkbox" disabled={locked} checked={selected.has(p.id)} onChange={() => toggle(p.id)} />
                <Artwork src={p.image} label={p.name} size={48} />
                <div className="min-w-0 flex-1">
                  <div className="flex items-center gap-2">
                    <span className="truncate text-sm font-medium">{p.name}</span>
                    {p.collaborative && <Chip>Collaborative</Chip>}
                    {!p.is_owner && !p.collaborative && <Chip>Followed</Chip>}
                  </div>
                  <div className="truncate text-xs text-muted">
                    by {p.owner_name ?? "unknown"} · {p.total_items ?? "?"} tracks
                    {p.items_fetched_at && ` · cached ${relativeTime(p.items_fetched_at)}`}
                    {p.cached_items !== null && !p.cache_fresh && " · changed since last download"}
                  </div>
                  {locked && (
                    <div className="text-[11px] text-muted">
                      Spotify only returns contents of playlists you own or collaborate on.
                    </div>
                  )}
                  {p.access_status === "forbidden" && (
                    <div className="text-[11px] text-rose-300">Spotify refused access: {p.last_error}</div>
                  )}
                </div>
                <Button size="sm" disabled={locked} onClick={() => setOpened(p)}>View tracks</Button>
                <div className="text-right">
                  {p.duplicate_count !== null ? (
                    p.duplicate_count > 0 ? (
                      <button
                        className="rounded-full bg-rose-500/15 px-2.5 py-0.5 text-xs font-semibold text-rose-300 hover:bg-rose-500/25"
                        onClick={(e) => {
                          e.preventDefault();
                          sessionStorage.setItem("review-playlist", p.id);
                          navigate("review");
                        }}
                      >
                        {p.duplicate_count} duplicate{p.duplicate_count === 1 ? "" : "s"}
                      </button>
                    ) : (
                      <span className="text-xs text-emerald-300">No duplicates</span>
                    )
                  ) : (
                    <span className="text-xs text-muted">{locked ? "Not scannable" : "Not scanned"}</span>
                  )}
                </div>
              </div>
            );
          })}
        </Card>
      )}
    </div>
  );
}
