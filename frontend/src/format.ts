import type { MatchClass, Mode, TrackInfo } from "./types";

export function formatDuration(ms: number | null | undefined): string {
  if (!ms) return "–";
  const total = Math.round(ms / 1000);
  return `${Math.floor(total / 60)}:${String(total % 60).padStart(2, "0")}`;
}

export function formatDate(iso: string | null | undefined): string {
  if (!iso) return "–";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime()) || d.getFullYear() < 2000) return "–";
  return d.toLocaleDateString(undefined, { year: "numeric", month: "short", day: "numeric" });
}

export function formatTimestamp(seconds: number | null | undefined): string {
  if (!seconds) return "Never";
  return new Date(seconds * 1000).toLocaleString(undefined, {
    year: "numeric",
    month: "short",
    day: "numeric",
    hour: "numeric",
    minute: "2-digit",
  });
}

export function relativeTime(seconds: number | null | undefined): string {
  if (!seconds) return "never";
  const diff = Date.now() / 1000 - seconds;
  if (diff < 60) return "just now";
  if (diff < 3600) return `${Math.floor(diff / 60)} min ago`;
  if (diff < 86400) return `${Math.floor(diff / 3600)} h ago`;
  return `${Math.floor(diff / 86400)} d ago`;
}

export const CLASS_META: Record<MatchClass, { label: string; className: string; rank: number }> = {
  exact_duplicate: { label: "Exact duplicate", className: "bg-rose-500/15 text-rose-300 ring-rose-500/30", rank: 5 },
  same_recording: { label: "Same recording", className: "bg-orange-500/15 text-orange-300 ring-orange-500/30", rank: 4 },
  likely_duplicate: { label: "Likely duplicate", className: "bg-amber-500/15 text-amber-200 ring-amber-500/30", rank: 3 },
  alternate_version: { label: "Alternate version", className: "bg-sky-500/15 text-sky-300 ring-sky-500/30", rank: 2 },
  possible_related: { label: "Possibly related", className: "bg-violet-500/15 text-violet-300 ring-violet-500/30", rank: 1 },
};

export const MODE_META: Record<Mode, { label: string; description: string }> = {
  within: {
    label: "Within playlist",
    description: "Duplicates inside a single playlist. These are the usual cleanup candidates.",
  },
  cross: {
    label: "Across playlists",
    description: "The same song in several playlists. Often intentional, so nothing is suggested for removal.",
  },
  alternate: {
    label: "Alternate versions",
    description: "Live, acoustic, remix, re-recorded and other versions of the same song.",
  },
  similar: {
    label: "Similar songs",
    description: "Same title by different artists (covers or unrelated songs with the same name).",
  },
};

export const LABEL_NAMES: Record<string, string> = {
  remaster: "Remaster",
  deluxe: "Deluxe",
  single_version: "Single",
  album_version: "Album ver.",
  mono: "Mono",
  stereo: "Stereo",
  soundtrack: "Soundtrack",
  year: "Year",
  explicit_label: "Explicit",
  clean_label: "Clean",
  original_mix: "Original mix",
  live: "Live",
  acoustic: "Acoustic",
  radio_edit: "Radio edit",
  edit: "Edit",
  extended: "Extended",
  instrumental: "Instrumental",
  remix: "Remix",
  sped_up: "Sped up",
  slowed: "Slowed",
  re_recording: "Re-recorded",
  cover: "Cover",
  demo: "Demo",
  acapella: "A cappella",
  karaoke: "Karaoke",
  orchestral: "Orchestral",
  piano: "Piano",
  reprise: "Reprise",
  other_version: "Version",
};

export function spotifyUrl(track: TrackInfo, demo: boolean): string | null {
  if (track.is_local) return null;
  if (!demo && track.url) return track.url;
  if (!demo && track.id) return `https://open.spotify.com/track/${track.id}`;
  const q = `${track.name} ${track.artists[0] ?? ""}`.trim();
  return `https://open.spotify.com/search/${encodeURIComponent(q)}`;
}
