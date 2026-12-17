import React from 'react';
import { Calendar, Eye, Hash, RotateCcw } from 'lucide-react';
import { buildDongFilename, resolveDongParts, sanitizePrefix } from '../utils/namingFormat';

/**
 * Shared filename-naming configuration control used in both YouTubeModal and Tab 2 InspectorSidebar.
 * Keeps `dong_prefix` cleanly separated from legacy `youtube_code_prefix` (`ytCodePrefix`).
 */
export default function NamingModeControl({
  config,
  updateCfg,
  ytCodePrefix,
  handleUpdatePrefix,
  onSwitchNamingMode,
  variant = 'sidebar',
  sampleTitle = 'TieuDe',
}) {
  const namingMode = config?.naming_mode === 'dong' ? 'dong' : 'default';
  const isDong = namingMode === 'dong';

  const now = new Date();
  const todayDD = String(now.getDate()).padStart(2, '0');
  const todayMM = String(now.getMonth() + 1).padStart(2, '0');

  const rawDay = config?.dong_day ?? '';
  const rawMonth = config?.dong_month ?? '';
  const dongStart = Math.max(1, parseInt(config?.dong_start_index ?? 1, 10) || 1);
  const dongSub = config?.dong_sub_code ?? '01';

  const dongPrefixVal =
    config?.dong_prefix !== undefined && config?.dong_prefix !== null
      ? String(config.dong_prefix)
      : 'Đ';

  const cleanSample =
    String(sampleTitle || '')
      .trim()
      .replace(/[<>:"/\\|?*\x00-\x1f]/g, '_')
      .slice(0, 45)
      .replace(/^[_\s]+|[_\s]+$/g, '') || 'TieuDe';

  const effDefaultPrefix = sanitizePrefix(ytCodePrefix, 'COP');
  const previewName = isDong
    ? buildDongFilename({ ...config, dong_prefix: dongPrefixVal }, dongStart, cleanSample, now)
    : `${effDefaultPrefix}${todayDD}${todayMM}0101_${cleanSample}.mp4`;

  // Must stay above activeSanitizedPrefix: reading it earlier throws (TDZ) and blanks the whole app in Đông mode.
  const resolved = isDong ? resolveDongParts({ ...config, dong_prefix: dongPrefixVal }, dongStart, now) : null;
  const activePrefixRaw = isDong ? dongPrefixVal : String(ytCodePrefix || '');
  const activeSanitizedPrefix = isDong ? resolved?.prefix : effDefaultPrefix;
  const hasDigitsInActivePrefix = /\d{2,}/.test(activePrefixRaw);

  const switchMode = (nextMode) => {
    if (onSwitchNamingMode) {
      onSwitchNamingMode(nextMode);
    } else {
      updateCfg?.({ naming_mode: nextMode });
    }
  };

  const handleDongPrefixChange = (raw) => {
    const clean = String(raw || '')
      .replace(/[<>:"/\\|?*\x00-\x1f\s]/g, '')
      .toLocaleUpperCase('vi-VN')
      .slice(0, 12);
    updateCfg?.({ dong_prefix: clean });
  };

  const stripDigitsFromActivePrefix = () => {
    if (isDong) {
      const lettersOnly = dongPrefixVal.replace(/\d+/g, '').trim() || 'Đ';
      updateCfg?.({ dong_prefix: lettersOnly });
    } else {
      const lettersOnly = String(ytCodePrefix || '').replace(/\d+/g, '').trim() || 'COP';
      handleUpdatePrefix?.(lettersOnly);
    }
  };

  const handleDigitInput = (field, maxVal, raw) => {
    const digits = (raw || '').replace(/\D/g, '').slice(0, 2);
    if (!digits) {
      updateCfg?.({ [field]: '' });
      return;
    }
    const clamped =
      digits.length === 2
        ? String(Math.min(maxVal, Math.max(1, parseInt(digits, 10) || 1))).padStart(2, '0')
        : digits;
    updateCfg?.({ [field]: clamped });
  };

  const handleStartInput = (raw) => {
    const digits = (raw || '').replace(/\D/g, '').slice(0, 4);
    const num = Math.max(1, parseInt(digits || '1', 10) || 1);
    updateCfg?.({ dong_start_index: num });
  };

  const handleSubInput = (raw) => {
    const clean = (raw || '').replace(/[<>:"/\\|?*\x00-\x1f_\s]/g, '').slice(0, 10);
    updateCfg?.({ dong_sub_code: clean });
  };

  const isAutoToday = !rawDay && !rawMonth;

  if (variant === 'modal') {
    return (
      <div className="flex flex-col gap-1.5 bg-black/45 border border-gray-700/80 px-2.5 py-2 rounded-xl">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-1.5">
            <span className="text-[11px] text-gray-300 font-medium">Chế độ mã:</span>
            <div className="inline-flex bg-black/60 border border-gray-700 rounded-lg p-0.5">
              <button
                type="button"
                data-testid="naming-mode-default"
                onClick={() => switchMode('default')}
                className={`px-2 py-0.5 rounded-md text-[11px] font-semibold transition ${
                  !isDong ? 'bg-indigo-600 text-white' : 'text-gray-400 hover:text-white'
                }`}
              >
                Mặc định
              </button>
              <button
                type="button"
                data-testid="naming-mode-dong"
                onClick={() => switchMode('dong')}
                className={`px-2 py-0.5 rounded-md text-[11px] font-semibold transition ${
                  isDong ? 'bg-amber-600 text-white' : 'text-gray-400 hover:text-white'
                }`}
              >
                Đông
              </button>
            </div>
          </div>

          <div className="flex items-center gap-1.5 min-w-0">
            <span className="text-[10px] text-gray-400">{isDong ? 'Chữ tiền tố:' : 'Tiền tố:'}</span>
            <input
              type="text"
              data-testid="naming-prefix-input"
              value={isDong ? dongPrefixVal : ytCodePrefix}
              onChange={(e) => (isDong ? handleDongPrefixChange(e.target.value) : handleUpdatePrefix(e.target.value))}
              placeholder={isDong ? 'Đ' : 'COP'}
              maxLength={12}
              className="w-16 bg-black/60 border border-gray-600 rounded px-1.5 py-0.5 text-center font-mono font-bold text-indigo-300 text-[11px] focus:outline-none focus:border-indigo-400 transition"
              title={
                isDong
                  ? 'Chỉ nhập chữ (VD: Đ) — không cần gõ ngày/tháng vào ô này'
                  : 'Cho phép gõ chữ có dấu (VD: Đ, COP, CAM...)'
              }
            />
            <span
              data-testid="naming-preview"
              className="text-[10px] font-mono px-2 py-0.5 rounded bg-indigo-950/60 border border-indigo-700/40 text-indigo-200 truncate max-w-[230px]"
              title={`Xem trước tên file xuất: ${previewName}`}
            >
              {previewName}
            </span>
          </div>
        </div>

        {hasDigitsInActivePrefix && (
          <div className="flex items-center justify-between gap-2 text-[10px] text-amber-300 bg-amber-950/40 border border-amber-500/30 rounded px-2 py-0.5">
            <span>Ngày/tháng đã có tự động — chỉ cần nhập chữ tiền tố (tự lọc thành "{activeSanitizedPrefix}").</span>
            <button
              type="button"
              onClick={stripDigitsFromActivePrefix}
              className="underline font-semibold hover:text-amber-200 shrink-0"
            >
              Bỏ số thừa
            </button>
          </div>
        )}

        {isDong && (
          <div className="flex flex-wrap items-center gap-2 pt-1.5 border-t border-gray-800 text-[11px]">
            <label className="flex items-center gap-1 text-gray-400">
              <span>Ngày</span>
              <input
                type="text"
                data-testid="dong-day-input"
                value={rawDay}
                onChange={(e) => handleDigitInput('dong_day', 31, e.target.value)}
                placeholder={todayDD}
                maxLength={2}
                className="w-10 bg-black/60 border border-gray-600 rounded px-1 py-0.5 text-center font-mono text-amber-300 font-semibold focus:outline-none focus:border-amber-400"
              />
            </label>
            <label className="flex items-center gap-1 text-gray-400">
              <span>Tháng</span>
              <input
                type="text"
                data-testid="dong-month-input"
                value={rawMonth}
                onChange={(e) => handleDigitInput('dong_month', 12, e.target.value)}
                placeholder={todayMM}
                maxLength={2}
                className="w-10 bg-black/60 border border-gray-600 rounded px-1 py-0.5 text-center font-mono text-amber-300 font-semibold focus:outline-none focus:border-amber-400"
              />
            </label>
            <button
              type="button"
              onClick={() => updateCfg?.({ dong_day: '', dong_month: '' })}
              className={`px-1.5 py-0.5 rounded border text-[10px] flex items-center gap-1 transition ${
                isAutoToday
                  ? 'bg-emerald-950/50 border-emerald-600/50 text-emerald-300'
                  : 'bg-black/50 border-gray-600 text-gray-300 hover:border-amber-400'
              }`}
              title="Tự động lấy ngày/tháng hôm nay"
            >
              <Calendar className="w-2.5 h-2.5" />
              <span>Hôm nay</span>
            </button>
            <label className="flex items-center gap-1 text-gray-400">
              <span>STT đầu</span>
              <input
                type="number"
                min={1}
                data-testid="dong-start-input"
                value={dongStart}
                onChange={(e) => handleStartInput(e.target.value)}
                className="w-14 bg-black/60 border border-gray-600 rounded px-1 py-0.5 text-center font-mono text-cyan-300 font-semibold focus:outline-none focus:border-cyan-400"
              />
            </label>
            <label className="flex items-center gap-1 text-gray-400">
              <span>Mã phụ</span>
              <input
                type="text"
                data-testid="dong-sub-input"
                value={dongSub}
                onChange={(e) => handleSubInput(e.target.value)}
                placeholder="01"
                maxLength={10}
                className="w-12 bg-black/60 border border-gray-600 rounded px-1 py-0.5 text-center font-mono text-pink-300 font-semibold focus:outline-none focus:border-pink-400"
              />
            </label>
          </div>
        )}
      </div>
    );
  }

  return (
    <div className="pt-2 border-t border-[#252b3d] space-y-2.5">
      <div className="flex items-center justify-between gap-2">
        <span className="text-xs font-medium text-slate-300">Chế độ đặt tên file</span>
        <div className="inline-flex bg-[#0e1017] border border-[#252b3d] rounded-lg p-0.5">
          <button
            type="button"
            data-testid="naming-mode-default"
            onClick={() => switchMode('default')}
            className={`px-2.5 py-1 rounded-md text-[11px] font-semibold transition-colors ${
              !isDong ? 'bg-indigo-600 text-white' : 'text-slate-400 hover:text-white'
            }`}
          >
            Mặc định
          </button>
          <button
            type="button"
            data-testid="naming-mode-dong"
            onClick={() => switchMode('dong')}
            className={`px-2.5 py-1 rounded-md text-[11px] font-semibold transition-colors ${
              isDong ? 'bg-amber-600 text-white' : 'text-slate-400 hover:text-white'
            }`}
          >
            Đông
          </button>
        </div>
      </div>

      <div className="flex items-center justify-between gap-2">
        <span className="text-xs text-slate-300">{isDong ? 'Chữ tiền tố (Đ)' : 'Tiền tố mã'}</span>
        <input
          type="text"
          data-testid="naming-prefix-input"
          value={isDong ? dongPrefixVal : ytCodePrefix}
          onChange={(e) => (isDong ? handleDongPrefixChange(e.target.value) : handleUpdatePrefix(e.target.value))}
          placeholder={isDong ? 'Đ' : 'COP'}
          maxLength={12}
          className="w-24 bg-[#181c29] border border-[#252b3d] rounded-lg px-2 py-1 text-center font-mono font-bold text-indigo-300 text-xs focus:outline-none focus:border-indigo-500"
          title={
            isDong
              ? 'Chỉ nhập chữ (VD: Đ). Ngày và tháng nhập ở các ô bên dưới.'
              : 'Hỗ trợ chữ tiếng Việt có dấu (VD: Đ, COP, VID...)'
          }
        />
      </div>

      {hasDigitsInActivePrefix && (
        <div className="flex items-center justify-between gap-2 text-[11px] text-amber-300 bg-amber-950/35 border border-amber-500/30 rounded-lg px-2 py-1">
          <span>Không cần gõ ngày vào tiền tố (tự dùng "{activeSanitizedPrefix}").</span>
          <button
            type="button"
            onClick={stripDigitsFromActivePrefix}
            className="underline font-semibold hover:text-amber-200 shrink-0"
          >
            Bỏ số
          </button>
        </div>
      )}

      {isDong && (
        <div className="p-2.5 rounded-xl bg-[#0e1017] border border-amber-500/25 space-y-2">
          <div className="grid grid-cols-3 gap-1.5">
            <label className="space-y-1">
              <span className="text-[10px] text-slate-400 block">Ngày (DD)</span>
              <input
                type="text"
                data-testid="dong-day-input"
                value={rawDay}
                onChange={(e) => handleDigitInput('dong_day', 31, e.target.value)}
                placeholder={todayDD}
                maxLength={2}
                className="w-full bg-[#181c29] border border-[#252b3d] rounded-lg px-2 py-1 text-center font-mono text-xs font-bold text-amber-300 focus:outline-none focus:border-amber-500"
              />
            </label>
            <label className="space-y-1">
              <span className="text-[10px] text-slate-400 block">Tháng (MM)</span>
              <input
                type="text"
                data-testid="dong-month-input"
                value={rawMonth}
                onChange={(e) => handleDigitInput('dong_month', 12, e.target.value)}
                placeholder={todayMM}
                maxLength={2}
                className="w-full bg-[#181c29] border border-[#252b3d] rounded-lg px-2 py-1 text-center font-mono text-xs font-bold text-amber-300 focus:outline-none focus:border-amber-500"
              />
            </label>
            <div className="space-y-1">
              <span className="text-[10px] text-slate-400 block">Ngày máy</span>
              <button
                type="button"
                onClick={() => updateCfg?.({ dong_day: '', dong_month: '' })}
                className={`w-full py-1 px-1.5 rounded-lg border text-[11px] font-semibold flex items-center justify-center gap-1 transition-colors ${
                  isAutoToday
                    ? 'bg-emerald-500/15 border-emerald-500/40 text-emerald-300'
                    : 'bg-[#181c29] border-[#252b3d] text-slate-300 hover:border-amber-500/60'
                }`}
                title="Đặt lại về tự động lấy Ngày/Tháng hôm nay"
              >
                <RotateCcw className="w-3 h-3" />
                <span>Hôm nay</span>
              </button>
            </div>
          </div>

          <div className="grid grid-cols-2 gap-2">
            <label className="space-y-1">
              <span className="text-[10px] text-slate-400 flex items-center gap-1">
                <Hash className="w-2.5 h-2.5 text-cyan-400" />
                <span>STT bắt đầu (001)</span>
              </span>
              <input
                type="number"
                min={1}
                data-testid="dong-start-input"
                value={dongStart}
                onChange={(e) => handleStartInput(e.target.value)}
                className="w-full bg-[#181c29] border border-[#252b3d] rounded-lg px-2 py-1 text-center font-mono text-xs font-bold text-cyan-300 focus:outline-none focus:border-cyan-500"
              />
            </label>
            <label className="space-y-1">
              <span className="text-[10px] text-slate-400 block">Mã phụ (_01_)</span>
              <input
                type="text"
                data-testid="dong-sub-input"
                value={dongSub}
                onChange={(e) => handleSubInput(e.target.value)}
                placeholder="01"
                maxLength={10}
                className="w-full bg-[#181c29] border border-[#252b3d] rounded-lg px-2 py-1 text-center font-mono text-xs font-bold text-pink-300 focus:outline-none focus:border-pink-500"
              />
            </label>
          </div>
        </div>
      )}

      <div className="flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg bg-[#0e1017] border border-[#252b3d] text-[11px]">
        <Eye className="w-3.5 h-3.5 text-indigo-400 shrink-0" />
        <span className="text-slate-400 shrink-0">Mẫu tên:</span>
        <span data-testid="naming-preview" className="font-mono font-semibold text-indigo-200 truncate" title={previewName}>
          {previewName}
        </span>
      </div>
    </div>
  );
}
