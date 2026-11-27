import { useCallback, useEffect, useState } from "react";
import { api, onUnauthorized } from "./api";
import { ScanProgress } from "./components/ScanProgress";
import { Alert, Artwork, Button, Icon, Spinner, cx } from "./components/ui";
import { Dashboard } from "./pages/Dashboard";
import { History } from "./pages/History";
import { Login } from "./pages/Login";
import { Playlists } from "./pages/Playlists";
import { Review } from "./pages/Review";
import { AppProvider, useApp, type Page } from "./state";
import type { AuthStatus } from "./types";

export default function App() {
  const [auth, setAuth] = useState<AuthStatus | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);

  const refreshAuth = useCallback(async () => {
    try {
      setAuth(await api.authStatus());
      setLoadError(null);
    } catch (e) {
      setLoadError((e as Error).message);
    }
  }, []);

  useEffect(() => {
    refreshAuth();
    return onUnauthorized(() => refreshAuth());
  }, [refreshAuth]);

  if (loadError) {
    return (
      <div className="grid h-full place-items-center p-6">
        <Alert tone="error">
          Can't reach the backend ({loadError}). Make sure it is running on http://127.0.0.1:8000.
        </Alert>
      </div>
    );
  }
  if (!auth) {
    return (
      <div className="grid h-full place-items-center">
        <Spinner />
      </div>
    );
  }
  if (!auth.authenticated) return <Login auth={auth} onLoggedIn={refreshAuth} />;
  return (
    <AppProvider auth={auth} refreshAuth={refreshAuth}>
      <Shell />
    </AppProvider>
  );
}

const NAV: { page: Page; label: string; icon: string }[] = [
  { page: "dashboard", label: "Dashboard", icon: "home" },
  { page: "playlists", label: "Playlists", icon: "list" },
  { page: "review", label: "Review duplicates", icon: "copy" },
  { page: "history", label: "History & backups", icon: "clock" },
];

function Shell() {
  const { auth, page, navigate, isDemo, selection, error, setError, refreshAuth } = useApp();
  const [loggingOut, setLoggingOut] = useState(false);

  const logout = async () => {
    setLoggingOut(true);
    await api.logout().catch(() => undefined);
    await refreshAuth();
  };

  return (
    <div className="flex h-full flex-col md:flex-row">
      <aside className="flex shrink-0 flex-col border-b border-line bg-surface md:w-60 md:border-b-0 md:border-r">
        <div className="flex items-center gap-2 px-5 py-4">
          <div className="grid h-8 w-8 place-items-center rounded-lg bg-accent text-black">
            <Icon name="list" />
          </div>
          <div>
            <div className="text-sm font-semibold leading-tight">Playlist Manager</div>
            <div className="text-[11px] text-muted">Duplicate finder</div>
          </div>
        </div>
        <nav className="flex gap-1 overflow-x-auto px-3 pb-3 md:flex-col md:pb-0">
          {NAV.map((n) => (
            <button
              key={n.page}
              onClick={() => navigate(n.page)}
              className={cx(
                "flex items-center gap-3 rounded-lg px-3 py-2 text-sm whitespace-nowrap transition-colors",
                page === n.page ? "bg-raised text-white" : "text-zinc-400 hover:bg-hover hover:text-white",
              )}
            >
              <Icon name={n.icon} />
              <span className="flex-1 text-left">{n.label}</span>
              {n.page === "review" && selection.size > 0 && (
                <span className="rounded-full bg-rose-500 px-1.5 text-[10px] font-semibold text-white">{selection.size}</span>
              )}
            </button>
          ))}
        </nav>
        <div className="mt-auto hidden border-t border-line p-4 md:block">
          <div className="flex items-center gap-3">
            <Artwork src={auth.user?.image_url} label={auth.user?.display_name ?? "?"} size={32} rounded="rounded-full" />
            <div className="min-w-0 flex-1">
              <div className="truncate text-sm font-medium">{auth.user?.display_name}</div>
              <div className="text-[11px] text-muted">{isDemo ? "Demo mode (mock data)" : "Spotify account"}</div>
            </div>
          </div>
          <Button variant="ghost" size="sm" className="mt-3 w-full" onClick={logout} disabled={loggingOut}>
            <Icon name="logout" /> {isDemo ? "Exit demo" : "Log out"}
          </Button>
        </div>
      </aside>

      <main className="min-w-0 flex-1 overflow-y-auto">
        {isDemo && (
          <div className="border-b border-amber-500/20 bg-amber-500/10 px-6 py-1.5 text-xs text-amber-100">
            Demo mode: you're working with mock playlists. Changes only affect the local simulation, not Spotify.
          </div>
        )}
        <div className="mx-auto max-w-7xl px-4 py-6 md:px-8">
          {error && (
            <div className="mb-4">
              <Alert tone="error">
                <div className="flex items-start justify-between gap-4">
                  <span>{error}</span>
                  <button className="text-xs underline" onClick={() => setError(null)}>Dismiss</button>
                </div>
              </Alert>
            </div>
          )}
          <ScanProgress />
          {page === "dashboard" && <Dashboard />}
          {page === "playlists" && <Playlists />}
          {page === "review" && <Review />}
          {page === "history" && <History />}
        </div>
        <div className="border-t border-line px-6 py-3 text-xs text-muted md:hidden">
          <button onClick={logout} className="underline">{isDemo ? "Exit demo" : "Log out"}</button>
        </div>
      </main>
    </div>
  );
}
