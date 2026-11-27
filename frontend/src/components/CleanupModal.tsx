import { useEffect, useState } from "react";
import { api } from "../api";
import { formatDate } from "../format";
import type { CleanupPreview, CleanupResult, Removal } from "../types";
import { Alert, Button, Chip, Modal, Spinner } from "./ui";

const KIND_LABEL = {
  only_occurrence: "Only copy",
  one_of_repeated: "One copy of a repeated track",
  all_occurrences: "Every copy",
};

export function CleanupModal({ open, removals, onClose, onApplied }: {
  open: boolean;
  removals: Removal[];
  onClose: () => void;
  onApplied: (result: CleanupResult) => void;
}) {
  const [preview, setPreview] = useState<CleanupPreview | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [confirmed, setConfirmed] = useState(false);
  const [applying, setApplying] = useState(false);
  const [result, setResult] = useState<CleanupResult | null>(null);

  useEffect(() => {
    if (!open) return;
    setPreview(null);
    setResult(null);
    setError(null);
    setConfirmed(false);
    api.previewCleanup(removals).then(setPreview).catch((e) => setError((e as Error).message));
  }, [open, removals]);

  const apply = async () => {
    if (!preview) return;
    setApplying(true);
    try {
      const r = await api.applyCleanup(preview.plan_id);
      setResult(r);
      onApplied(r);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setApplying(false);
    }
  };

  const footer = result ? (
    <Button variant="primary" onClick={onClose}>Done</Button>
  ) : (
    <>
      <Button variant="ghost" onClick={onClose}>Cancel</Button>
      <Button variant="danger" disabled={!preview || !confirmed || applying || preview.total_removals === 0} onClick={apply}>
        {applying ? <Spinner /> : null} Remove {preview?.total_removals ?? ""} track{preview?.total_removals === 1 ? "" : "s"}
      </Button>
    </>
  );

  return (
    <Modal open={open} onClose={applying ? () => undefined : onClose} title={result ? "Cleanup results" : "Review changes"} footer={footer} wide>
      {error && <div className="mb-3"><Alert tone="error">{error}</Alert></div>}
      {result ? (
        <div className="space-y-2">
          {result.results.map((r) => (
            <Alert key={r.playlist_id} tone={r.status === "success" ? "success" : r.status === "skipped" ? "info" : "error"}>
              <div className="font-medium">{r.playlist_name}: {r.status}</div>
              <div className="text-xs opacity-90">{r.message}</div>
              {r.backup_id && <div className="text-xs opacity-75">A backup was saved; you can restore it from History & backups.</div>}
            </Alert>
          ))}
        </div>
      ) : !preview ? (
        !error && (
          <div className="flex items-center gap-3 py-8 text-sm text-muted">
            <Spinner /> Rechecking the selected playlists against Spotify…
          </div>
        )
      ) : (
        <div className="space-y-5">
          <p className="text-sm text-zinc-300">
            The playlists below were just re-read from Spotify. Nothing changes until you confirm. Each playlist is
            backed up locally right before it is modified.
          </p>
          {preview.playlists.map((p) => (
            <div key={p.playlist_id} className="rounded-lg ring-1 ring-line">
              <div className="flex items-center justify-between border-b border-line px-4 py-2">
                <div className="font-medium">{p.playlist_name}</div>
                {p.before_count !== undefined && (
                  <div className="text-xs tabular-nums text-muted">{p.before_count} → {p.after_count} tracks</div>
                )}
              </div>
              <div className="space-y-2 px-4 py-3">
                {p.errors.map((e) => <Alert key={e} tone="error">{e}</Alert>)}
                {p.warnings.map((w) => <Alert key={w} tone="warn">{w}</Alert>)}
                <ul className="divide-y divide-line/60">
                  {p.removals.map((r) => (
                    <li key={r.position} className="flex items-center gap-3 py-1.5 text-sm">
                      <span className="w-10 text-right text-xs tabular-nums text-muted">#{r.position + 1}</span>
                      <div className="min-w-0 flex-1">
                        <div className="truncate">{r.name}</div>
                        <div className="truncate text-xs text-muted">{r.artists.join(", ")} · {r.album ?? "–"} · added {formatDate(r.added_at)}</div>
                      </div>
                      <Chip tone={r.kind === "one_of_repeated" ? "warn" : "zinc"}>
                        {KIND_LABEL[r.kind]}
                        {r.occurrences_in_playlist > 1 && ` (${r.occurrences_removed} of ${r.occurrences_in_playlist})`}
                      </Chip>
                    </li>
                  ))}
                </ul>
              </div>
            </div>
          ))}
          <label className="flex items-start gap-2 rounded-lg bg-raised px-4 py-3 text-sm">
            <input type="checkbox" className="mt-0.5" checked={confirmed} onChange={(e) => setConfirmed(e.target.checked)} />
            <span>
              I've reviewed these {preview.total_removals} removals and want to apply them to Spotify.
              {preview.has_errors && " Playlists with errors above will be skipped."}
            </span>
          </label>
        </div>
      )}
    </Modal>
  );
}
