import { useEffect } from 'react';
import { AlertTriangle, Inbox, Loader2, X } from 'lucide-react';

export const RISK_META = {
  healthy: {
    label: 'Low Anomaly',
    badge: 'bg-cyan-500/15 text-cyan-300 border-cyan-400/35',
    dot: 'bg-cyan-400',
    hex: '#22D3EE',
  },
  watch: {
    label: 'Watch',
    badge: 'bg-blue-500/15 text-blue-300 border-blue-400/35',
    dot: 'bg-blue-400',
    hex: '#3B82F6',
  },
  at_risk: {
    label: 'Elevated Anomaly',
    badge: 'bg-orange-500/15 text-orange-300 border-orange-400/35',
    dot: 'bg-orange-400',
    hex: '#F97316',
  },
  critical: {
    label: 'High Anomaly',
    badge: 'bg-red-500/15 text-red-300 border-red-400/40',
    dot: 'bg-red-500 animate-pulse',
    hex: '#EF4444',
  },
  unknown: {
    label: 'Unknown',
    badge: 'bg-slate-500/15 text-slate-300 border-slate-500/35',
    dot: 'bg-slate-400',
    hex: '#64748B',
  },
};

export function RiskBadge({ level }) {
  const meta =
    RISK_META[(level || 'unknown').toLowerCase()] ||
    RISK_META.unknown;

  return (
    <span
      className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-0.5 text-xs font-semibold ${meta.badge}`}
    >
      <span className={`h-1.5 w-1.5 rounded-full ${meta.dot}`} />
      {meta.label}
    </span>
  );
}

export function KpiCard({
  title,
  value,
  subtitle,
  icon: Icon,
  accent = 'purple',
  loading = false,
}) {
  const accentStyles = {
    purple:
      'from-violet-600/25 to-indigo-600/10 text-violet-300 border-violet-500/30',
    cyan:
      'from-cyan-500/20 to-blue-500/10 text-cyan-300 border-cyan-500/30',
    blue:
      'from-blue-500/20 to-indigo-500/10 text-blue-300 border-blue-500/30',
    orange:
      'from-orange-500/20 to-amber-500/10 text-orange-300 border-orange-500/30',
    red:
      'from-red-500/25 to-rose-500/10 text-red-300 border-red-500/35',
  };

  return (
    <div className="card-hover relative overflow-hidden p-5">
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0">
          <p className="text-xs font-semibold uppercase tracking-wider text-slate-400">
            {title}
          </p>

          {loading ? (
            <div className="mt-2 h-8 w-20 animate-pulse rounded-lg bg-navy-700" />
          ) : (
            <p className="tabular mt-1.5 text-3xl font-bold tracking-tight text-white">
              {value === null || value === undefined ? '—' : value}
            </p>
          )}

          {subtitle && (
            <p className="mt-1 text-xs text-slate-400">
              {subtitle}
            </p>
          )}
        </div>

        {Icon && (
          <div
            className={`flex h-11 w-11 shrink-0 items-center justify-center rounded-xl border bg-gradient-to-br ${
              accentStyles[accent] || accentStyles.purple
            }`}
          >
            <Icon className="h-5 w-5" />
          </div>
        )}
      </div>
    </div>
  );
}

export function LoadingState({
  label = 'Loading live workshop data...',
}) {
  return (
    <div className="card flex flex-col items-center justify-center gap-3 py-16 text-slate-300">
      <Loader2 className="h-7 w-7 animate-spin text-brand-fuchsia" />
      <p className="text-sm font-medium">{label}</p>
    </div>
  );
}

export function ErrorBanner({ message, onRetry }) {
  if (!message) return null;

  return (
    <div
      role="alert"
      className="flex items-start justify-between gap-4 rounded-xl border border-red-500/40 bg-red-500/10 px-4 py-3 text-sm text-red-200"
    >
      <div className="flex items-start gap-2.5">
        <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-red-400" />
        <span>{message}</span>
      </div>

      {onRetry && (
        <button
          onClick={onRetry}
          className="shrink-0 rounded-lg border border-red-400/40 px-2.5 py-1 text-xs font-semibold hover:bg-red-500/20"
        >
          Retry
        </button>
      )}
    </div>
  );
}

export function EmptyState({ title, description, action }) {
  return (
    <div className="card flex flex-col items-center justify-center gap-3 px-6 py-14 text-center">
      <div className="flex h-12 w-12 items-center justify-center rounded-2xl border border-navy-700 bg-navy-800 text-slate-400">
        <Inbox className="h-6 w-6" />
      </div>

      <h3 className="text-base font-semibold text-white">
        {title}
      </h3>

      <p className="max-w-md text-sm text-slate-400">
        {description}
      </p>

      {action && <div className="mt-2">{action}</div>}
    </div>
  );
}

export function Modal({
  open,
  onClose,
  title,
  children,
  maxWidth = 'max-w-xl',
}) {
  useEffect(() => {
    if (!open) return;

    const onKey = (e) => {
      if (e.key === 'Escape') onClose?.();
    };

    window.addEventListener('keydown', onKey);

    return () => window.removeEventListener('keydown', onKey);
  }, [open, onClose]);

  if (!open) return null;

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/75 p-4 backdrop-blur-sm"
      role="dialog"
      aria-modal="true"
      aria-label={title}
      onClick={(e) => {
        if (e.target === e.currentTarget) onClose?.();
      }}
    >
      <div
        className={`card w-full ${maxWidth} max-h-[90vh] overflow-y-auto border-navy-600/80 bg-navy-850 p-6 shadow-2xl`}
      >
        <div className="mb-4 flex items-center justify-between gap-4 border-b border-navy-700/80 pb-3">
          <h3 className="text-lg font-bold text-white">
            {title}
          </h3>

          <button
            onClick={onClose}
            aria-label="Close dialog"
            className="rounded-lg p-1.5 text-slate-400 transition hover:bg-navy-700 hover:text-white"
          >
            <X className="h-5 w-5" />
          </button>
        </div>

        {children}
      </div>
    </div>
  );
}

export function formatNullable(val, suffix = '') {
  if (val === null || val === undefined || val === '') {
    return 'N/A';
  }

  return `${val}${suffix}`;
}