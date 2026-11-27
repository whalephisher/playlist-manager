import { useEffect, useState } from "react";
import { api } from "../api";
import { Artwork, Button, Card, Icon, Spinner } from "../components/ui";
import { formatTimestamp, relativeTime } from "../format";
import { useApp } from "../state";
import type { Dashboard as DashboardData } from "../types";

function Stat({ label, value, hint, tone }: { label: string; value: string | number; hint?: string; tone?: string }) {
  return (
    <Card className="p-4">
      <div className="text-xs text-muted">{label}</div>
      <div className={`mt-1 text-2xl font-semibold tabular-nums ${tone ?? ""}`}>{value}</div>
      {hint && <div className="mt-0.5 text-[11px] text-muted">{hint}</div>}
    </Card>
  );
}

export function Dashboard() {
  const { auth, isDemo, startScan, scanJob, navigate, dataVersion, bumpData, setError } = useApp();
  const [data, setData] = useState<DashboardData | null>(null);

  useEffect(() => {
    let cancelled = false;
    (async () => {
      try {
        // Make sure the playlist list exists before showing counts.
        await api.playlists();
        const d = await api.dashboard();
        if (!cancelled) setData(d);
      } catch (e) {
        if (!cancelled) setError((e as Error).message);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [dataVersion, setError]);

  const scanning = scanJob?.status === "running";
  const s = data?.stats;
  const refreshExpiry = auth.token?.refresh_token_expires_at;

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div className="flex items-center gap-4">
          <Artwork src={auth.user?.image_url} label={auth.user?.display_name ?? "?"} size={56} rounded="rounded-full" />
          <div>
            <h1 className="text-2xl font-semibold">{auth.user?.display_name}</h1>
            <p className="text-sm text-muted">
              {isDemo ? "Demo account with mock data" : `Connected Spotify account · ${auth.user?.id}`}
              {refreshExpiry && (
                <> · login valid until {new Date(refreshExpiry * 1000).toLocaleDateString()}</>
              )}
            </p>
          </div>
        </div>
        <div className="flex gap-2">
          {isDemo && (
            <Button
              onClick={async () => {
                if (!confirm("Reset the demo playlists, history and backups?")) return;
                await api.resetDemo();
                bumpData();
              }}
            >
              <Icon name="undo" /> Reset demo data
            </Button>
          )}
          <Button variant="primary" disabled={scanning} onClick={() => startScan(null)}>
            <Icon name="refresh" /> Scan all playlists
          </Button>
        </div>
      </div>

      {!data ? (
        <div className="py-10 text-center"><Spinner /></div>
      ) : (
        <>
          <div className="grid grid-cols-2 gap-3 md:grid-cols-3 lg:grid-cols-6">
            <Stat
              label="Accessible playlists"
              value={data.playlists_readable}
              hint={`${data.playlists_total} total, ${data.playlists_total - data.playlists_readable} followed only`}
            />
            <Stat label="Tracks scanned" value={s ? s.tracks_scanned.toLocaleString() : "–"}
              hint={s ? `${data.playlists_scanned} playlists, ${s.unique_tracks.toLocaleString()} unique` : "Run a scan"} />
            <Stat label="Exact duplicates" value={s ? s.exact_duplicates : "–"} hint="Extra copies within a playlist" tone="text-rose-300" />
            <Stat label="Likely duplicates" value={s ? s.likely_duplicates : "–"} hint="Same song, different release" tone="text-amber-200" />
            <Stat label="Alternate versions" value={s ? s.alternate_version_groups : "–"} hint="Groups of live/remix/etc." tone="text-sky-300" />
            <Stat label="Last scan" value={data.last_scan_at ? relativeTime(data.last_scan_at) : "Never"}
              hint={data.last_scan_at ? formatTimestamp(data.last_scan_at) : undefined} />
          </div>

          {s ? (
            <Card className="flex flex-wrap items-center justify-between gap-4 p-5">
              <div className="text-sm text-zinc-300">
                {s.exact_duplicates + s.likely_duplicates > 0
                  ? `${s.exact_duplicates + s.likely_duplicates} tracks look like duplicates inside playlists, and ${s.cross_playlist_groups} songs appear in more than one playlist.`
                  : "No duplicates found inside playlists with the current sensitivity."}
                <div className="mt-1 text-xs text-muted">
                  Analysis compared {s.candidate_pairs.toLocaleString()} candidate pairs in {Math.round(s.elapsed_ms)} ms
                  {s.api_requests !== undefined && ` · ${s.api_requests} Spotify API requests in the last scan`}.
                </div>
              </div>
              <Button variant="primary" onClick={() => navigate("review")}>Review duplicates</Button>
            </Card>
          ) : (
            <Card className="p-5 text-sm text-zinc-300">
              No scan yet. Scan all playlists here, or pick specific ones on the{" "}
              <button className="text-accent underline" onClick={() => navigate("playlists")}>Playlists</button> page.
            </Card>
          )}

          <Card className="p-5">
            <h2 className="mb-3 flex items-center gap-2 text-sm font-semibold"><Icon name="info" /> Spotify API limitations</h2>
            <ul className="list-disc space-y-1.5 pl-5 text-sm text-zinc-400">
              {data.limitations.map((l) => <li key={l}>{l}</li>)}
            </ul>
          </Card>
        </>
      )}
    </div>
  );
}
