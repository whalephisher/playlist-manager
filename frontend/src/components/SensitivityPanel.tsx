import { useEffect, useState } from "react";
import type { MatchSettings } from "../types";
import { Button, Card } from "./ui";

const VERSIONS: Record<string, string> = {
  studio: "Studio",
  live: "Live / in concert / Spotify session",
  acoustic: "Acoustic / unplugged / stripped",
  electric: "Electric version",
  radio_edit: "Radio edit",
  edit: "Edit",
  extended: "Extended / club / 12\" mix",
  cutdown: "Cutdown / short version",
  instrumental: "Instrumental",
  remix: "Remix / rework / dub",
  sped_up: "Sped-up / nightcore",
  slowed: "Slowed / reverb",
  lofi: "Lo-fi",
  re_recording: "Re-recorded / Taylor’s Version",
  cover: "Cover",
  demo: "Demo",
  rough_mix: "Rough mix",
  alternate_take: "Alternate take",
  rehearsal: "Rehearsal",
  incomplete: "Incomplete",
  breakdown: "Breakdown",
  acapella: "A cappella",
  karaoke: "Karaoke / backing track",
  orchestral: "Orchestral / symphonic",
  piano: "Piano version",
  quiet: "Quiet / soft version",
  duet: "Duet",
  solo: "Solo version",
  spontaneous: "Spontaneous",
  mashup: "Mashup",
  medley: "Medley",
  genre_version: "Genre arrangement (pop/rock/folk/…)",
  language_version: "Language version (Spanish/English/…)",
  tiktok: "TikTok version",
  commentary: "Commentary",
  reprise: "Reprise",
  other_version: "Other “… version” wording",
  custom_version: "Custom phrases below",
};

const PRESETS: Record<string, Partial<MatchSettings>> = {
  Strict: { title_threshold: 93, artist_threshold: 92, duration_tolerance_s: 1, min_score: 70, cross_artist_title_threshold: 100 },
  Balanced: { title_threshold: 85, artist_threshold: 85, duration_tolerance_s: 3, min_score: 50, cross_artist_title_threshold: 95 },
  Loose: { title_threshold: 78, artist_threshold: 78, duration_tolerance_s: 8, min_score: 35, cross_artist_title_threshold: 90 },
};

function Slider({ label, hint, value, min, max, step = 1, unit = "", onChange }: {
  label: string; hint: string; value: number; min: number; max: number; step?: number; unit?: string;
  onChange: (v: number) => void;
}) {
  return (
    <label className="block">
      <div className="flex items-baseline justify-between text-sm">
        <span>{label}</span>
        <span className="tabular-nums text-accent">{value}{unit}</span>
      </div>
      <input type="range" min={min} max={max} step={step} value={value} onChange={(e) => onChange(Number(e.target.value))} className="w-full" />
      <div className="text-[11px] text-muted">{hint}</div>
    </label>
  );
}

export function SensitivityPanel({ settings, onSave, onResetIgnored, busy, saveLabel, description }: {
  settings: MatchSettings;
  onSave: (s: MatchSettings) => void;
  onResetIgnored: () => void;
  busy: boolean;
  saveLabel?: string;
  description?: string;
}) {
  const [draft, setDraft] = useState(settings);
  useEffect(() => setDraft(settings), [settings]);
  const set = <K extends keyof MatchSettings>(k: K, v: MatchSettings[K]) => setDraft((d) => ({ ...d, [k]: v }));
  const dirty = JSON.stringify(draft) !== JSON.stringify(settings);

  return (
    <Card className="p-5">
      <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="text-sm font-semibold">Matching rules</h2>
          <p className="text-xs text-muted">
            {description ?? "Choose what counts as a duplicate before you scan. Re-analysis runs locally on cached data."}
          </p>
        </div>
        <div className="flex gap-1">
          {Object.entries(PRESETS).map(([name, p]) => (
            <Button key={name} size="sm" variant="ghost" onClick={() => setDraft((d) => ({ ...d, ...p }))}>{name}</Button>
          ))}
        </div>
      </div>
      <div className="grid gap-5 md:grid-cols-2 lg:grid-cols-3">
        <Slider label="Title similarity" hint="Minimum fuzzy title match for the same artist" value={draft.title_threshold}
          min={60} max={100} unit="%" onChange={(v) => set("title_threshold", v)} />
        <Slider label="Artist similarity" hint="How close artist names must be to count as the same artist" value={draft.artist_threshold}
          min={60} max={100} unit="%" onChange={(v) => set("artist_threshold", v)} />
        <Slider label="Duration tolerance" hint="Larger differences are treated as different edits" value={draft.duration_tolerance_s}
          min={0} max={20} unit="s" onChange={(v) => set("duration_tolerance_s", v)} />
        <Slider label="Minimum score" hint="Hide matches with a lower heuristic score" value={draft.min_score}
          min={0} max={95} onChange={(v) => set("min_score", v)} />
        <Slider label="Cross-artist title match" hint="Title similarity needed to flag songs by different artists" value={draft.cross_artist_title_threshold}
          min={80} max={100} unit="%" onChange={(v) => set("cross_artist_title_threshold", v)} />
        <div className="space-y-3 text-sm">
          <label className="flex items-start gap-2">
            <input type="checkbox" className="mt-1" checked={draft.remaster_is_duplicate} onChange={(e) => set("remaster_is_duplicate", e.target.checked)} />
            <span>Treat remasters as duplicates<div className="text-[11px] text-muted">Off: remasters are listed as alternate versions</div></span>
          </label>
          <label className="flex items-start gap-2">
            <input type="checkbox" className="mt-1" checked={draft.include_cross_artist} onChange={(e) => set("include_cross_artist", e.target.checked)} />
            <span>Look for same-title songs by other artists<div className="text-[11px] text-muted">Possible covers; generic titles are always excluded</div></span>
          </label>
        </div>
      </div>
      <div className="mt-5 space-y-3 border-t border-line pt-4">
        <h3 className="text-sm font-semibold">Which versions count as duplicates?</h3>
        <p className="text-xs text-muted">By default these are alternate versions. Select versions to include as likely duplicates when the song title and artist match, even when durations differ. Review them before removing anything.</p>
        <div className="grid gap-2 text-sm sm:grid-cols-2 lg:grid-cols-3">
          {Object.entries(VERSIONS).map(([key, label]) => (
            <label key={key} className="flex items-center gap-2">
              <input type="checkbox" checked={draft.duplicate_versions.includes(key)} onChange={(e) =>
                set("duplicate_versions", e.target.checked ? [...draft.duplicate_versions, key] : draft.duplicate_versions.filter((v) => v !== key))} />
              {label}
            </label>
          ))}
        </div>
        <label className="block text-sm">Additional version phrases (one per line)
          <textarea className="mt-2 block min-h-24 w-full rounded-lg bg-raised p-3 ring-1 ring-line" maxLength={4050}
            value={draft.custom_version_phrases.join("\n")} placeholder={"Coffeehouse session\nCampfire take"}
            onChange={(e) => set("custom_version_phrases", e.target.value.split("\n"))} />
        </label>
        <p className="text-xs text-muted">Adds to the built-in labels. Phrases match within parentheses, brackets, or after a spaced dash, such as “Song - Campfire take”. Up to 50 phrases, 80 characters each. Select “Custom phrases below” to count them as duplicates.</p>
      </div>
      <div className="mt-5 flex flex-wrap items-center justify-between gap-2 border-t border-line pt-4">
        <Button size="sm" variant="ghost" onClick={onResetIgnored}>Restore ignored matches</Button>
        <div className="flex gap-2">
          <Button size="sm" variant="ghost" disabled={!dirty} onClick={() => setDraft(settings)}>Discard</Button>
          <Button size="sm" variant="primary" disabled={!dirty || busy} onClick={() => onSave(draft)}>
            {saveLabel ?? "Apply & re-analyze"}
          </Button>
        </div>
      </div>
    </Card>
  );
}
