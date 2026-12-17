import React from 'react';
import { CheckCircle2, AlertCircle, AlertTriangle, Info, X } from 'lucide-react';

const TOAST_STYLES = {
  success: {
    bar: 'bg-emerald-500',
    border: 'border-emerald-500/35',
    icon: <CheckCircle2 className="w-4 h-4 text-emerald-400 shrink-0 mt-0.5" />,
  },
  error: {
    bar: 'bg-red-500',
    border: 'border-red-500/40',
    icon: <AlertCircle className="w-4 h-4 text-red-400 shrink-0 mt-0.5" />,
  },
  warning: {
    bar: 'bg-amber-500',
    border: 'border-amber-500/40',
    icon: <AlertTriangle className="w-4 h-4 text-amber-400 shrink-0 mt-0.5" />,
  },
  info: {
    bar: 'bg-indigo-500',
    border: 'border-indigo-500/35',
    icon: <Info className="w-4 h-4 text-indigo-400 shrink-0 mt-0.5" />,
  },
};

export function ToastContainer({ toasts = [], onDismiss }) {
  if (!toasts.length) return null;
  return (
    <div
      className="fixed bottom-4 right-4 z-[9995] flex flex-col gap-2 max-w-sm w-[calc(100vw-2rem)] pointer-events-none"
      role="status"
      aria-live="polite"
    >
      {toasts.map(t => {
        const s = TOAST_STYLES[t.type] || TOAST_STYLES.info;
        return (
          <div
            key={t.id}
            className={`pointer-events-auto relative overflow-hidden bg-[#181c29] border ${s.border} rounded-xl shadow-2xl shadow-black/70 px-3.5 py-2.5 pl-4 flex items-start gap-2.5 animate-toast-in`}
          >
            <span className={`absolute left-0 top-0 bottom-0 w-1 ${s.bar}`} />
            {s.icon}
            <p className="flex-1 text-xs leading-relaxed text-slate-100 whitespace-pre-line break-words">
              {t.message}
            </p>
            <button
              type="button"
              onClick={() => onDismiss?.(t.id)}
              className="w-7 h-7 -mr-1 -mt-0.5 rounded-lg flex items-center justify-center text-slate-400 hover:text-white hover:bg-[#252b3d] transition-colors shrink-0"
              aria-label="Đóng thông báo"
            >
              <X className="w-3.5 h-3.5" />
            </button>
          </div>
        );
      })}
    </div>
  );
}

export default ToastContainer;

