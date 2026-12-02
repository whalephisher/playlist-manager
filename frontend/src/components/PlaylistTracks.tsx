import { useEffect, useMemo, useState } from "react";
import { api } from "../api";
import { useApp } from "../state";
import type { Playlist, PlaylistContents, PlaylistTrack } from "../types";
import { Artwork, Button, Card, EmptyState, Spinner } from "./ui";

const PAGE_SIZE = 100;
const duration = (ms: number | null) => ms ? `${Math.floor(ms / 60000)}:${String(Math.floor(ms / 1000) % 60).padStart(2, "0")}` : "—";

export function PlaylistTracks({ playlist, onBack }: { playlist: Playlist; onBack: () => void }) {
  const { scanJob, isDemo, clearSelection, bumpData } = useApp();
  const [contents, setContents] = useState<PlaylistContents | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState("");
  const [query, setQuery] = useState("");
  const [sort, setSort] = useState("position");
  const [page, setPage] = useState(0);
  const [moving, setMoving] = useState<PlaylistTrack | null>(null);
  const [destination, setDestination] = useState(1);
  const load = async () => {
    setBusy(true); setError(null); setMoving(null); setNotice("");
    try {
      setContents(await api.playlistItems(playlist.id));
      clearSelection([playlist.id]);
      bumpData();
    } catch (e) { setContents(null); setError((e as Error).message); }
    finally { setBusy(false); }
  };
  useEffect(() => { void load(); }, [playlist.id]);
  useEffect(() => { setPage(0); }, [query, sort]);
  const rows = useMemo(() => {
    const q = query.trim().toLocaleLowerCase();
    const result = (contents?.items ?? []).filter(({ track }) =>
      !q || [track.name, ...track.artists.map((a) => a.name), track.album_name ?? ""].some((v) => v.toLocaleLowerCase().includes(q)));
    const value = (row: PlaylistTrack): string | number => {
      if (sort.startsWith("title")) return row.track.name;
      if (sort.startsWith("artist")) return row.track.artists.map((a) => a.name).join(", ");
      if (sort.startsWith("album")) return row.track.album_name ?? "";
      if (sort.startsWith("duration")) return row.track.duration_ms ?? 0;
      if (sort.startsWith("added")) return row.added_at ?? "";
      return row.position;
    };
    return result.sort((a, b) => {
      const av = value(a), bv = value(b);
      const cmp = typeof av === "number" && typeof bv === "number" ? av - bv : String(av).localeCompare(String(bv), undefined, { sensitivity: "base", numeric: true });
      return (sort.endsWith("desc") ? -cmp : cmp) || a.position - b.position;
    });
  }, [contents, query, sort]);
  const saveMove = async () => {
    if (!contents || !moving) return;
    setBusy(true); setError(null); setNotice("");
    try {
      setContents(await api.reorderItem(playlist.id, moving.position, destination - 1, contents.snapshot_id));
      setNotice(`Moved “${moving.track.name}” to position ${destination}${isDemo ? " in the demo playlist" : " on Spotify"}.`);
    } catch (e) {
      setError(`${(e as Error).message} Refresh tracks to see the current order before trying again.`);
      setContents(null);
    } finally {
      setMoving(null); setBusy(false); clearSelection([playlist.id]); bumpData();
    }
  };
  const pages = Math.max(1, Math.ceil(rows.length / PAGE_SIZE));
  const currentPage = Math.min(page, pages - 1);
  return <div className="space-y-4">
    <Button variant="ghost" onClick={onBack} disabled={busy}>← All playlists</Button>
    <div className="flex flex-wrap items-center gap-4">
      <Artwork src={playlist.image} label={playlist.name} size={64} />
      <div className="flex-1"><h1 className="text-2xl font-semibold">{playlist.name}</h1>
        <p className="text-sm text-muted">{contents ? `${contents.items.length} tracks` : "Playlist tracks"} · by {playlist.owner_name ?? "unknown"}</p></div>
      <Button onClick={load} disabled={busy}>Refresh tracks</Button>
    </div>
    <p className="text-sm text-muted">Search titles, artists, and albums. Sorting only changes this view. Use Move to choose a new playlist position and save it{isDemo ? " in demo mode" : " to Spotify"}.</p>
    {error && <div role="alert" className="rounded-lg bg-rose-500/10 p-3 text-sm text-rose-300">{error}</div>}
    {notice && <p role="status" className="text-sm text-emerald-300">{notice}</p>}
    <div className="flex flex-wrap gap-3">
      <input aria-label="Search tracks" placeholder="Search songs, artists, or albums" value={query} onChange={(e) => setQuery(e.target.value)} className="min-w-60 flex-1 rounded-lg bg-raised px-3 py-2 ring-1 ring-line" />
      <select aria-label="Sort tracks (view only)" value={sort} onChange={(e) => setSort(e.target.value)} className="rounded-lg bg-raised px-3 py-2 ring-1 ring-line">
        <option value="position">Playlist order</option>
        <option value="title">Title A–Z</option><option value="title-desc">Title Z–A</option>
        <option value="artist">Artist A–Z</option><option value="artist-desc">Artist Z–A</option>
        <option value="album">Album A–Z</option><option value="album-desc">Album Z–A</option>
        <option value="duration">Duration: shortest first</option><option value="duration-desc">Duration: longest first</option>
        <option value="added-desc">Date added: newest first</option><option value="added">Date added: oldest first</option>
      </select>
    </div>
    {moving && <Card className="space-y-3 p-4">
      <p className="text-sm">Move <strong>{moving.track.name}</strong> from position {moving.position + 1}</p>
      <label className="text-sm">New position <input type="number" min={1} max={contents?.items.length} value={destination} disabled={busy}
        onChange={(e) => setDestination(Number(e.target.value))} className="ml-2 w-24 rounded bg-raised p-2 ring-1 ring-line" /></label>
      <div className="flex gap-2"><Button variant="primary" onClick={saveMove} disabled={busy || scanJob?.status === "running" || !Number.isInteger(destination) || destination < 1 || destination > (contents?.items.length ?? 0) || destination === moving.position + 1}>
        {isDemo ? "Save move in demo" : "Save move to Spotify"}</Button><Button onClick={() => setMoving(null)} disabled={busy}>Cancel</Button></div>
    </Card>}
    {busy && <div role="status" className="py-4"><Spinner /> Loading playlist…</div>}
    {contents && (rows.length === 0 ? <EmptyState title={contents.items.length ? "No tracks match your search" : "This playlist is empty"} /> : <>
      <div className="text-xs text-muted">{rows.length} matching tracks · positions show the saved playlist order</div>
      <Card className="overflow-x-auto"><table className="w-full text-left text-sm">
        <thead className="border-b border-line text-xs text-muted"><tr><th className="p-3">#</th><th className="p-3">Song / artist</th><th className="p-3">Album</th><th className="p-3">Duration</th><th className="p-3">Added</th><th className="p-3">Order</th></tr></thead>
        <tbody>{rows.slice(currentPage * PAGE_SIZE, (currentPage + 1) * PAGE_SIZE).map((row) => <tr key={row.position} className="border-b border-line">
          <td className="p-3 text-muted">{row.position + 1}</td>
          <td className="p-3"><div className="flex items-center gap-3"><Artwork src={row.track.album_image} label={row.track.name} size={40} /><div>
            {row.track.external_url ? <a className="hover:underline" href={row.track.external_url} target="_blank" rel="noreferrer">{row.track.name}</a> : row.track.name}
            <div className="text-xs text-muted">{row.track.artists.map((a) => a.name).join(", ") || "Unknown artist"}{row.track.is_local && " · Local file"}{row.track.is_playable === false && " · Unavailable"}</div>
          </div></div></td>
          <td className="p-3 text-muted">{row.track.album_name ?? "—"}</td><td className="p-3 tabular-nums">{duration(row.track.duration_ms)}</td>
          <td className="whitespace-nowrap p-3 text-muted">{row.added_at ? row.added_at.slice(0, 10) : "—"}</td>
          <td className="p-3"><Button size="sm" disabled={busy || !playlist.can_modify || scanJob?.status === "running"} onClick={() => { setMoving(row); setDestination(row.position + 1); }}>Move</Button></td>
        </tr>)}</tbody>
      </table></Card>
      <div className="flex items-center justify-between"><Button disabled={currentPage === 0} onClick={() => setPage(currentPage - 1)}>Previous</Button>
        <span className="text-xs text-muted">Page {currentPage + 1} of {pages}</span><Button disabled={currentPage + 1 >= pages} onClick={() => setPage(currentPage + 1)}>Next</Button></div>
    </>)}
  </div>;
}
