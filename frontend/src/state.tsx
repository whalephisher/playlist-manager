import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { api } from "./api";
import type { AuthStatus, Member, PlaylistContents, Removal, ScanJob } from "./types";

export type Page = "dashboard" | "playlists" | "review" | "history";

interface AppState {
  auth: AuthStatus;
  isDemo: boolean;
  page: Page;
  navigate: (p: Page) => void;
  scanJob: ScanJob | null;
  startScan: (ids: string[] | null, force?: boolean) => Promise<void>;
  dataVersion: number;
  bumpData: () => void;
  selection: Map<string, Removal>;
  isSelected: (m: Member) => boolean;
  setRemove: (m: Member, remove: boolean) => void;
  setManyRemove: (members: Member[], remove: boolean) => void;
  clearSelection: (playlistIds?: string[]) => void;
  trackCache: Map<string, PlaylistContents>;
  getCachedTracks: (playlistId: string) => PlaylistContents | undefined;
  setCachedTracks: (playlistId: string, contents: PlaylistContents) => void;
  clearTrackCache: (playlistId?: string) => void;
  refreshAuth: () => Promise<void>;
  error: string | null;
  setError: (e: string | null) => void;
}

const Ctx = createContext<AppState | null>(null);

export function useApp(): AppState {
  const v = useContext(Ctx);
  if (!v) throw new Error("useApp outside provider");
  return v;
}

function readHash(): Page {
  const h = window.location.hash.replace(/^#\/?/, "");
  return (["dashboard", "playlists", "review", "history"] as Page[]).includes(h as Page) ? (h as Page) : "dashboard";
}

export const occurrenceKey = (m: { playlist_id: string; position: number }) => `${m.playlist_id}:${m.position}`;

export function AppProvider({ auth, children, refreshAuth }: {
  auth: AuthStatus;
  children: ReactNode;
  refreshAuth: () => Promise<void>;
}) {
  const [page, setPage] = useState<Page>(readHash);
  const [scanJob, setScanJob] = useState<ScanJob | null>(null);
  const [dataVersion, setDataVersion] = useState(0);
  const [selection, setSelection] = useState<Map<string, Removal>>(new Map());
  const [trackCache, setTrackCache] = useState<Map<string, PlaylistContents>>(() => new Map());
  const [error, setError] = useState<string | null>(null);
  const pollRef = useRef<number | null>(null);

  useEffect(() => {
    const onHash = () => setPage(readHash());
    window.addEventListener("hashchange", onHash);
    return () => window.removeEventListener("hashchange", onHash);
  }, []);

  const navigate = useCallback((p: Page) => {
    window.location.hash = `/${p}`;
    setPage(p);
  }, []);

  const clearTrackCache = useCallback((playlistId?: string) => {
    setTrackCache((prev) => {
      if (!playlistId) return new Map();
      if (!prev.has(playlistId)) return prev;
      const next = new Map(prev);
      next.delete(playlistId);
      return next;
    });
  }, []);

  const bumpData = useCallback(() => {
    setTrackCache(new Map());
    setDataVersion((v) => v + 1);
  }, []);

  const getCachedTracks = useCallback((playlistId: string) => trackCache.get(playlistId), [trackCache]);

  const setCachedTracks = useCallback((playlistId: string, contents: PlaylistContents) => {
    setTrackCache((prev) => {
      const next = new Map(prev);
      next.set(playlistId, contents);
      return next;
    });
  }, []);

  const poll = useCallback(
    (id: string) => {
      if (pollRef.current) window.clearTimeout(pollRef.current);
      const tick = async () => {
        try {
          const job = await api.scan(id);
          setScanJob(job);
          if (job.status === "running") {
            pollRef.current = window.setTimeout(tick, 400);
          } else {
            bumpData();
          }
        } catch (e) {
          setError((e as Error).message);
        }
      };
      tick();
    },
    [bumpData],
  );

  useEffect(() => {
    api.activeScan().then(({ job }) => {
      if (job) {
        setScanJob(job);
        poll(job.id);
      }
    }).catch(() => undefined);
    return () => {
      if (pollRef.current) window.clearTimeout(pollRef.current);
    };
  }, [poll]);

  const startScan = useCallback(
    async (ids: string[] | null, force = false) => {
      setError(null);
      try {
        const job = await api.startScan(ids, force);
        setScanJob(job);
        poll(job.id);
      } catch (e) {
        setError((e as Error).message);
      }
    },
    [poll],
  );

  const toRemoval = (m: Member): Removal => ({
    playlist_id: m.playlist_id,
    position: m.position,
    uri: m.track.uri ?? "",
    added_at: m.added_at,
    name: m.track.name,
    artist: m.track.artists.join(", "),
    playlist_name: m.playlist_name,
  });

  const setRemove = useCallback((m: Member, remove: boolean) => {
    setSelection((prev) => {
      const next = new Map(prev);
      if (remove && m.removable) next.set(occurrenceKey(m), toRemoval(m));
      else next.delete(occurrenceKey(m));
      return next;
    });
  }, []);

  const setManyRemove = useCallback((members: Member[], remove: boolean) => {
    setSelection((prev) => {
      const next = new Map(prev);
      for (const m of members) {
        if (remove && m.removable) next.set(occurrenceKey(m), toRemoval(m));
        else next.delete(occurrenceKey(m));
      }
      return next;
    });
  }, []);

  const clearSelection = useCallback((playlistIds?: string[]) => {
    setSelection((prev) => {
      if (!playlistIds) return new Map();
      const next = new Map(prev);
      for (const [k, v] of prev) if (playlistIds.includes(v.playlist_id)) next.delete(k);
      return next;
    });
  }, []);

  const isSelected = useCallback((m: Member) => selection.has(occurrenceKey(m)), [selection]);

  const value = useMemo<AppState>(
    () => ({
      auth,
      isDemo: auth.mode === "demo",
      page,
      navigate,
      scanJob,
      startScan,
      dataVersion,
      bumpData,
      selection,
      isSelected,
      setRemove,
      setManyRemove,
      clearSelection,
      trackCache,
      getCachedTracks,
      setCachedTracks,
      clearTrackCache,
      refreshAuth,
      error,
      setError,
    }),
    [auth, page, navigate, scanJob, startScan, dataVersion, bumpData, selection, isSelected, setRemove,
      setManyRemove, clearSelection, trackCache, getCachedTracks, setCachedTracks, clearTrackCache, refreshAuth, error],
  );

  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
}
