import type {
  Analysis,
  AuthStatus,
  Backup,
  Change,
  CleanupPreview,
  CleanupResult,
  Dashboard,
  MatchSettings,
  Playlist,
  PlaylistContents,
  Removal,
  RestorePreview,
  ScanJob,
} from "./types";

export class ApiError extends Error {
  status: number;
  reauth: boolean;
  constructor(status: number, message: string, reauth = false) {
    super(message);
    this.status = status;
    this.reauth = reauth;
  }
}

type Listener = () => void;
const unauthorizedListeners = new Set<Listener>();
export function onUnauthorized(fn: Listener) {
  unauthorizedListeners.add(fn);
  return () => {
    unauthorizedListeners.delete(fn);
  };
}

async function request<T>(method: string, path: string, body?: unknown): Promise<T> {
  const resp = await fetch(path, {
    method,
    credentials: "same-origin",
    headers: body !== undefined ? { "Content-Type": "application/json" } : undefined,
    body: body !== undefined ? JSON.stringify(body) : undefined,
  });
  if (!resp.ok) {
    let detail = resp.statusText;
    let reauth = false;
    try {
      const data = await resp.json();
      detail = typeof data.detail === "string" ? data.detail : JSON.stringify(data.detail);
      reauth = Boolean(data.reauth);
    } catch {
      /* non-JSON error body */
    }
    if (resp.status === 401 && path !== "/api/auth/status") {
      unauthorizedListeners.forEach((fn) => fn());
    }
    throw new ApiError(resp.status, detail, reauth);
  }
  return resp.json() as Promise<T>;
}

export const api = {
  authStatus: () => request<AuthStatus>("GET", "/api/auth/status"),
  startDemo: () => request<{ ok: boolean }>("POST", "/api/auth/demo"),
  logout: () => request<{ ok: boolean }>("POST", "/api/auth/logout"),
  dashboard: () => request<Dashboard>("GET", "/api/dashboard"),
  playlists: (refresh = false) =>
    request<{ playlists: Playlist[] }>("GET", `/api/playlists${refresh ? "?refresh=true" : ""}`),
  playlistItems: (id: string, refresh = false) =>
    request<PlaylistContents>(
      "GET",
      `/api/playlists/${encodeURIComponent(id)}/items${refresh ? "?refresh=true" : ""}`,
    ),
  reorderItem: (id: string, source: number, destination: number, snapshot_id: string) =>
    request<PlaylistContents>("POST", `/api/playlists/${encodeURIComponent(id)}/reorder`, { source, destination, snapshot_id }),
  savePlaylistOrder: (id: string, order: number[], snapshot_id: string) =>
    request<PlaylistContents>("PUT", `/api/playlists/${encodeURIComponent(id)}/order`, { order, snapshot_id }),
  deletePlaylistItems: (id: string, positions: number[], snapshot_id: string, confirm = false) =>
    request<PlaylistContents & {
      plan_id?: string;
      total_removals?: number;
      has_errors?: boolean;
      playlists?: CleanupPreview["playlists"];
      cleanup?: CleanupResult;
      preview?: CleanupPreview;
    }>("POST", `/api/playlists/${encodeURIComponent(id)}/items/delete`, { positions, snapshot_id, confirm }),
  getSettings: () => request<MatchSettings>("GET", "/api/settings"),
  startScan: (playlist_ids: string[] | null, force = false) =>
    request<ScanJob>("POST", "/api/scan", { playlist_ids, force }),
  activeScan: () => request<{ job: ScanJob | null }>("GET", "/api/scan/active"),
  scan: (id: string) => request<ScanJob>("GET", `/api/scan/${id}`),
  analysis: () => request<Analysis>("GET", "/api/analysis"),
  saveSettings: (s: Partial<MatchSettings>) => request<MatchSettings>("PUT", "/api/settings", s),
  setGroupState: (signature: string, status: "reviewed" | "ignored" | null) =>
    request("POST", "/api/groups/state", { signature, status }),
  ignorePair: (key_a: string, key_b: string) => request("POST", "/api/ignore-pair", { key_a, key_b }),
  resetIgnored: () => request("POST", "/api/ignore/reset"),
  previewCleanup: (removals: Removal[]) =>
    request<CleanupPreview>("POST", "/api/cleanup/preview", {
      removals: removals.map(({ playlist_id, position, uri, added_at }) => ({ playlist_id, position, uri, added_at })),
    }),
  applyCleanup: (plan_id: string) =>
    request<CleanupResult>("POST", "/api/cleanup/apply", { plan_id, confirm: true }),
  history: () => request<{ changes: Change[] }>("GET", "/api/history"),
  backups: () => request<{ backups: Backup[]; limitations: string[] }>("GET", "/api/backups"),
  restorePreview: (id: string, mode: "removed" | "full") =>
    request<RestorePreview>("POST", `/api/backups/${id}/restore/preview`, { mode }),
  restore: (id: string, mode: "removed" | "full") =>
    request<{ status: string; summary: string }>("POST", `/api/backups/${id}/restore`, { mode, confirm: true }),
  resetDemo: () => request("POST", "/api/demo/reset"),
};
