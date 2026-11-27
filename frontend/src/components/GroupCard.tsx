import { memo } from "react";
import { formatDate, formatDuration, LABEL_NAMES, MODE_META, spotifyUrl } from "../format";
import type { Group, Member } from "../types";
import { Artwork, Button, Chip, ClassBadge, Icon, Score, cx } from "./ui";

interface Props {
  group: Group;
  expanded: boolean;
  onToggle: () => void;
  isSelected: (m: Member) => boolean;
  setRemove: (m: Member, remove: boolean) => void;
  applySuggestion: (g: Group) => void;
  keepAll: (g: Group) => void;
  setState: (g: Group, state: "reviewed" | "ignored" | null) => void;
  notAMatch: (g: Group, m: Member) => void;
  isDemo: boolean;
}

function GroupCardImpl({
  group, expanded, onToggle, isSelected, setRemove, applySuggestion, keepAll, setState, notAMatch, isDemo,
}: Props) {
  const selectedCount = group.members.filter(isSelected).length;
  const suggested = group.members.filter((m) => m.recommendation === "remove").length;
  const playlists = [...new Set(group.members.map((m) => m.playlist_name))];

  return (
    <div
      className={cx(
        "rounded-xl bg-surface ring-1 transition-colors",
        group.state === "ignored" ? "opacity-50 ring-line" : selectedCount ? "ring-rose-500/40" : "ring-line",
      )}
    >
      <button onClick={onToggle} className="flex w-full items-center gap-3 px-4 py-3 text-left hover:bg-raised/50 rounded-xl">
        <Icon name="chevron" className={cx("text-muted transition-transform", expanded && "rotate-90")} />
        <Artwork src={group.image} label={group.title} size={40} />
        <div className="min-w-0 flex-1">
          <div className="flex items-center gap-2">
            <span className="truncate text-sm font-medium">{group.title}</span>
            {group.state === "reviewed" && <Chip tone="accent">Reviewed</Chip>}
            {group.state === "ignored" && <Chip>Ignored</Chip>}
            {group.secondary && <Chip>Partial match</Chip>}
          </div>
          <div className="truncate text-xs text-muted">
            {group.artist} · {group.members.length} tracks ·{" "}
            {group.mode === "within" ? group.playlist_name : `${playlists.length} playlist${playlists.length === 1 ? "" : "s"}`}
          </div>
        </div>
        <div className="hidden items-center gap-3 sm:flex">
          {selectedCount > 0 && <span className="text-xs font-medium text-rose-300">{selectedCount} to remove</span>}
          <ClassBadge value={group.classification} />
          <Score value={group.score} />
        </div>
      </button>

      {expanded && (
        <div className="border-t border-line">
          <div className="@container divide-y divide-line/60 text-sm">
                {group.members.map((m) => {
                  const selected = isSelected(m);
                  const url = spotifyUrl(m.track, isDemo);
                  return (
                    <div
                      key={m.occurrence_id}
                      className={cx(
                        "grid gap-x-4 gap-y-2 px-4 py-3 @2xl:grid-cols-[8rem_minmax(0,1fr)_minmax(0,17rem)]",
                        selected && "bg-rose-500/5",
                      )}
                    >
                      <div>
                        <div className="inline-flex overflow-hidden rounded-full ring-1 ring-line" title={m.note ?? undefined}>
                          <button
                            onClick={() => setRemove(m, false)}
                            className={cx("px-2.5 py-0.5 text-xs", !selected ? "bg-emerald-500/20 text-emerald-200" : "text-muted hover:text-white")}
                          >
                            Keep
                          </button>
                          <button
                            disabled={!m.removable}
                            onClick={() => setRemove(m, true)}
                            className={cx(
                              "px-2.5 py-0.5 text-xs disabled:cursor-not-allowed disabled:opacity-30",
                              selected ? "bg-rose-500/25 text-rose-200" : "text-muted hover:text-white",
                            )}
                          >
                            Remove
                          </button>
                        </div>
                        {m.is_anchor && group.mode === "within" && (
                          <div className="mt-1 flex items-center gap-1 text-[10px] text-accent">
                            <Icon name="star" className="h-3 w-3" /> Suggested keep
                          </div>
                        )}
                        {!m.is_anchor && m.recommendation === "remove" && !selected && (
                          <div className="mt-1 text-[10px] text-rose-300/80">Suggested remove</div>
                        )}
                      </div>
                      <div className="flex min-w-0 items-start gap-3">
                        <Artwork src={m.track.image} label={m.track.album ?? m.track.name} size={40} />
                        <div className="min-w-0">
                          <div className="font-medium leading-snug">{m.track.name}</div>
                          <div className="text-xs text-zinc-300">{m.track.artists.join(", ") || "Unknown artist"}</div>
                          <div className="mt-0.5 text-xs text-muted">
                            {m.track.album ?? "Unknown album"}
                            {m.track.album_type === "compilation" && " (compilation)"}
                            {" · "}
                            <span className="tabular-nums">{formatDuration(m.track.duration_ms)}</span>
                            {" · added "}
                            {formatDate(m.added_at)}
                          </div>
                          <div className="text-xs text-muted">
                            {m.playlist_name} <span className="text-zinc-500">#{m.position + 1}</span>
                          </div>
                          <div className="mt-1 flex flex-wrap gap-1">
                            {m.version_labels.map((l) => <Chip key={l}>{LABEL_NAMES[l] ?? l}</Chip>)}
                            {m.track.explicit && <Chip>E</Chip>}
                            {m.track.is_local && <Chip tone="warn">Local file</Chip>}
                            {m.track.is_playable === false && <Chip tone="warn">Unavailable</Chip>}
                            {!m.track.isrc && !m.track.is_local && <Chip>No ISRC</Chip>}
                          </div>
                        </div>
                      </div>
                      <div className="min-w-0">
                        {m.is_anchor ? (
                          <span className="text-xs text-muted">Reference track</span>
                        ) : (
                          <>
                            <div className="flex items-center gap-2">
                              <ClassBadge value={m.classification} compact />
                              <Score value={m.score} />
                            </div>
                            <ul className="mt-1 space-y-0.5 text-[11px] leading-snug text-zinc-400">
                              {m.reasons.map((r) => <li key={r}>• {r}</li>)}
                            </ul>
                          </>
                        )}
                        {m.note && <div className="mt-1 text-[11px] text-amber-200/80">{m.note}</div>}
                        <div className="mt-1.5 flex items-center gap-3">
                          {url && (
                            <a href={url} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1 text-xs text-muted hover:text-accent" title={isDemo ? "Demo tracks are fake; this searches Spotify instead" : "Open in Spotify"}>
                              <Icon name="external" className="h-3.5 w-3.5" /> Open in Spotify
                            </a>
                          )}
                          {!m.is_anchor && m.track.key !== group.members.find((x) => x.is_anchor)?.track.key && (
                            <button onClick={() => notAMatch(group, m)} className="text-xs text-muted hover:text-white" title="Never match these two tracks again">
                              Not a match
                            </button>
                          )}
                        </div>
                      </div>
                    </div>
                  );
                })}
          </div>
          <div className="flex flex-wrap items-center justify-between gap-3 border-t border-line px-4 py-3">
            <div className="text-xs text-muted">
              {group.keeper_reason ?? MODE_META[group.mode].description}
            </div>
            <div className="flex flex-wrap gap-2">
              {suggested > 0 && (
                <Button size="sm" onClick={() => applySuggestion(group)}>Apply suggestion</Button>
              )}
              {selectedCount > 0 && <Button size="sm" variant="ghost" onClick={() => keepAll(group)}>Keep all</Button>}
              <Button size="sm" variant="ghost" onClick={() => setState(group, group.state === "reviewed" ? null : "reviewed")}>
                <Icon name="check" /> {group.state === "reviewed" ? "Unmark reviewed" : "Mark reviewed"}
              </Button>
              <Button size="sm" variant="ghost" onClick={() => setState(group, group.state === "ignored" ? null : "ignored")}>
                <Icon name="eyeoff" /> {group.state === "ignored" ? "Unignore" : "Ignore group"}
              </Button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}

export const GroupCard = memo(GroupCardImpl);
