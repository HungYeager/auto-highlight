import { useState, useRef, useCallback, useEffect } from 'react';

export function useToastDialog() {
  const [toasts, setToasts] = useState([]);
  const [dialogState, setDialogState] = useState(null);
  const dialogResolverRef = useRef(null);
  const toastTimersRef = useRef(new Map());

  const dismissToast = useCallback((id) => {
    const t = toastTimersRef.current.get(id);
    if (t) {
      clearTimeout(t);
      toastTimersRef.current.delete(id);
    }
    setToasts((prev) => prev.filter((x) => x.id !== id));
  }, []);

  const notify = useCallback((message, forcedType) => {
    const text = String(message ?? '').trim();
    if (!text) return;
    let type = forcedType;
    if (!type) {
      const lower = text.toLowerCase();
      if (text.includes('❌') || lower.includes('lỗi') || lower.includes('thất bại') || lower.includes('failed') || lower.includes('error')) {
        type = 'error';
      } else if (text.includes('⚠️') || text.includes('⏹') || text.includes('📶') || lower.includes('chưa ') || lower.includes('dừng') || lower.includes('trống') || lower.includes('không tìm thấy')) {
        type = 'warning';
      } else if (text.includes('✅') || text.includes('⚡') || text.includes('🎉') || text.includes('🚀') || lower.includes('thành công') || lower.includes('đã ')) {
        type = 'success';
      } else {
        type = 'info';
      }
    }
    const id = `${Date.now()}_${Math.random().toString(36).slice(2, 7)}`;
    setToasts((prev) => [...prev.slice(-4), { id, type, message: text }]);
    const duration = type === 'error' ? 7500 : type === 'warning' ? 5500 : 4200;
    const timer = setTimeout(() => dismissToast(id), duration);
    toastTimersRef.current.set(id, timer);
  }, [dismissToast]);

  useEffect(() => () => {
    toastTimersRef.current.forEach((t) => clearTimeout(t));
    toastTimersRef.current.clear();
  }, []);

  const handleDialogConfirm = useCallback((value) => {
    const pending = dialogResolverRef.current;
    dialogResolverRef.current = null;
    setDialogState(null);
    if (pending) pending.resolve(pending.isPrompt ? value : true);
  }, []);

  const handleDialogCancel = useCallback(() => {
    const pending = dialogResolverRef.current;
    dialogResolverRef.current = null;
    setDialogState(null);
    if (pending) pending.resolve(pending.cancelValue);
  }, []);

  const openDialog = useCallback((config, cancelValue) => {
    if (dialogResolverRef.current) {
      dialogResolverRef.current.resolve(dialogResolverRef.current.cancelValue);
      dialogResolverRef.current = null;
    }
    return new Promise((resolve) => {
      dialogResolverRef.current = { resolve, cancelValue, isPrompt: config.mode === 'prompt' };
      setDialogState(config);
    });
  }, []);

  const openConfirm = useCallback(({ title = 'Xác nhận thao tác', message = '', confirmLabel = 'Xác nhận', cancelLabel = 'Hủy', danger = false }) => (
    openDialog({ mode: 'confirm', title, message, confirmLabel, cancelLabel, danger }, false)
  ), [openDialog]);

  const openPrompt = useCallback(({ title = 'Nhập thông tin', message = '', defaultValue = '', placeholder = '', confirmLabel = 'Xác nhận', cancelLabel = 'Hủy', multiline = false }) => (
    openDialog({ mode: 'prompt', title, message, defaultValue, placeholder, confirmLabel, cancelLabel, multiline }, null)
  ), [openDialog]);

  return {
    toasts,
    dismissToast,
    notify,
    dialogState,
    handleDialogConfirm,
    handleDialogCancel,
    openConfirm,
    openPrompt,
  };
}

