import React, { useState, useEffect, useRef } from 'react';
import { AlertTriangle, HelpCircle, X } from 'lucide-react';

export function StudioDialog({ dialog, onConfirm, onCancel }) {
  const [val, setVal] = useState('');
  const inputRef = useRef(null);

  useEffect(() => {
    if (!dialog) return;
    setVal(dialog.defaultValue || '');
    const t = setTimeout(() => {
      if (dialog.mode === 'prompt' && inputRef.current) {
        inputRef.current.focus();
        inputRef.current.select?.();
      }
    }, 20);
    return () => clearTimeout(t);
  }, [dialog]);

  useEffect(() => {
    if (!dialog) return;
    const onKey = (e) => {
      if (e.key === 'Escape') {
        e.preventDefault();
        onCancel?.();
      } else if (e.key === 'Enter' && !dialog.multiline) {
        if (dialog.mode === 'confirm' || document.activeElement === inputRef.current) {
          e.preventDefault();
          onConfirm?.(dialog.mode === 'prompt' ? val : true);
        }
      }
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [dialog, val, onConfirm, onCancel]);

  if (!dialog) return null;

  const isPrompt = dialog.mode === 'prompt';
  const isDanger = Boolean(dialog.danger);

  return (
    <div
      className="fixed inset-0 z-[9996] bg-black/75 backdrop-blur-sm flex items-center justify-center p-4"
      onClick={onCancel}
    >
      <div
        className="w-full max-w-md bg-[#12151f] border border-[#252b3d] rounded-2xl shadow-2xl shadow-black/80 p-5 space-y-4 animate-toast-in"
        onClick={e => e.stopPropagation()}
        role="dialog"
        aria-modal="true"
      >
        <div className="flex items-start gap-3">
          <div className={`w-9 h-9 rounded-xl flex items-center justify-center shrink-0 border ${
            isDanger
              ? 'bg-red-500/15 border-red-500/35 text-red-400'
              : 'bg-indigo-500/15 border-indigo-500/35 text-indigo-400'
          }`}>
            {isDanger ? <AlertTriangle className="w-4 h-4" /> : <HelpCircle className="w-4 h-4" />}
          </div>
          <div className="flex-1 min-w-0">
            <h3 className="text-sm font-bold text-white leading-snug">
              {dialog.title || (isPrompt ? 'Nhập thông tin' : 'Xác nhận thao tác')}
            </h3>
            {dialog.message && (
              <p className="text-xs text-slate-300 leading-relaxed mt-1 whitespace-pre-line break-words">
                {dialog.message}
              </p>
            )}
          </div>
          <button
            type="button"
            onClick={onCancel}
            className="w-7 h-7 -mr-1 -mt-1 rounded-lg flex items-center justify-center text-slate-400 hover:text-white hover:bg-[#252b3d] transition-colors shrink-0"
            aria-label="Đóng"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        {isPrompt && (
          dialog.multiline ? (
            <textarea
              ref={inputRef}
              rows={5}
              value={val}
              onChange={e => setVal(e.target.value)}
              placeholder={dialog.placeholder || ''}
              className="w-full bg-[#181c29] border border-[#343d56] focus:border-indigo-500 rounded-xl px-3 py-2.5 text-xs font-mono text-slate-100 placeholder-slate-500 outline-none resize-y leading-relaxed"
            />
          ) : (
            <input
              ref={inputRef}
              type="text"
              value={val}
              onChange={e => setVal(e.target.value)}
              placeholder={dialog.placeholder || ''}
              className="w-full bg-[#181c29] border border-[#343d56] focus:border-indigo-500 rounded-xl px-3 py-2 text-xs text-slate-100 placeholder-slate-500 outline-none"
            />
          )
        )}

        <div className="flex items-center justify-end gap-2 pt-1">
          <button
            type="button"
            onClick={onCancel}
            className="px-4 py-2 rounded-xl bg-[#181c29] hover:bg-[#22283a] border border-[#252b3d] text-xs font-medium text-slate-300 hover:text-white transition-colors"
          >
            {dialog.cancelLabel || 'Hủy'}
          </button>
          <button
            type="button"
            onClick={() => onConfirm?.(isPrompt ? val : true)}
            className={`px-4 py-2 rounded-xl text-xs font-bold text-white transition-colors active:scale-[0.98] ${
              isDanger
                ? 'bg-red-600 hover:bg-red-500'
                : 'bg-indigo-600 hover:bg-indigo-500'
            }`}
          >
            {dialog.confirmLabel || 'Xác nhận'}
          </button>
        </div>
      </div>
    </div>
  );
}

export default StudioDialog;

