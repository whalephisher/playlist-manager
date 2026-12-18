import { useCallback, useEffect, useMemo, useState } from "react";
import { api } from "../api";
import { CleanupModal } from "../components/CleanupModal";
import { GroupCard } from "../components/GroupCard";
import { SensitivityPanel } from "../components/SensitivityPanel";
import { Button, EmptyState, Icon, Spinner, cx } from "../components/ui";
import { CLASS_META, MODE_META, formatTimestamp } from "../format";
import { useApp } from "../state";
import type { Analysis, CleanupResult, Group, MatchClass, MatchSettings, Member, Mode, Removal } from "../types";

type Sort = "score" | "artist" | "title" | "added";
const PAGE = 40;
const ALL_CLASSES = Object.keys(CLASS_META) as MatchClass[];

export function Review() {
  const app = useApp();
  const { dataVersion, bumpData, isSelected, setRemove, setManyRemove, selection, clearSelection, navigate, setError } = app;
  const [analysis, setAnalysis] = useState<Analysis | null>(null);
  const [loading, setLoading] = useState(true);
  const [mode, setMode] = useState<Mode>("within");
  const [query, setQuery] = useState("");
  const [classes, setClasses] = useState<Set<MatchClass>>(new Set(ALL_CLASSES));
  const [sort, setSort] = useState<Sort>("score");
  const [playlistFilter, setPlaylistFilter] = useState<string>(() => sessionStorage.getItem("review-playlist") ?? "all");
  const [showReviewed, setShowReviewed] = useState(true);
  const [showIgnored, setShowIgnored] = useState(false);
  const [expanded, setExpanded] = useState<Set<string>>(new Set());
  const [limit, setLimit] = useState(PAGE);
  const [showSettings, setShowSettings] = useState(false);
  const [savingSettings, setSavingSettings] = useState(false);
  const [cleanupRemovals, setCleanupRemovals] = useState<Removal[] | null>(null);

  const load = useCallback(async () => {
    try {
      setAnalysis(await api.analysis());
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setLoading(false);
    }
  }, [setError]);

  useEffect(() => {
    sessionStorage.removeItem("review-playlist");
  }, []);

  useEffect(() => {
    load();
  }, [load, dataVersion]);

  useEffect(() => setLimit(PAGE), [mode, query, classes, sort, playlistFilter, showReviewed, showIgnored]);

  const groups = analysis?.groups ?? [];

  const counts = useMemo(() => {
    const c: Record<Mode, number> = { within: 0, cross: 0, alternate: 0, similar: 0 };
    for (const g of groups) if (g.state !== "ignored") c[g.mode]++;
    return c;
  }, [groups]);

  const playlistsInMode = useMemo(() => {
    const m = new Map<string, string>();
    for (const g of groups) if (g.mode === mode) for (const mb of g.members) m.set(mb.playlist_id, mb.playlist_name);
    return [...m.entries()].sort((a, b) => a[1].localeCompare(b[1]));
  }, [groups, mode]);

  const visible = useMemo(() => {
    const q = query.trim().toLowerCase();
    const latest = (g: Group) => g.members.reduce((acc, m) => (m.added_at && m.added_at > acc ? m.added_at : acc), "");
    const list = groups.filter((g) => {
      if (g.mode !== mode) return false;
      if (g.state === "ignored" && !showIgnored) return false;
      if (g.state === "reviewed" && !showReviewed) return false;
      if (playlistFilter !== "all" && !g.members.some((m) => m.playlist_id === playlistFilter)) return false;
      if (!g.members.some((m) => !m.is_anchor && classes.has(m.classification))) return false;
      if (q) {
        const hay = g.members.map((m) => `${m.track.name} ${m.track.artists.join(" ")} ${m.track.album ?? ""}`).join(" ").toLowerCase();
        if (!hay.includes(q)) return false;
      }
      return true;
    });
    const sorters: Record<Sort, (a: Group, b: Group) => number> = {
      score: (a, b) => CLASS_META[b.classification].rank - CLASS_META[a.classification].rank || b.score - a.score,
      artist: (a, b) => a.artist.localeCompare(b.artist) || a.title.localeCompare(b.title),
      title: (a, b) => a.title.localeCompare(b.title),
      added: (a, b) => latest(b).localeCompare(latest(a)),
    };
    return list.sort(sorters[sort]);
  }, [groups, mode, query, classes, sort, playlistFilter, showReviewed, showIgnored]);

  const patchGroup = (sig: string, patch: Partial<Group>) =>
    setAnalysis((a) => (a ? { ...a, groups: a.groups.map((g) => (g.signature === sig ? { ...g, ...patch } : g)) } : a));

  const setState = useCallback(async (g: Group, state: "reviewed" | "ignored" | null) => {
    patchGroup(g.signature, { state });
    if (state === "ignored") setManyRemove(g.members, false);
    try {
      await api.setGroupState(g.signature, state);
    } catch (e) {
      setError((e as Error).message);
    }
  }, [setManyRemove, setError]);

  const applySuggestion = useCallback((g: Group) => {
    setManyRemove(g.members.filter((m) => m.recommendation === "remove"), true);
    setManyRemove(g.members.filter((m) => m.recommendation !== "remove"), false);
  }, [setManyRemove]);

  const keepAll = useCallback((g: Group) => setManyRemove(g.members, false), [setManyRemove]);

  const notAMatch = useCallback(async (g: Group, m: Member) => {
    const anchor = g.members.find((x) => x.is_anchor);
    if (!anchor) return;
    setRemove(m, false);
    try {
      await api.ignorePair(anchor.track.key, m.track.key);
      await load();
    } catch (e) {
      setError((e as Error).message);
    }
  }, [load, setRemove, setError]);

  const toggleExpanded = useCallback((id: string) =>
    setExpanded((prev) => {
      const next = new Set(prev);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    }), []);

  const saveSettings = async (s: MatchSettings) => {
    setSavingSettings(true);
    try {
      await api.saveSettings(s);
      clearSelection();
      bumpData();
      await load();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setSavingSettings(false);
    }
  };

  const onApplied = (r: CleanupResult) => {
    clearSelection(r.results.filter((x) => x.status === "success" || x.status === "partial").map((x) => x.playlist_id));
  };

  const suggestionsInView = visible.filter((g) => g.state !== "ignored").flatMap((g) => g.members.filter((m) => m.recommendation === "remove"));
  const selectionList = [...selection.values()];
  const selectionPlaylists = new Set(selectionList.map((s) => s.playlist_id));

  if (loading) return <div className="py-16 text-center"><Spinner /></div>;
  if (!analysis?.available) {
    return (
      <div className="space-y-4">
        <EmptyState title="Nothing to review yet">
          Set matching rules on the{" "}
          <button className="text-accent underline" onClick={() => navigate("dashboard")}>Dashboard</button>
          , then scan your playlists.{" "}
          <button className="text-accent underline" onClick={() => navigate("playlists")}>Go to playlists</button>
        </EmptyState>
        {analysis && (
          <SensitivityPanel
            settings={analysis.settings}
            busy={savingSettings}
            onSave={saveSettings}
            description="You can also edit these on the Dashboard before scanning."
            onResetIgnored={async () => { await api.resetIgnored(); await load(); }}
          />
        )}
      </div>
    );
  }

  return (
    <div className="space-y-4 pb-24">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="text-2xl font-semibold">Review duplicates</h1>
          <p className="text-sm text-muted">
            {analysis.stats?.tracks_scanned.toLocaleString()} tracks in {analysis.scanned_playlists.length} playlists ·
            scanned {formatTimestamp(analysis.last_scan_at)}. Scores are heuristic (0-100), not probabilities.
          </p>
        </div>
        <Button onClick={() => setShowSettings((v) => !v)} variant={showSettings ? "primary" : "secondary"}>
          <Icon name="sliders" /> Matching rules
        </Button>
      </div>

      {showSettings && (
        <SensitivityPanel
          settings={analysis.settings}
          busy={savingSettings}
          onSave={saveSettings}
          description="Tweaks re-run locally on cached scan data. Prefer setting rules on the Dashboard before a new scan."
          onResetIgnored={async () => {
            await api.resetIgnored();
            await load();
          }}
        />
      )}

      <div className="flex flex-wrap gap-x-1 border-b border-line">
        {(Object.keys(MODE_META) as Mode[]).map((m) => (
          <button
            key={m}
            onClick={() => {
              setMode(m);
              setPlaylistFilter("all");
            }}
            className={cx(
              "-mb-px flex items-center gap-2 border-b-2 px-3 py-2 text-sm whitespace-nowrap",
              mode === m ? "border-accent text-white" : "border-transparent text-muted hover:text-white",
            )}
          >
            {MODE_META[m].label}
            <span className="rounded-full bg-raised px-1.5 text-[11px] tabular-nums">{counts[m]}</span>
          </button>
        ))}
      </div>
      <p className="text-xs text-muted">{MODE_META[mode].description}</p>

      <div className="flex flex-wrap items-center gap-2">
        <div className="relative min-w-56 flex-1">
          <Icon name="search" className="absolute left-3 top-1/2 -translate-y-1/2 text-muted" />
          <input
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Search by song, artist or album"
            className="w-full rounded-full bg-raised py-1.5 pl-9 pr-4 text-sm ring-1 ring-line outline-none focus:ring-accent"
          />
        </div>
        <select value={playlistFilter} onChange={(e) => setPlaylistFilter(e.target.value)}
          className="rounded-full bg-raised px-3 py-1.5 text-sm ring-1 ring-line outline-none">
          <option value="all">All playlists</option>
          {playlistsInMode.map(([id, name]) => <option key={id} value={id}>{name}</option>)}
        </select>
        <select value={sort} onChange={(e) => setSort(e.target.value as Sort)}
          className="rounded-full bg-raised px-3 py-1.5 text-sm ring-1 ring-line outline-none">
          <option value="score">Sort: similarity</option>
          <option value="artist">Sort: artist</option>
          <option value="title">Sort: title</option>
          <option value="added">Sort: date added</option>
        </select>
        <label className="flex items-center gap-1.5 text-xs text-zinc-300">
          <input type="checkbox" checked={showReviewed} onChange={(e) => setShowReviewed(e.target.checked)} /> Reviewed
        </label>
        <label className="flex items-center gap-1.5 text-xs text-zinc-300">
          <input type="checkbox" checked={showIgnored} onChange={(e) => setShowIgnored(e.target.checked)} /> Ignored
        </label>
      </div>

      <div className="flex flex-wrap items-center gap-1.5">
        {ALL_CLASSES.map((c) => {
          const on = classes.has(c);
          return (
            <button
              key={c}
              onClick={() => setClasses((prev) => {
                const next = new Set(prev);
                if (next.has(c)) next.delete(c);
                else next.add(c);
                return next;
              })}
              className={cx("rounded-full px-2.5 py-0.5 text-xs ring-1 ring-inset transition-opacity",
                CLASS_META[c].className, !on && "opacity-30")}
            >
              {CLASS_META[c].label}
            </button>
          );
        })}
        <span className="ml-auto flex gap-2">
          <Button size="sm" variant="ghost" onClick={() => setExpanded(new Set(visible.slice(0, limit).map((g) => g.id)))}>Expand all</Button>
          <Button size="sm" variant="ghost" onClick={() => setExpanded(new Set())}>Collapse all</Button>
          {mode === "within" && suggestionsInView.length > 0 && (
            <Button size="sm" onClick={() => setManyRemove(suggestionsInView, true)}>
              Select {suggestionsInView.length} suggested removals
            </Button>
          )}
        </span>
      </div>

      {visible.length === 0 ? (
        <EmptyState title="No matches in this view">
          Try another mode, include more classifications, or loosen the sensitivity.
        </EmptyState>
      ) : (
        <div className="space-y-2">
          {visible.slice(0, limit).map((g) => (
            <GroupCard
              key={g.id}
              group={g}
              expanded={expanded.has(g.id)}
              onToggle={() => toggleExpanded(g.id)}
              isSelected={isSelected}
              setRemove={setRemove}
              applySuggestion={applySuggestion}
              keepAll={keepAll}
              setState={setState}
              notAMatch={notAMatch}
              isDemo={app.isDemo}
            />
          ))}
          {visible.length > limit && (
            <div className="pt-2 text-center">
              <Button onClick={() => setLimit((l) => l + PAGE)}>Show more ({visible.length - limit} remaining)</Button>
            </div>
          )}
        </div>
      )}

      {selection.size > 0 && (
        <div className="fixed inset-x-0 bottom-0 z-40 border-t border-line bg-surface/95 backdrop-blur md:left-60">
          <div className="mx-auto flex max-w-7xl flex-wrap items-center justify-between gap-3 px-4 py-3 md:px-8">
            <div className="text-sm">
              <span className="font-semibold text-rose-300">{selection.size}</span> track{selection.size === 1 ? "" : "s"} selected
              for removal in {selectionPlaylists.size} playlist{selectionPlaylists.size === 1 ? "" : "s"}
            </div>
            <div className="flex gap-2">
              <Button variant="ghost" onClick={() => clearSelection()}>Clear</Button>
              <Button variant="danger" onClick={() => setCleanupRemovals(selectionList)}>
                <Icon name="trash" /> Review changes
              </Button>
            </div>
          </div>
        </div>
      )}

      <CleanupModal
        open={cleanupRemovals !== null}
        removals={cleanupRemovals ?? []}
        onClose={() => {
          setCleanupRemovals(null);
          bumpData();
        }}
        onApplied={onApplied}
      />
    </div>
  );
}
