import { useState } from "react";
import { useApp } from "../state";
import { Alert, Button, Card, Spinner } from "./ui";

export function ScanProgress() {
  const { scanJob, navigate, page } = useApp();
  const [dismissed, setDismissed] = useState<string | null>(null);
  if (!scanJob || dismissed === scanJob.id) return null;

  if (scanJob.status === "running") {
    const total = Math.max(scanJob.playlists_total, 1);
    const inner = scanJob.current_progress?.total
      ? scanJob.current_progress.loaded / scanJob.current_progress.total
      : 0;
    const pct = Math.min(100, ((scanJob.playlists_done + inner) / total) * 100);
    return (
      <Card className="mb-5 p-4">
        <div className="flex items-center gap-3">
          <Spinner />
          <div className="min-w-0 flex-1">
            <div className="text-sm font-medium">{scanJob.phase}</div>
            <div className="truncate text-xs text-muted">
              {scanJob.current_playlist
                ? `${scanJob.current_playlist}${
                    scanJob.current_progress
                      ? ` · ${scanJob.current_progress.loaded}${scanJob.current_progress.total ? ` / ${scanJob.current_progress.total}` : ""} tracks`
                      : ""
                  }`
                : `${scanJob.playlists_done} of ${scanJob.playlists_total} playlists`}
            </div>
          </div>
          <div className="text-xs tabular-nums text-muted">
            {scanJob.playlists_done}/{scanJob.playlists_total} · {scanJob.tracks_loaded.toLocaleString()} tracks
          </div>
        </div>
        <div className="mt-3 h-1.5 overflow-hidden rounded-full bg-raised">
          <div className="h-full rounded-full bg-accent transition-all" style={{ width: `${pct}%` }} />
        </div>
      </Card>
    );
  }

  const failed = scanJob.status === "failed";
  return (
    <div className="mb-5">
      <Alert tone={failed ? "error" : scanJob.errors.length ? "warn" : "success"}>
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            {failed ? (
              <>Scan failed: {scanJob.errors.at(-1)?.error}</>
            ) : (
              <>
                Scan complete: {scanJob.stats?.tracks_scanned.toLocaleString() ?? 0} tracks in{" "}
                {scanJob.fetched + scanJob.cached} playlists ({scanJob.fetched} downloaded, {scanJob.cached} unchanged
                and loaded from cache).
                {scanJob.skipped.length > 0 && <> {scanJob.skipped.length} skipped (not accessible).</>}
                {scanJob.errors.length > 0 && (
                  <> Errors: {scanJob.errors.map((e) => `${e.name}: ${e.error}`).join("; ")}</>
                )}
              </>
            )}
          </div>
          <div className="flex gap-2">
            {!failed && page !== "review" && (
              <Button size="sm" variant="primary" onClick={() => navigate("review")}>Review results</Button>
            )}
            <Button size="sm" variant="ghost" onClick={() => setDismissed(scanJob.id)}>Dismiss</Button>
          </div>
        </div>
      </Alert>
    </div>
  );
}
