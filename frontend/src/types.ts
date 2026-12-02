export type MatchClass =
  | "exact_duplicate"
  | "same_recording"
  | "likely_duplicate"
  | "alternate_version"
  | "possible_related";

export type Mode = "within" | "cross" | "alternate" | "similar";

export interface TrackInfo {
  key: string;
  id: string | null;
  uri: string | null;
  name: string;
  artists: string[];
  album: string | null;
  album_type: string | null;
  image: string | null;
  duration_ms: number | null;
  isrc: string | null;
  explicit: boolean | null;
  release_date: string | null;
  is_local: boolean;
  is_playable: boolean | null;
  unavailable_reason: string | null;
  url: string | null;
}

export interface Member {
  occurrence_id: string;
  playlist_id: string;
  playlist_name: string;
  position: number;
  added_at: string | null;
  track: TrackInfo;
  version_labels: string[];
  classification: MatchClass;
  score: number;
  reasons: string[];
  is_anchor: boolean;
  recommendation: "keep" | "remove" | null;
  removable: boolean;
  note: string | null;
}

export interface Group {
  id: string;
  signature: string;
  mode: Mode;
  playlist_id: string | null;
  playlist_name: string | null;
  classification: MatchClass;
  score: number;
  title: string;
  artist: string;
  image: string | null;
  keeper_reason: string | null;
  secondary: boolean;
  playlist_count: number;
  members: Member[];
  state: "reviewed" | "ignored" | null;
}

export interface AnalysisStats {
  tracks_scanned: number;
  unique_tracks: number;
  playlists: number;
  candidate_pairs: number;
  matched_pairs: number;
  exact_duplicates: number;
  likely_duplicates: number;
  alternate_version_groups: number;
  similar_groups: number;
  cross_playlist_groups: number;
  elapsed_ms: number;
  api_requests?: number;
}

export interface MatchSettings {
  title_threshold: number;
  artist_threshold: number;
  duration_tolerance_s: number;
  min_score: number;
  cross_artist_title_threshold: number;
  remaster_is_duplicate: boolean;
  include_cross_artist: boolean;
  duplicate_versions: string[];
  custom_version_phrases: string[];
}

export interface Analysis {
  available: boolean;
  groups: Group[];
  stats: AnalysisStats | null;
  scanned_playlists: string[];
  last_scan_at: number | null;
  settings: MatchSettings;
}

export interface Playlist {
  id: string;
  name: string;
  description: string | null;
  owner_id: string | null;
  owner_name: string | null;
  image: string | null;
  total_items: number | null;
  collaborative: boolean;
  public: boolean | null;
  is_owner: boolean;
  access_status: "readable" | "not_owned" | "forbidden" | "unknown";
  can_modify: boolean;
  cached_items: number | null;
  cache_fresh: boolean;
  items_fetched_at: number | null;
  last_error: string | null;
  scanned: boolean;
  duplicate_count: number | null;
}

export interface ScanJob {
  id: string;
  status: "running" | "completed" | "failed";
  phase: string;
  current_playlist: string | null;
  playlists_done: number;
  playlists_total: number;
  tracks_loaded: number;
  current_progress: { loaded: number; total: number | null } | null;
  fetched: number;
  cached: number;
  skipped: { id: string; name: string; reason: string }[];
  errors: { id: string | null; name: string | null; error: string }[];
  started_at: number;
  finished_at: number | null;
  stats: AnalysisStats | null;
}

export interface AuthStatus {
  spotify_configured: boolean;
  redirect_uri: string;
  scopes: string[];
  authenticated: boolean;
  mode: "spotify" | "demo" | null;
  user: { id: string; display_name: string | null; image_url: string | null } | null;
  token: { scopes: string[]; authorized_at: number; refresh_token_expires_at: number } | null;
}

export interface Dashboard {
  playlists_total: number;
  playlists_readable: number;
  playlists_scanned: number;
  last_scan_at: number | null;
  stats: AnalysisStats | null;
  limitations: string[];
}

export interface Removal {
  playlist_id: string;
  position: number;
  uri: string;
  added_at: string | null;
  name: string;
  artist: string;
  playlist_name: string;
}

export interface SlimItem {
  position: number;
  uri: string;
  track_id: string | null;
  name: string;
  artists: string[];
  album: string | null;
  duration_ms: number | null;
  isrc: string | null;
  added_at: string | null;
  is_local: boolean;
  is_playable: boolean | null;
  image: string | null;
}

export interface PreviewPlaylist {
  playlist_id: string;
  playlist_name: string;
  errors: string[];
  warnings: string[];
  removals: (SlimItem & {
    kind: "only_occurrence" | "one_of_repeated" | "all_occurrences";
    occurrences_in_playlist: number;
    occurrences_removed: number;
  })[];
  reinsert_count: number;
  before_count?: number;
  after_count?: number;
}

export interface CleanupPreview {
  plan_id: string;
  playlists: PreviewPlaylist[];
  total_removals: number;
  has_errors: boolean;
}

export interface CleanupResult {
  results: {
    playlist_id: string;
    playlist_name: string;
    status: "success" | "partial" | "failed" | "skipped";
    message: string;
    backup_id?: string;
  }[];
}

export interface Change {
  id: string;
  playlist_id: string;
  playlist_name: string;
  backup_id: string | null;
  kind: "cleanup" | "restore";
  created_at: number;
  status: "success" | "partial" | "failed";
  summary: string;
  details: {
    removed?: (SlimItem & { kind?: string })[];
    restored?: SlimItem[];
    skipped?: SlimItem[];
    error?: string | null;
    verify_error?: string | null;
    mode?: string;
  };
}

export interface Backup {
  id: string;
  playlist_id: string;
  playlist_name: string;
  snapshot_id: string | null;
  created_at: number;
  reason: string;
  item_count: number;
}

export interface RestorePreview {
  backup_id: string;
  playlist_id: string;
  playlist_name: string;
  mode: "removed" | "full";
  current_count: number;
  result_count: number;
  tracks: SlimItem[];
  skipped: SlimItem[];
  description: string;
  warnings: string[];
}

export interface PlaylistTrack {
  position: number;
  uri: string | null;
  added_at: string | null;
  is_local?: boolean;
  track: {
    name: string;
    artists: { name: string }[];
    album_name: string | null;
    album_image: string | null;
    duration_ms: number | null;
    is_local: boolean;
    is_playable: boolean | null;
    external_url: string | null;
    uri?: string | null;
  };
}
export interface PlaylistContents {
  items: PlaylistTrack[];
  snapshot_id: string;
  from_cache?: boolean;
}
