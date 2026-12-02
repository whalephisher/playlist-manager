import { useEffect, type ButtonHTMLAttributes, type ReactNode } from "react";
import { CLASS_META } from "../format";
import type { MatchClass } from "../types";

export function cx(...parts: (string | false | null | undefined)[]) {
  return parts.filter(Boolean).join(" ");
}

type Variant = "primary" | "secondary" | "ghost" | "danger";

export function Button({
  variant = "secondary",
  size = "md",
  className,
  ...props
}: ButtonHTMLAttributes<HTMLButtonElement> & { variant?: Variant; size?: "sm" | "md" }) {
  const styles: Record<Variant, string> = {
    primary: "bg-accent text-black hover:bg-accent-strong font-semibold",
    secondary: "bg-raised text-zinc-100 hover:bg-hover ring-1 ring-line",
    ghost: "text-zinc-300 hover:bg-hover hover:text-white",
    danger: "bg-rose-500 text-white hover:bg-rose-600 font-semibold",
  };
  return (
    <button
      {...props}
      className={cx(
        "inline-flex items-center justify-center gap-1.5 rounded-full transition-colors disabled:cursor-not-allowed disabled:opacity-40 whitespace-nowrap",
        size === "sm" ? "px-3 py-1 text-xs" : "px-4 py-1.5 text-sm",
        styles[variant],
        className,
      )}
    />
  );
}

export function Card({ children, className }: { children: ReactNode; className?: string }) {
  return <div className={cx("rounded-xl bg-surface ring-1 ring-line", className)}>{children}</div>;
}

const PALETTE = ["#3b82f6", "#a855f7", "#ec4899", "#f97316", "#14b8a6", "#eab308", "#6366f1", "#ef4444"];

export function Artwork({ src, label, size = 40, rounded = "rounded" }: {
  src: string | null | undefined;
  label: string;
  size?: number;
  rounded?: string;
}) {
  if (src) {
    return (
      <img
        src={src}
        alt=""
        width={size}
        height={size}
        loading="lazy"
        className={cx("shrink-0 object-cover bg-raised", rounded)}
        style={{ width: size, height: size }}
      />
    );
  }
  let h = 0;
  for (const ch of label) h = (h * 31 + ch.charCodeAt(0)) >>> 0;
  const color = PALETTE[h % PALETTE.length];
  const initials = label
    .replace(/[^\p{L}\p{N} ]/gu, "")
    .split(" ")
    .filter(Boolean)
    .slice(0, 2)
    .map((w) => w[0]?.toUpperCase())
    .join("");
  return (
    <div
      aria-hidden
      className={cx("shrink-0 grid place-items-center font-semibold text-white/90", rounded)}
      style={{
        width: size,
        height: size,
        fontSize: Math.max(10, size / 3.2),
        background: `linear-gradient(135deg, ${color}, ${color}55)`,
      }}
    >
      {initials || "♪"}
    </div>
  );
}

export function ClassBadge({ value, compact }: { value: MatchClass; compact?: boolean }) {
  const meta = CLASS_META[value];
  return (
    <span
      className={cx(
        "inline-flex items-center rounded-full ring-1 ring-inset font-medium whitespace-nowrap",
        compact ? "px-1.5 py-0 text-[10px]" : "px-2 py-0.5 text-xs",
        meta.className,
      )}
    >
      {meta.label}
    </span>
  );
}

export function Score({ value }: { value: number }) {
  const color = value >= 90 ? "text-rose-300" : value >= 75 ? "text-amber-200" : value >= 60 ? "text-sky-300" : "text-violet-300";
  return (
    <span className={cx("tabular-nums text-xs font-semibold", color)} title="Heuristic similarity score (0-100), not a probability">
      {value}
    </span>
  );
}

export function Chip({ children, tone = "zinc" }: { children: ReactNode; tone?: "zinc" | "accent" | "warn" }) {
  const tones = {
    zinc: "bg-zinc-700/40 text-zinc-300",
    accent: "bg-accent/15 text-accent",
    warn: "bg-amber-500/15 text-amber-200",
  };
  return <span className={cx("inline-flex items-center rounded px-1.5 py-px text-[10px] font-medium", tones[tone])}>{children}</span>;
}

export function Spinner({ className }: { className?: string }) {
  return (
    <span
      className={cx("inline-block h-4 w-4 animate-spin rounded-full border-2 border-zinc-600 border-t-accent", className)}
      aria-label="Loading"
    />
  );
}

export function Modal({ open, onClose, title, children, footer, wide }: {
  open: boolean;
  onClose: () => void;
  title: ReactNode;
  children: ReactNode;
  footer?: ReactNode;
  wide?: boolean;
}) {
  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open, onClose]);
  if (!open) return null;
  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 p-4" onMouseDown={onClose}>
      <div
        role="dialog"
        aria-modal
        onMouseDown={(e) => e.stopPropagation()}
        className={cx(
          "flex max-h-[90vh] w-full flex-col rounded-2xl bg-surface ring-1 ring-line shadow-2xl",
          wide ? "max-w-4xl" : "max-w-xl",
        )}
      >
        <div className="flex items-center justify-between border-b border-line px-5 py-3">
          <h2 className="text-base font-semibold">{title}</h2>
          <button onClick={onClose} className="rounded-full p-1 text-zinc-400 hover:bg-hover hover:text-white" aria-label="Close">
            <Icon name="x" />
          </button>
        </div>
        <div className="min-h-0 flex-1 overflow-y-auto px-5 py-4">{children}</div>
        {footer && <div className="flex items-center justify-end gap-2 border-t border-line px-5 py-3">{footer}</div>}
      </div>
    </div>
  );
}

export function Alert({ tone = "info", children }: { tone?: "info" | "warn" | "error" | "success"; children: ReactNode }) {
  const tones = {
    info: "bg-sky-500/10 text-sky-200 ring-sky-500/20",
    warn: "bg-amber-500/10 text-amber-100 ring-amber-500/25",
    error: "bg-rose-500/10 text-rose-200 ring-rose-500/25",
    success: "bg-emerald-500/10 text-emerald-200 ring-emerald-500/25",
  };
  return <div className={cx("rounded-lg px-3 py-2 text-sm ring-1 ring-inset", tones[tone])}>{children}</div>;
}

export function EmptyState({ title, children }: { title: string; children?: ReactNode }) {
  return (
    <div className="flex flex-col items-center justify-center rounded-xl border border-dashed border-line px-6 py-14 text-center">
      <p className="text-sm font-medium text-zinc-200">{title}</p>
      {children && <div className="mt-2 max-w-md text-sm text-muted">{children}</div>}
    </div>
  );
}

const ICONS: Record<string, string> = {
  home: "M3 10.5 12 3l9 7.5V20a1 1 0 0 1-1 1h-5v-6H9v6H4a1 1 0 0 1-1-1z",
  list: "M4 6h16M4 12h16M4 18h10",
  copy: "M9 9h10v10H9zM5 15V5h10",
  clock: "M12 7v5l3 2M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18z",
  x: "M6 6l12 12M18 6 6 18",
  chevron: "m9 6 6 6-6 6",
  search: "m21 21-4.3-4.3M10.5 18a7.5 7.5 0 1 1 0-15 7.5 7.5 0 0 1 0 15z",
  refresh: "M20 11a8 8 0 1 0-2.3 5.7M20 4v7h-7",
  external: "M14 4h6v6M20 4l-9 9M18 14v5a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1V7a1 1 0 0 1 1-1h5",
  sliders: "M4 6h10M18 6h2M4 12h4M12 12h8M4 18h12M20 18h0M14 4v4M8 10v4M16 16v4",
  check: "m5 12 5 5L20 7",
  logout: "M15 17l5-5-5-5M20 12H9M12 21H5a1 1 0 0 1-1-1V4a1 1 0 0 1 1-1h7",
  download: "M12 4v12m0 0-5-5m5 5 5-5M5 20h14",
  undo: "M9 14 4 9l5-5M4 9h11a5 5 0 0 1 0 10h-3",
  eyeoff: "M3 3l18 18M10.6 10.6a2 2 0 0 0 2.8 2.8M9.9 5.1A10 10 0 0 1 21 12a13 13 0 0 1-2.2 3M6.6 6.6A13 13 0 0 0 3 12s3.5 7 9 7a9 9 0 0 0 4.2-1",
  star: "m12 3 2.7 5.6 6.1.9-4.4 4.3 1 6.1L12 17l-5.4 2.9 1-6.1L3.2 9.5l6.1-.9z",
  trash: "M4 7h16M10 11v6M14 11v6M6 7l1 13h10l1-13M9 7V4h6v3",
  info: "M12 8h.01M11 12h1v5h1M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18z",
  grip: "M8 6h.01M8 12h.01M8 18h.01M16 6h.01M16 12h.01M16 18h.01",
  up: "m6 14 6-6 6 6",
  down: "m6 10 6 6 6-6",
};

export function Icon({ name, className }: { name: keyof typeof ICONS | string; className?: string }) {
  return (
    <svg
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth={2}
      strokeLinecap="round"
      strokeLinejoin="round"
      className={cx("h-4 w-4 shrink-0", className)}
      aria-hidden
    >
      <path d={ICONS[name] ?? ""} />
    </svg>
  );
}
