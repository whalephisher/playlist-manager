import { useState } from "react";
import { api } from "../api";
import { Alert, Button, Card, Icon } from "../components/ui";
import type { AuthStatus } from "../types";

export function Login({ auth, onLoggedIn }: { auth: AuthStatus; onLoggedIn: () => Promise<void> }) {
  const [busy, setBusy] = useState(false);
  const params = new URLSearchParams(window.location.search);
  const authError = params.get("auth_error");
  const wrongHost = window.location.hostname === "localhost";

  const demo = async () => {
    setBusy(true);
    await api.startDemo();
    window.history.replaceState(null, "", "/");
    await onLoggedIn();
  };

  return (
    <div className="grid min-h-full place-items-center p-6">
      <div className="w-full max-w-lg">
        <div className="mb-6 flex items-center gap-3">
          <div className="grid h-11 w-11 place-items-center rounded-xl bg-accent text-black">
            <Icon name="list" className="h-6 w-6" />
          </div>
          <div>
            <h1 className="text-xl font-semibold">Playlist Manager</h1>
            <p className="text-sm text-muted">Find duplicates, alternate versions and overlaps in your Spotify playlists.</p>
          </div>
        </div>
        <Card className="space-y-4 p-6">
          {authError && <Alert tone="error">Login failed: {authError}</Alert>}
          {wrongHost && (
            <Alert tone="warn">
              You opened the app on <code>localhost</code>. Spotify login only works on{" "}
              <a className="underline" href={window.location.href.replace("localhost", "127.0.0.1")}>127.0.0.1</a>.
            </Alert>
          )}
          {auth.spotify_configured ? (
            <a
              href="/api/auth/login"
              className="flex w-full items-center justify-center rounded-full bg-accent py-2.5 text-sm font-semibold text-black hover:bg-accent-strong"
            >
              Connect Spotify
            </a>
          ) : (
            <Alert tone="info">
              Spotify isn't configured yet. Add <code>SPOTIFY_CLIENT_ID</code> to <code>.env</code> and restart the
              backend. The redirect URI to register is <code>{auth.redirect_uri}</code>.
            </Alert>
          )}
          <div className="relative py-1 text-center text-xs text-muted">
            <span className="bg-surface px-2">or</span>
            <div className="absolute inset-x-0 top-1/2 -z-10 border-t border-line" />
          </div>
          <Button className="w-full py-2.5" onClick={demo} disabled={busy}>
            Try demo mode with mock playlists
          </Button>
          <p className="text-xs leading-relaxed text-muted">
            The app requests: {auth.scopes.join(", ")}. Tokens stay in the local backend and are never sent to the
            browser. Nothing is removed from a playlist without your explicit confirmation, and a backup is saved
            first.
          </p>
        </Card>
      </div>
    </div>
  );
}
