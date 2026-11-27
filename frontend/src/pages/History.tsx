import { useEffect, useState } from "react";
import { api } from "../api";
import { Alert, Button, Card, Chip, EmptyState, Icon, Modal, Spinner, cx } from "../components/ui";
import { formatDate, formatTimestamp } from "../format";
import { useApp } from "../state";
import type { Backup, Change, RestorePreview } from "../types";

export function History() {
  const { dataVersion, bumpData, setError } = useApp();
  const [changes, setChanges] = useState<Change[] | null>(null);
  const [backups, setBackups] = useState<Backup[] | null>(null);
  const [limitations, setLimitations] = useState<string[]>([]);
  const [tab, setTab] = useState<"history" | "backups">("history");
  const [open, setOpen] = useState<Set<string>>(new Set());
  const [restore, setRestore] = useState<{ backup: Backup; mode: "removed" | "full" } | null>(null);

  useEffect(() => {
    Promise.all([api.history(), api.backups()])
      .then(([h, b]) => {
        setChanges(h.changes);
        setBackups(b.backups);
        setLimitations(b.limitations);
      })
      .catch((e) => setError((e as Error).message));
  }, [dataVersion, setError]);

  const removalBackups = new Set((changes ?? []).filter((c) => c.kind === "cleanup").map((c) => c.backup_id));

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="text-2xl font-semibold">History & backups</h1>
          <p className="text-sm text-muted">Every change is recorded locally. A full backup is taken before each modification.</p>
        </div>
        <a href="/api/history/export.csv" className="inline-flex items-center gap-1.5 rounded-full bg-raised px-4 py-1.5 text-sm ring-1 ring-line hover:bg-hover">
          <Icon name="download" /> Export removal history (CSV)
        </a>
      </div>

      <div className="flex gap-1 border-b border-line">
        {(["history", "backups"] as const).map((t) => (
          <button key={t} onClick={() => setTab(t)}
            className={cx("-mb-px border-b-2 px-4 py-2 text-sm", tab === t ? "border-accent text-white" : "border-transparent text-muted hover:text-white")}>
            {t === "history" ? `Change history (${changes?.length ?? 0})` : `Backups (${backups?.length ?? 0})`}
          </button>
        ))}
      </div>

      {!changes || !backups ? (
        <div className="py-10 text-center"><Spinner /></div>
      ) : tab === "history" ? (
        changes.length === 0 ? (
          <EmptyState title="No changes yet">Removals and restores you make will be listed here.</EmptyState>
        ) : (
          <div className="space-y-2">
            {changes.map((c) => {
              const items = c.details.removed ?? c.details.restored ?? [];
              const isOpen = open.has(c.id);
              return (
                <Card key={c.id}>
                  <button className="flex w-full items-center gap-3 px-4 py-3 text-left"
                    onClick={() => setOpen((p) => { const n = new Set(p); if (n.has(c.id)) n.delete(c.id); else n.add(c.id); return n; })}>
                    <Icon name="chevron" className={cx("text-muted transition-transform", isOpen && "rotate-90")} />
                    <div className="min-w-0 flex-1">
                      <div className="flex items-center gap-2 text-sm font-medium">
                        {c.kind === "cleanup" ? "Removed tracks" : "Restore"} · {c.playlist_name}
                        <Chip tone={c.status === "success" ? "accent" : "warn"}>{c.status}</Chip>
                      </div>
                      <div className="text-xs text-muted">{formatTimestamp(c.created_at)} · {c.summary}</div>
                    </div>
                  </button>
                  {isOpen && (
                    <div className="border-t border-line px-4 py-3">
                      {c.details.error && <div className="mb-2"><Alert tone="error">{c.details.error}</Alert></div>}
                      <ul className="divide-y divide-line/60 text-sm">
                        {items.map((i, idx) => (
                          <li key={`${i.position}-${idx}`} className="flex items-center gap-3 py-1.5">
                            <span className="w-10 text-right text-xs tabular-nums text-muted">#{i.position + 1}</span>
                            <div className="min-w-0 flex-1">
                              <div className="truncate">{i.name}</div>
                              <div className="truncate text-xs text-muted">{i.artists.join(", ")} · {i.album ?? "–"} · originally added {formatDate(i.added_at)}</div>
                            </div>
                            <code className="hidden text-[10px] text-muted lg:block">{i.uri}</code>
                          </li>
                        ))}
                      </ul>
                    </div>
                  )}
                </Card>
              );
            })}
          </div>
        )
      ) : (
        <>
          {limitations.map((l) => <Alert key={l} tone="info">{l} Restored tracks get a new "date added".</Alert>)}
          {backups.length === 0 ? (
            <EmptyState title="No backups yet">A backup is created automatically before any playlist is modified.</EmptyState>
          ) : (
            <Card className="divide-y divide-line">
              {backups.map((b) => (
                <div key={b.id} className="flex flex-wrap items-center gap-3 px-4 py-3">
                  <div className="min-w-0 flex-1">
                    <div className="text-sm font-medium">{b.playlist_name}</div>
                    <div className="text-xs text-muted">{formatTimestamp(b.created_at)} · {b.reason} · {b.item_count} tracks</div>
                  </div>
                  <div className="flex flex-wrap gap-2">
                    <a className="rounded-full px-3 py-1 text-xs text-zinc-300 hover:bg-hover" href={`/api/backups/${b.id}/export?format=json`}>JSON</a>
                    <a className="rounded-full px-3 py-1 text-xs text-zinc-300 hover:bg-hover" href={`/api/backups/${b.id}/export?format=csv`}>CSV</a>
                    {removalBackups.has(b.id) && (
                      <Button size="sm" onClick={() => setRestore({ backup: b, mode: "removed" })}>Re-add removed tracks</Button>
                    )}
                    <Button size="sm" variant="ghost" onClick={() => setRestore({ backup: b, mode: "full" })}>Full restore</Button>
                  </div>
                </div>
              ))}
            </Card>
          )}
        </>
      )}

      {restore && (
        <RestoreModal backup={restore.backup} mode={restore.mode} onClose={() => { setRestore(null); bumpData(); }} />
      )}
    </div>
  );
}

function RestoreModal({ backup, mode, onClose }: { backup: Backup; mode: "removed" | "full"; onClose: () => void }) {
  const [preview, setPreview] = useState<RestorePreview | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [confirmed, setConfirmed] = useState(false);
  const [busy, setBusy] = useState(false);
  const [done, setDone] = useState<{ status: string; summary: string } | null>(null);

  useEffect(() => {
    api.restorePreview(backup.id, mode).then(setPreview).catch((e) => setError((e as Error).message));
  }, [backup.id, mode]);

  const run = async () => {
    setBusy(true);
    try {
      setDone(await api.restore(backup.id, mode));
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <Modal
      open
      onClose={busy ? () => undefined : onClose}
      title={mode === "full" ? `Full restore: ${backup.playlist_name}` : `Re-add removed tracks: ${backup.playlist_name}`}
      footer={done ? <Button variant="primary" onClick={onClose}>Done</Button> : (
        <>
          <Button variant="ghost" onClick={onClose}>Cancel</Button>
          <Button variant={mode === "full" ? "danger" : "primary"} disabled={!preview || !confirmed || busy || preview.tracks.length === 0} onClick={run}>
            {busy && <Spinner />} {mode === "full" ? "Replace playlist contents" : `Re-add ${preview?.tracks.length ?? ""} tracks`}
          </Button>
        </>
      )}
    >
      {error && <Alert tone="error">{error}</Alert>}
      {done ? (
        <Alert tone={done.status === "success" ? "success" : "error"}>{done.summary}</Alert>
      ) : !preview ? (
        !error && <div className="py-6 text-center"><Spinner /></div>
      ) : (
        <div className="space-y-3 text-sm">
          <p className="text-zinc-300">{preview.description}</p>
          <div className="text-xs tabular-nums text-muted">{preview.current_count} → {preview.result_count} tracks</div>
          {preview.warnings.map((w) => <Alert key={w} tone="warn">{w}</Alert>)}
          <ul className="max-h-60 divide-y divide-line/60 overflow-y-auto rounded-lg ring-1 ring-line">
            {preview.tracks.map((t, i) => (
              <li key={`${t.position}-${i}`} className="flex gap-3 px-3 py-1.5">
                <span className="w-10 text-right text-xs tabular-nums text-muted">#{t.position + 1}</span>
                <span className="truncate">{t.name} <span className="text-muted">· {t.artists.join(", ")}</span></span>
              </li>
            ))}
          </ul>
          <label className="flex items-start gap-2 rounded-lg bg-raised px-3 py-2">
            <input type="checkbox" className="mt-0.5" checked={confirmed} onChange={(e) => setConfirmed(e.target.checked)} />
            <span>I understand this modifies the playlist on Spotify.</span>
          </label>
        </div>
      )}
    </Modal>
  );
}
