import React from 'react';
import {
  AlertCircle,
  CheckCircle2,
  ChevronRight,
  Copy,
  Film,
  FolderOpen,
  Key,
  Plus,
  RefreshCw,
  Scissors,
  Send,
  Sparkles,
  Square,
  Terminal,
  Trash2,
  Youtube,
  Zap,
} from 'lucide-react';
import { API, post } from '../../utils/api';
import { Badge } from '../../components/ui';

function AnalyzeTab({
  config,
  updateCfg,
  setConfig,
  showKeys,
  setShowKeys,
  videos,
  selVideo,
  setSelVideo,
  selCand,
  setSelCand,
  selTitle,
  setSelTitle,
  lastCutPath,
  setLastCutPath,
  trimStart,
  setTrimStart,
  trimEnd,
  setTrimEnd,
  analysisMode,
  clipDuration,
  setClipDuration,
  minScoreFilter,
  setMinScoreFilter,
  cutBusy,
  isBulkCutting,
  isBulkStopping,
  bulkDone,
  bulkTotal,
  bulkPct,
  bulkCutProg,
  totalAllCandidates,
  cand,
  titles5,
  logs,
  setLogs,
  showLog,
  errLogs,
  openPrompt,
  notify,
  onOpenYtBatchModal,
  addFiles,
  clearAll,
  removeVideo,
  reanalyzeVideo,
  handleDropTab1,
  openRawCuts,
  openOutput,
  pickFolder,
  onOpenSupportModal,
  stopBulkCut,
  cutClip,
  sendToEdit,
  sendAllCandidatesToEdit,
  sendAllVideosCandidatesToEdit,
  retryErrors,
}) {
  return (
    <div className="flex flex-1 overflow-hidden">
      {/* ── Left Sidebar ── */}
      <div className="w-[272px] shrink-0 border-r border-[#252b3d] flex flex-col bg-[#12151f] text-xs">
        {/* ── API Keys ── */}
        <div className="border-b border-[#252b3d] bg-[#0e1017]">
          <button
            type="button"
            onClick={() => setShowKeys((p) => !p)}
            className="w-full flex items-center gap-2 px-3 py-2.5 text-xs font-semibold text-slate-200 tracking-wide hover:text-white transition-colors"
          >
            <Key className="w-3.5 h-3.5 text-indigo-400" />
            <span>API Keys &amp; Cấu hình AI</span>
            <ChevronRight className={`w-3.5 h-3.5 ml-auto text-slate-400 transition-transform ${showKeys ? 'rotate-90' : ''}`} />
          </button>
          {showKeys && (
            <div className="px-3 pb-3 space-y-2.5">
              <select
                value={config.model_name || 'gemini-3.5-flash-lite'}
                onChange={(e) => updateCfg({ model_name: e.target.value })}
                className="w-full bg-[#181c29] border border-[#252b3d] focus:border-indigo-500 rounded-lg px-2.5 py-1.5 text-xs text-slate-100 outline-none"
              >
                <option value="gemini-3.1-flash-lite">Gemini 3.1 Flash Lite ⚡</option>
                <option value="gemini-3.5-flash-lite">Gemini 3.5 Flash Lite</option>
              </select>

              {/* Analysis parallel streams */}
              <div className="flex items-center justify-between gap-2 py-1.5 border-t border-[#252b3d]/70">
                <div className="min-w-0">
                  <p className="text-xs text-slate-200 font-medium">Luồng phân tích</p>
                  <p className="text-[11px] text-slate-400">Số video xử lý song song</p>
                </div>
                <div className="flex items-center gap-1.5 shrink-0">
                  <input
                    type="range"
                    min={1}
                    max={5}
                    step={1}
                    value={config.analysis_parallel ?? 3}
                    onChange={(e) => updateCfg({ analysis_parallel: parseInt(e.target.value, 10) })}
                    className="w-16"
                  />
                  <span className="text-xs font-mono font-semibold text-indigo-300 w-4 text-center tabular-nums">
                    {config.analysis_parallel ?? 3}
                  </span>
                </div>
              </div>

              {/* CTA Toggle */}
              <div className="flex items-center justify-between gap-2 py-1.5 border-t border-[#252b3d]/70">
                <div className="min-w-0">
                  <p className="text-xs text-slate-200 font-medium">Thêm CTA cuối tiêu đề</p>
                  <p className="text-[11px] text-slate-400">👉 Follow for more!</p>
                </div>
                <button
                  type="button"
                  id="cta-toggle-btn"
                  onClick={() => updateCfg({ include_cta: !config.include_cta })}
                  className={`relative w-9 h-5 rounded-full transition-colors duration-200 focus:outline-none shrink-0 ${
                    config.include_cta ? 'bg-indigo-600' : 'bg-[#252b3d]'
                  }`}
                >
                  <span
                    className={`absolute top-0.5 w-4 h-4 rounded-full bg-white shadow transition-transform duration-200 ${
                      config.include_cta ? 'translate-x-4' : 'translate-x-0.5'
                    }`}
                  />
                </button>
              </div>

              <div className="flex items-center justify-between pt-1">
                <span className="text-[11px] text-slate-300 font-medium">Gemini API Keys</span>
                <button
                  type="button"
                  onClick={async () => {
                    const raw = await openPrompt({
                      title: 'Dán hàng loạt API Keys',
                      message: 'Dán danh sách API Keys (mỗi dòng 1 key, hoặc cách nhau bởi dấu phẩy):',
                      placeholder: 'AIzaSy...\nAIzaSy...',
                      confirmLabel: 'Thêm API Keys',
                      multiline: true,
                    });
                    if (!raw) return;
                    const keys = raw.split(/[\r\n,;]+/).map((k) => k.trim()).filter((k) => k.length > 5);
                    if (keys.length > 0) {
                      const current = (config.api_keys || []).filter((k) => k && k.trim());
                      const merged = Array.from(new Set([...current, ...keys]));
                      updateCfg({ api_keys: merged });
                      notify(`✅ Đã thêm ${keys.length} API key(s) thành công!`);
                    }
                  }}
                  className="text-[11px] text-indigo-400 hover:text-indigo-300 hover:underline flex items-center gap-1 font-medium"
                  title="Dán nhiều API key cùng một lúc"
                >
                  📋 Dán hàng loạt
                </button>
              </div>

              {(config.api_keys || ['']).map((k, i) => (
                <div key={i} className="flex items-center gap-1">
                  <input
                    type="password"
                    value={k}
                    placeholder={`#${i + 1} AIzaSy…`}
                    onPaste={(e) => {
                      const text = e.clipboardData?.getData('text');
                      if (!text) return;
                      const keys = text.split(/[\r\n,;]+/).map((x) => x.trim()).filter((x) => x.length > 5);
                      if (keys.length > 1) {
                        e.preventDefault();
                        const current = (config.api_keys || []).filter((item, j) => j !== i && item.trim());
                        const merged = Array.from(new Set([...current, ...keys]));
                        updateCfg({ api_keys: merged });
                      }
                    }}
                    onChange={(e) => {
                      const a = [...config.api_keys];
                      a[i] = e.target.value;
                      updateCfg({ api_keys: a });
                    }}
                    className="flex-1 min-w-0 bg-[#181c29] border border-[#252b3d] rounded-lg px-2.5 py-1.5 text-xs font-mono text-slate-200 outline-none focus:border-indigo-500"
                  />
                  <button
                    type="button"
                    onClick={() => updateCfg({ api_keys: [...config.api_keys, ''] })}
                    className="text-indigo-400 p-1.5 hover:bg-[#181c29] rounded-lg transition-colors"
                    title="Thêm key"
                  >
                    <Plus className="w-3.5 h-3.5" />
                  </button>
                  {config.api_keys.length > 1 && (
                    <button
                      type="button"
                      onClick={() => updateCfg({ api_keys: config.api_keys.filter((_, j) => j !== i) })}
                      className="text-red-400 p-1.5 hover:bg-[#181c29] rounded-lg transition-colors"
                      title="Xóa key"
                    >
                      <Trash2 className="w-3.5 h-3.5" />
                    </button>
                  )}
                </div>
              ))}
            </div>
          )}
        </div>

        {/* ── Input Videos ── */}
        <div className="flex items-center justify-between px-3 py-2 border-b border-[#252b3d] bg-[#0e1017]/60">
          <span className="text-[11px] font-semibold text-slate-300 uppercase tracking-wider">Video đầu vào</span>
          <div className="flex gap-1 items-center">
            <button
              type="button"
              onClick={onOpenYtBatchModal}
              className="px-2 py-1 bg-red-500/15 hover:bg-red-500/25 border border-red-500/35 rounded-md text-red-300 flex items-center gap-1 text-[11px] font-semibold transition-colors"
              title="Nhập danh sách link YouTube để phân tích hàng loạt như local"
            >
              <Youtube className="w-3 h-3 text-red-400" />
              <span>+ List YT</span>
            </button>
            <button type="button" onClick={addFiles} className="p-1.5 hover:bg-[#181c29] rounded-lg text-indigo-400 transition-colors" title="Chọn video từ máy">
              <Plus className="w-3.5 h-3.5" />
            </button>
            <button type="button" onClick={clearAll} className="p-1.5 hover:bg-[#181c29] rounded-lg text-red-400 transition-colors" title="Xóa tất cả video">
              <Trash2 className="w-3.5 h-3.5" />
            </button>
          </div>
        </div>
        <div className="flex-1 overflow-y-auto p-1.5 space-y-1" onDragOver={(e) => e.preventDefault()} onDrop={handleDropTab1}>
          {videos.length === 0 ? (
            <button
              type="button"
              onClick={addFiles}
              className="w-full h-28 border-2 border-dashed border-[#252b3d] hover:border-indigo-500/50 hover:bg-[#181c29]/60 rounded-xl p-3 flex flex-col items-center justify-center gap-1.5 text-slate-400 hover:text-indigo-300 transition-colors text-xs text-center"
            >
              <Plus className="w-5 h-5 text-indigo-400" />
              <span>Chọn file hoặc kéo thả video vào đây</span>
            </button>
          ) : (
            videos.map((v) => (
              <div
                key={v.path}
                onClick={() => {
                  setSelVideo(v);
                  setSelCand(0);
                  setSelTitle('');
                  setLastCutPath('');
                }}
                className={`px-2.5 py-2 rounded-lg border cursor-pointer transition-colors flex items-center gap-2 ${
                  selVideo?.path === v.path ? 'bg-indigo-600/20 border-indigo-500/45' : 'border-transparent hover:bg-[#181c29]'
                }`}
              >
                <div className="flex-1 overflow-hidden space-y-1">
                  <div className="flex items-center gap-1.5">
                    {v.is_youtube && (
                      <span className="px-1.5 py-0.5 bg-red-500/15 text-red-300 border border-red-500/35 text-[11px] leading-none font-bold rounded shrink-0">
                        YT
                      </span>
                    )}
                    <p className="text-xs font-medium truncate text-slate-100" title={v.name}>
                      {v.name}
                    </p>
                  </div>
                  <Badge status={v.status} />
                </div>
                <button
                  type="button"
                  onClick={(e) => reanalyzeVideo(v.path, e)}
                  className="shrink-0 text-slate-400 hover:text-amber-300 p-1 rounded hover:bg-[#252b3d]/50 transition-colors"
                  title="Phân tích lại video này"
                >
                  <RefreshCw className="w-3 h-3" />
                </button>
                <button
                  type="button"
                  onClick={(e) => {
                    e.stopPropagation();
                    removeVideo(v.path);
                  }}
                  className="shrink-0 text-slate-500 hover:text-red-400 p-1 rounded hover:bg-[#252b3d]/50 transition-colors"
                  title="Xóa video khỏi danh sách"
                >
                  <Trash2 className="w-3 h-3" />
                </button>
              </div>
            ))
          )}
        </div>

        {/* ── Output folder ── */}
        <div className="border-t border-[#252b3d] px-3 py-2.5 space-y-1.5 bg-[#0e1017]/50">
          <div className="flex items-center justify-between">
            <p className="text-[11px] font-semibold text-slate-400 uppercase tracking-wider">Thư mục xuất</p>
            <button
              type="button"
              onClick={() => openRawCuts()}
              className="text-[11px] text-indigo-400 hover:text-indigo-300 hover:underline flex items-center gap-1 font-medium"
              title="Mở thư mục chứa các file raw cuts đã cắt"
            >
              <FolderOpen className="w-3 h-3" />
              <span>Raw Cuts</span>
            </button>
          </div>
          <div className="flex items-center gap-1.5">
            <p
              onClick={() => openOutput()}
              className="text-xs text-indigo-300 hover:underline truncate flex-1 cursor-pointer"
              title="Bấm để mở thư mục trong Windows Explorer"
            >
              {config.output_folder || 'Mặc định'}
            </p>
            <button
              type="button"
              onClick={() => openOutput()}
              className="text-amber-400 hover:text-amber-300 p-1.5 bg-[#181c29] hover:bg-[#22283a] border border-[#252b3d] rounded-lg transition-colors"
              title="Mở thư mục xuất"
            >
              <FolderOpen className="w-3.5 h-3.5" />
            </button>
            <button
              type="button"
              onClick={pickFolder}
              className="studio-btn-primary px-2.5 py-1 rounded-lg text-[11px] shrink-0"
              title="Đổi thư mục xuất"
            >
              Đổi
            </button>
          </div>
        </div>

        {/* ── Copyright & Zalo Support Card ── */}
        <div
          onClick={onOpenSupportModal}
          className="border-t border-[#252b3d] bg-[#0e1017] hover:bg-[#181c29] px-3 py-2.5 flex items-center gap-2.5 cursor-pointer transition-colors group"
          title="Bấm để phóng to mã QR Zalo hỗ trợ kỹ thuật"
        >
          <img
            src="/zalo_qr_support.png"
            alt="QR Zalo Hỗ Trợ"
            className="w-10 h-10 rounded-lg bg-white p-0.5 object-contain shrink-0 studio-img-frame group-hover:scale-105 transition-transform"
          />
          <div className="min-w-0 flex-1 leading-tight">
            <p className="text-xs font-bold text-slate-100 truncate">© Nguyễn Phú Hưng</p>
            <p className="text-[11px] text-sky-400 font-medium truncate mt-0.5">
              Zalo hỗ trợ: <span className="font-mono font-bold text-sky-300 tabular-nums">0372859185</span>
            </p>
            <span className="inline-block mt-0.5 text-[11px] text-indigo-300 group-hover:text-indigo-200 underline">
              Xem mã QR ↗
            </span>
          </div>
        </div>
      </div>

      {/* ── Main Panel ── */}
      <div className="flex-1 flex flex-col overflow-hidden bg-[#090b10]">
        {/* ── VIDEO QUEUE table ── */}
        <div className="shrink-0 border-b border-[#252b3d] bg-[#12151f]/70">
          <div className="px-3.5 py-2 border-b border-[#252b3d]/70 text-[11px] font-semibold text-slate-400 uppercase tracking-wider flex items-center justify-between gap-4">
            <span className="flex-1">Danh sách video ({videos.length})</span>
            <div className="flex items-center gap-2">
              {totalAllCandidates > 0 && isBulkCutting && (
                <div className="flex items-center gap-1.5">
                  <span className="px-2.5 py-0.5 rounded-full bg-emerald-500/15 border border-emerald-500/35 text-emerald-300 text-[11px] font-semibold flex items-center gap-1.5 tabular-nums normal-case tracking-normal">
                    <RefreshCw className="w-3 h-3 animate-spin" />
                    {isBulkStopping ? 'Đang dừng…' : `Đang cắt ${bulkDone}/${bulkTotal} (${bulkPct}%)`}
                  </span>
                  <button
                    type="button"
                    onClick={stopBulkCut}
                    disabled={isBulkStopping}
                    className="studio-btn-danger px-2.5 py-0.5 rounded-full text-[11px] flex items-center gap-1 normal-case tracking-normal"
                    title="Dừng cắt/tải các cảnh còn lại"
                  >
                    <Square className="w-2.5 h-2.5" />
                    <span>{isBulkStopping ? 'Đang dừng…' : 'Dừng tải'}</span>
                  </button>
                </div>
              )}
              <span className="w-28 text-right">Trạng thái</span>
            </div>
          </div>
          <div className="max-h-36 overflow-y-auto">
            {videos.length === 0 ? (
              <p className="text-xs text-slate-500 text-center py-3">Chưa có video — thêm file từ thanh bên trái</p>
            ) : (
              videos.map((v) => (
                <div
                  key={v.path}
                  onClick={() => {
                    setSelVideo(v);
                    setSelCand(0);
                    setSelTitle('');
                    setLastCutPath('');
                  }}
                  className={`px-3.5 py-2 border-b border-[#252b3d]/40 cursor-pointer flex items-center gap-2 transition-colors ${
                    selVideo?.path === v.path ? 'bg-indigo-600/20' : 'hover:bg-[#181c29]'
                  }`}
                >
                  <span className="text-xs font-medium text-slate-100 flex-1 truncate">{v.name}</span>
                  <div className="w-32 flex items-center justify-end gap-1.5 shrink-0">
                    <Badge status={v.status} />
                    <button
                      type="button"
                      onClick={(e) => reanalyzeVideo(v.path, e)}
                      className="text-slate-400 hover:text-amber-300 p-1 rounded hover:bg-[#252b3d]/60 transition-colors"
                      title="Phân tích lại video này"
                    >
                      <RefreshCw className="w-3.5 h-3.5" />
                    </button>
                  </div>
                </div>
              ))
            )}
          </div>
        </div>

        {/* ── RESULTS ── */}
        {selVideo ? (
          <div className="flex-1 flex flex-col overflow-hidden">
            {/* ── Results header ── */}
            <div className="shrink-0 px-4 py-2 border-b border-[#252b3d] bg-[#12151f]/50 flex items-center justify-between gap-2">
              <div className="flex items-center gap-2 min-w-0">
                <span className="text-[11px] font-bold text-slate-400 uppercase tracking-wider shrink-0">Cảnh đề xuất</span>
                <span className="text-xs font-medium text-slate-200 truncate">{selVideo.name}</span>
              </div>
              <div className="flex items-center gap-2 shrink-0">
                {/* ── Score Filter ── */}
                <div
                  className="flex items-center gap-1.5 bg-[#181c29] border border-[#252b3d] rounded-lg px-2.5 py-1"
                  title="Bộ lọc điểm: Chỉ hiển thị và chọn các cảnh có điểm viral từ mức này trở lên"
                >
                  <span className="text-xs text-amber-400 font-semibold">⭐ Lọc:</span>
                  <select
                    value={minScoreFilter}
                    onChange={(e) => {
                      const val = Number(e.target.value);
                      setMinScoreFilter(val);
                      localStorage.setItem('minScoreFilter', String(val));
                      post('/config', { min_viral_score: val });
                      setConfig((prev) => ({ ...prev, min_viral_score: val }));
                    }}
                    className="bg-transparent text-xs font-semibold text-amber-300 focus:outline-none cursor-pointer"
                  >
                    <option value={0} className="bg-[#181c29] text-slate-200">Tất cả điểm</option>
                    <option value={6} className="bg-[#181c29] text-amber-300">&gt; 6/10 (Chuẩn)</option>
                    <option value={7} className="bg-[#181c29] text-amber-300">≥ 7/10 (Khá hay)</option>
                    <option value={8} className="bg-[#181c29] text-amber-300">≥ 8/10 (Rất hay)</option>
                    <option value={9} className="bg-[#181c29] text-amber-300">≥ 9/10 (Cực phẩm)</option>
                  </select>
                </div>
                <button
                  type="button"
                  onClick={(e) => reanalyzeVideo(selVideo.path, e)}
                  className="studio-btn-secondary px-2.5 py-1 rounded-lg text-xs flex items-center gap-1.5 shrink-0"
                  title="Chạy lại phân tích cho video này"
                >
                  <RefreshCw className="w-3 h-3 text-amber-400" />
                  <span>Phân tích lại</span>
                </button>
              </div>
            </div>

            {selVideo.candidates?.length > 0 ? (
              <div className="flex-1 overflow-y-auto p-3.5 space-y-3">
                {/* ── Candidate thumbnail strip ── */}
                <div className="flex gap-2.5 overflow-x-auto pb-1.5 snap-x snap-mandatory">
                  {selVideo.candidates.map((c, i) => {
                    const startSec = (() => {
                      const parts = (c.start_time || '00:00:00').split(':').map(Number);
                      return parts.length === 3
                        ? parts[0] * 3600 + parts[1] * 60 + parts[2]
                        : parts.length === 2 ? parts[0] * 60 + parts[1] : 0;
                    })();
                    const thumbUrl = `/api/clip/thumbnail?path=${encodeURIComponent(selVideo.path)}&start=${startSec}`;
                    const isSelected = selCand === i;
                    const cScore = Number(c.viral_score ?? c.score ?? 7);
                    return (
                      <button
                        type="button"
                        key={i}
                        onClick={() => {
                          setSelCand(i);
                          setSelTitle('');
                          setLastCutPath('');
                        }}
                        className={`flex-none snap-start rounded-xl overflow-hidden border-2 transition-colors focus:outline-none ${
                          isSelected ? 'border-indigo-500 ring-2 ring-indigo-500/40' : 'border-[#252b3d] hover:border-slate-500'
                        }`}
                        title={`Cảnh #${c.id || i + 1} · ⭐${cScore}/10 · ${c.start_time} → ${c.end_time || '+16s'}`}
                      >
                        <div className="relative w-[76px] h-[126px] bg-[#181c29]">
                          <img
                            src={thumbUrl}
                            alt={`Cảnh ${i + 1}`}
                            className="w-full h-full object-cover"
                            onError={(e) => {
                              e.target.style.display = 'none';
                            }}
                            loading="lazy"
                          />
                          <div className="absolute top-1 left-1 right-1 flex items-center justify-between gap-1">
                            <span className="px-1.5 py-0.5 rounded bg-black/75 text-[11px] font-bold text-white leading-none tabular-nums">
                              #{c.id || i + 1}
                            </span>
                            <span
                              className={`text-[11px] font-bold px-1.5 py-0.5 rounded leading-none tabular-nums ${
                                cScore >= 8.5
                                  ? 'bg-amber-500 text-slate-950'
                                  : cScore > 6
                                    ? 'bg-indigo-600 text-white'
                                    : 'bg-slate-700 text-slate-200'
                              }`}
                            >
                              ★{cScore}
                            </span>
                          </div>
                          <div className="absolute inset-x-0 bottom-0 bg-gradient-to-t from-black/95 via-black/75 to-transparent px-1.5 pb-1.5 pt-4 text-center">
                            <p className="text-[11px] font-mono text-slate-200 leading-tight truncate tabular-nums">
                              {c.start_time?.slice(0, 5)}
                            </p>
                            <p className="text-[11px] text-indigo-300 leading-tight font-semibold tabular-nums">
                              {analysisMode !== 'short' ? `${c.clip_duration || 16}s` : `${Number(clipDuration) || 16}s`}
                            </p>
                          </div>
                        </div>
                      </button>
                    );
                  })}
                </div>

                {/* ── Clip Trimmer ── */}
                <div className="bg-[#12151f] border border-[#252b3d] rounded-xl p-3 space-y-2.5">
                  <div className="flex items-center justify-between gap-2">
                    <span className="text-xs font-semibold text-slate-200">✂️ Tinh chỉnh thời lượng cắt</span>
                    <div className="flex items-center gap-2">
                      {(() => {
                        const isStory = analysisMode !== 'short' && cand?.clip_duration && cand.clip_duration !== 16;
                        const base = isStory ? cand.clip_duration : (clipDuration || 16);
                        const eff = Math.max(1, base + trimEnd - trimStart);
                        return (
                          <span className="text-xs font-mono text-indigo-300 tabular-nums">
                            {trimStart > 0 ? `+${trimStart}s` : trimStart < 0 ? `${trimStart}s` : '0s'} · tổng {eff}s
                          </span>
                        );
                      })()}
                      {(trimStart !== 0 || trimEnd !== 0) && (
                        <button
                          type="button"
                          onClick={() => {
                            setTrimStart(0);
                            setTrimEnd(0);
                            localStorage.setItem('trimStart', '0');
                            localStorage.setItem('trimEnd', '0');
                          }}
                          className="text-[11px] text-slate-400 hover:text-white underline transition-colors"
                        >
                          Đặt lại
                        </button>
                      )}
                    </div>
                  </div>
                  <div className="space-y-2">
                    {(() => {
                      const isStoryCandidate = analysisMode !== 'short' && cand?.clip_duration && cand.clip_duration !== 16;
                      return !isStoryCandidate ? (
                        <div className="flex items-center gap-2.5">
                          <span className="text-xs text-slate-400 w-24 shrink-0">Độ dài clip</span>
                          <input
                            type="number"
                            min="5"
                            max="90"
                            step="1"
                            value={clipDuration}
                            onChange={(e) => {
                              const raw = e.target.value;
                              if (raw === '') {
                                setClipDuration('');
                                return;
                              }
                              const v = Number(raw);
                              setClipDuration(v);
                              if (!isNaN(v) && v >= 5 && v <= 90) {
                                localStorage.setItem('clipDuration', String(v));
                              }
                            }}
                            onBlur={() => {
                              const v = Math.max(5, Math.min(90, Number(clipDuration) || 16));
                              setClipDuration(v);
                              localStorage.setItem('clipDuration', String(v));
                            }}
                            className="w-16 h-7 bg-[#181c29] border border-[#252b3d] rounded-lg text-xs font-mono text-indigo-300 text-center px-1.5 tabular-nums outline-none focus:border-indigo-500"
                          />
                          <span className="text-xs text-slate-400 shrink-0">giây</span>
                          {Number(clipDuration) !== 16 && (
                            <button
                              type="button"
                              onClick={() => {
                                setClipDuration(16);
                                localStorage.setItem('clipDuration', '16');
                              }}
                              className="text-[11px] text-indigo-400 hover:text-indigo-300 underline transition-colors shrink-0"
                              title="Đưa độ dài clip về mặc định 16 giây"
                            >
                              Về 16s
                            </button>
                          )}
                        </div>
                      ) : (
                        <div className="flex items-center gap-2.5">
                          <span className="text-xs text-slate-400 w-24 shrink-0">Độ dài clip</span>
                          <span className="text-xs font-mono text-emerald-400 tabular-nums">{cand.clip_duration}s (tự động)</span>
                        </div>
                      );
                    })()}
                    <div className="flex items-center gap-2.5">
                      <span className="text-xs text-slate-400 w-24 shrink-0">Dịch điểm đầu</span>
                      <input
                        type="range"
                        min="-30"
                        max="30"
                        step="1"
                        value={trimStart}
                        onChange={(e) => {
                          const v = Number(e.target.value);
                          setTrimStart(v);
                          localStorage.setItem('trimStart', String(v));
                        }}
                        className="flex-1"
                      />
                      <span className="text-xs font-mono text-indigo-300 w-10 text-right shrink-0 tabular-nums">
                        {trimStart > 0 ? `+${trimStart}` : trimStart}s
                      </span>
                    </div>
                    <div className="flex items-center gap-2.5">
                      <span className="text-xs text-slate-400 w-24 shrink-0">Dịch điểm cuối</span>
                      <input
                        type="range"
                        min="-30"
                        max="30"
                        step="1"
                        value={trimEnd}
                        onChange={(e) => {
                          const v = Number(e.target.value);
                          setTrimEnd(v);
                          localStorage.setItem('trimEnd', String(v));
                        }}
                        className="flex-1"
                      />
                      <span className="text-xs font-mono text-indigo-300 w-10 text-right shrink-0 tabular-nums">
                        {trimEnd > 0 ? `+${trimEnd}` : trimEnd}s
                      </span>
                    </div>
                  </div>
                </div>

                {/* Reason / description & Viral Score */}
                <div className="bg-[#12151f] border border-[#252b3d] rounded-xl p-3 space-y-2">
                  <div className="flex items-center gap-2 flex-wrap">
                    <span
                      className={`px-2.5 py-0.5 rounded-full text-xs font-bold flex items-center gap-1 border tabular-nums ${
                        (cand?.viral_score ?? 7) >= 8.5
                          ? 'bg-amber-500/15 text-amber-300 border-amber-500/40'
                          : (cand?.viral_score ?? 7) > 6
                            ? 'bg-indigo-500/15 text-indigo-300 border-indigo-500/40'
                            : 'bg-slate-800 text-slate-300 border-[#252b3d]'
                      }`}
                    >
                      <span>⭐ Điểm Viral:</span>
                      <span>{cand?.viral_score ?? 7}/10</span>
                    </span>
                    {cand?.score_reason && <span className="text-xs text-slate-300 italic">— {cand.score_reason}</span>}
                  </div>
                  {(cand?.reason || cand?.description) && <p className="text-xs text-slate-300 leading-relaxed">{cand.reason || cand.description}</p>}
                </div>

                {/* Viral Titles */}
                {titles5.length > 0 && (
                  <div className="space-y-1.5">
                    <p className="text-xs font-medium text-slate-300">Tiêu đề gợi ý ({titles5.length}) — bấm để chọn &amp; sao chép:</p>
                    <div className="space-y-1.5">
                      {titles5.map((t, i) => (
                        <button
                          type="button"
                          key={i}
                          onClick={() => {
                            setSelTitle(t);
                            navigator.clipboard?.writeText(t);
                            notify('✅ Đã chọn và sao chép tiêu đề!', 'success');
                          }}
                          className={`w-full text-left px-3 py-2 rounded-xl border text-xs leading-relaxed transition-colors ${
                            selTitle === t
                              ? 'border-indigo-500/70 bg-indigo-600/20 text-white font-medium'
                              : 'border-[#252b3d] bg-[#12151f] text-slate-300 hover:border-slate-500 hover:text-white'
                          }`}
                        >
                          <span className="text-slate-400 font-mono mr-1.5">{i + 1}.</span>
                          {t}
                        </button>
                      ))}
                    </div>
                    {selTitle && (
                      <p className="text-[11px] text-emerald-400 mt-1 flex items-center gap-1.5">
                        <Copy className="w-3 h-3 shrink-0" />
                        <span className="truncate">Đã chọn: {selTitle}</span>
                      </p>
                    )}
                  </div>
                )}

                {/* ── Clip Preview ── */}
                <div className="bg-[#12151f] border border-[#252b3d] rounded-xl overflow-hidden">
                  <div className="px-3 py-2 bg-[#181c29] border-b border-[#252b3d] flex items-center gap-2">
                    <span className="text-[11px] font-bold text-slate-300 uppercase tracking-wider">Xem trước cảnh</span>
                    <span className="text-xs text-indigo-300 font-mono tabular-nums">
                      {cand?.start_time} (+{analysisMode !== 'short' && cand?.clip_duration && cand.clip_duration !== 16 ? cand.clip_duration : (Number(clipDuration) || 16)}s)
                    </span>
                    <span className="text-[11px] text-emerald-400 ml-auto font-medium">
                      {selVideo?.is_youtube ? '🔴 YouTube Cloud' : '⚡ GPU native'}
                    </span>
                    <span
                      className="text-[11px] text-slate-400 border border-[#252b3d] rounded-md px-1.5 py-0.5 cursor-help"
                      title="Phím tắt&#10;Space → phát/tạm dừng&#10;↑↓ → chuyển cảnh&#10;E → cắt cảnh&#10;Enter → video tiếp theo"
                    >
                      ⌨ Phím tắt
                    </span>
                  </div>
                  {(() => {
                    const parts = (cand?.start_time || '00:00:00').split(':').map(Number);
                    const startSec = parts.length === 3 ? parts[0] * 3600 + parts[1] * 60 + parts[2] : parts[0] * 60 + (parts[1] || 0);
                    const isStory = analysisMode !== 'short' && cand?.clip_duration && cand.clip_duration !== 16;
                    const baseDur = isStory ? cand.clip_duration : Number(clipDuration) || 16;
                    const effDur = Math.max(1, baseDur + trimEnd - trimStart);
                    const effStartSec = Math.max(0, startSec + trimStart);

                    if (selVideo?.is_youtube) {
                      const ytMatch = (selVideo.path || '').match(/(?:v=|\/|be\/|embed\/|shorts\/)([a-zA-Z0-9_\-]{11})/);
                      const ytId = ytMatch ? ytMatch[1] : '';
                      return (
                        <div className="w-full bg-black flex items-center justify-center aspect-video" style={{ maxHeight: 220 }}>
                          {ytId ? (
                            <iframe
                              key={`${selVideo.path}|${selCand}|${effStartSec}|${effDur}`}
                              src={`https://www.youtube-nocookie.com/embed/${ytId}?start=${Math.floor(effStartSec)}&end=${Math.ceil(effStartSec + effDur)}&autoplay=1&rel=0`}
                              title="YouTube Highlight Preview"
                              className="w-full h-full border-0"
                              allow="accelerometer; autoplay; clipboard-write; encrypted-media; gyroscope; picture-in-picture"
                              allowFullScreen
                            />
                          ) : (
                            <p className="text-xs text-slate-400">Không tìm thấy Video ID</p>
                          )}
                        </div>
                      );
                    }

                    const previewSrc = `${API}/clip/stream_preview?path=${encodeURIComponent(selVideo.path)}&start=${effStartSec}&dur=${effDur}`;
                    return (
                      <video
                        key={`${selVideo.path}|${selCand}|${effStartSec}|${effDur}`}
                        controls
                        autoPlay
                        preload="auto"
                        src={previewSrc}
                        className="w-full bg-black"
                        style={{ maxHeight: 200 }}
                      />
                    );
                  })()}
                </div>

                {/* ── Action Buttons ── */}
                <div className="space-y-2 pt-1">
                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
                    <button
                      type="button"
                      onClick={cutClip}
                      disabled={cutBusy}
                      className="studio-btn-primary py-2.5 px-3 rounded-xl text-[13px] flex items-center justify-center gap-2"
                    >
                      {cutBusy ? <RefreshCw className="w-4 h-4 animate-spin" /> : <Scissors className="w-4 h-4" />}
                      <span>
                        {cutBusy
                          ? 'Đang cắt…'
                          : (() => {
                              const isStory = analysisMode !== 'short' && cand?.clip_duration && cand.clip_duration !== 16;
                              const base = isStory ? cand.clip_duration : Number(clipDuration) || 16;
                              const eff = Math.max(1, base + trimEnd - trimStart);
                              return `Cắt cảnh đã chọn (${eff}s)`;
                            })()}
                      </span>
                    </button>

                    <button
                      type="button"
                      onClick={sendToEdit}
                      disabled={!lastCutPath || (!selTitle.trim() && config.send_title_to_edit !== false)}
                      className="py-2.5 px-3 rounded-xl bg-emerald-600 hover:bg-emerald-500 disabled:opacity-45 text-white font-semibold text-[13px] flex items-center justify-center gap-2 transition-colors"
                    >
                      <Send className="w-4 h-4" />
                      <span>Gửi sang Chỉnh sửa</span>
                    </button>
                  </div>

                  {lastCutPath && (
                    <div className="flex items-center gap-2 px-3 py-2 bg-emerald-500/10 border border-emerald-500/35 rounded-xl">
                      <CheckCircle2 className="w-4 h-4 text-emerald-400 shrink-0" />
                      <span className="text-xs text-emerald-200 truncate flex-1">{lastCutPath.split(/[\\/]/).pop()}</span>
                    </div>
                  )}

                  {!selTitle && lastCutPath && config.send_title_to_edit !== false && (
                    <p className="text-xs text-amber-300 text-center">👆 Vui lòng chọn một tiêu đề ở trên trước khi gửi sang Tab 2</p>
                  )}

                  {isBulkCutting ? (
                    <div className="w-full p-3 rounded-xl bg-[#12151f] border border-emerald-500/40 space-y-2">
                      <div className="flex items-center justify-between gap-2">
                        <div className="flex items-center gap-2 min-w-0">
                          <RefreshCw className="w-4 h-4 text-emerald-400 animate-spin shrink-0" />
                          <div className="min-w-0">
                            <div className="text-xs font-bold text-white tabular-nums">
                              {isBulkStopping
                                ? `Đang dừng tải… (${bulkDone}/${bulkTotal} cảnh)`
                                : `Đang cắt/tải: ${bulkDone}/${bulkTotal} cảnh (${bulkPct}%)`}
                            </div>
                            {bulkCutProg.current && (
                              <div className="text-[11px] text-emerald-300 truncate" title={bulkCutProg.current}>
                                {bulkCutProg.current}
                              </div>
                            )}
                          </div>
                        </div>
                        <button
                          type="button"
                          onClick={stopBulkCut}
                          disabled={isBulkStopping}
                          className="studio-btn-danger px-3 py-1.5 rounded-lg text-xs flex items-center gap-1.5 shrink-0"
                          title="Dừng cắt/tải các cảnh còn lại và giữ nguyên các cảnh đã xong"
                        >
                          <Square className="w-3.5 h-3.5" />
                          <span>{isBulkStopping ? 'Đang dừng…' : 'Dừng tải'}</span>
                        </button>
                      </div>
                      <div className="w-full h-2 bg-[#181c29] rounded-full overflow-hidden border border-[#252b3d]">
                        <div
                          className="h-full bg-emerald-500 rounded-full transition-[width] duration-300"
                          style={{ width: `${bulkPct}%` }}
                        />
                      </div>
                    </div>
                  ) : (
                    <div className="grid grid-cols-1 gap-2">
                      <button
                        type="button"
                        onClick={sendAllCandidatesToEdit}
                        disabled={isBulkCutting || !selVideo?.candidates?.length}
                        className="studio-btn-secondary w-full py-2.5 px-3 rounded-xl text-[13px] border-indigo-500/40 text-indigo-200 hover:bg-indigo-600/20 flex items-center justify-center gap-2 disabled:opacity-40"
                      >
                        <Zap className="w-4 h-4 text-amber-400" />
                        <span>{`Chuyển toàn bộ cảnh video này sang Tab 2 (${selVideo?.candidates?.length || 0})`}</span>
                      </button>

                      <button
                        type="button"
                        onClick={sendAllVideosCandidatesToEdit}
                        disabled={isBulkCutting || totalAllCandidates === 0}
                        className="w-full py-2.5 px-3 rounded-xl bg-emerald-600/20 hover:bg-emerald-600/30 border border-emerald-500/45 disabled:opacity-40 text-emerald-200 font-semibold text-[13px] flex items-center justify-center gap-2 transition-colors"
                        title="Cắt toàn bộ candidate của tất cả các video có trong danh sách"
                      >
                        <Scissors className="w-4 h-4 text-emerald-400" />
                        <span>{`Cắt hết tất cả cảnh các video (${totalAllCandidates})`}</span>
                      </button>
                    </div>
                  )}
                </div>
              </div>
            ) : (
              <div className="flex-1 flex flex-col items-center justify-center gap-3 text-center p-6">
                {selVideo.status === 'uploading' || selVideo.status === 'analyzing' ? (
                  <>
                    <Sparkles className="w-10 h-10 text-indigo-400 animate-pulse" />
                    <p className="text-indigo-200 text-sm font-medium">
                      {selVideo.status === 'uploading' ? 'Đang tải lên Gemini…' : 'AI đang phân tích video…'}
                    </p>
                  </>
                ) : selVideo.status === 'error' ? (
                  <>
                    <AlertCircle className="w-10 h-10 text-red-400" />
                    <p className="text-red-300 text-xs">{selVideo.error || 'Phân tích thất bại'}</p>
                    <button type="button" onClick={retryErrors} className="studio-btn-danger px-3 py-1.5 rounded-lg text-xs flex items-center gap-1.5">
                      <RefreshCw className="w-3.5 h-3.5" />
                      <span>Thử lại</span>
                    </button>
                  </>
                ) : (
                  <>
                    <Film className="w-10 h-10 text-slate-700" />
                    <p className="text-slate-400 text-xs">Nhấn &ldquo;Phân tích tất cả&rdquo; ở thanh trên để AI tìm cảnh nổi bật</p>
                  </>
                )}
              </div>
            )}
          </div>
        ) : (
          <div className="flex-1 flex items-center justify-center text-center">
            <div>
              <Film className="w-14 h-14 mx-auto mb-3 text-slate-700" />
              <p className="text-slate-400 text-sm">Chọn một video từ danh sách bên trên</p>
            </div>
          </div>
        )}
      </div>

      {/* ── Right: Activity Log ── */}
      <div className={`shrink-0 border-l border-[#252b3d] bg-[#0e1017] flex flex-col transition-[width] duration-200 ${showLog ? 'w-[300px]' : 'w-0 overflow-hidden'}`}>
        <div className="px-3 py-2.5 border-b border-[#252b3d] flex items-center justify-between shrink-0">
          <span className="text-xs font-semibold text-slate-200 flex items-center gap-2">
            <Terminal className="w-3.5 h-3.5 text-indigo-400" />
            <span>Nhật ký hoạt động</span>
            {errLogs > 0 && <span className="text-red-400 text-[11px] font-mono tabular-nums">{errLogs} ERR</span>}
          </span>
          <button type="button" onClick={() => setLogs([])} className="text-[11px] text-slate-400 hover:text-white transition-colors">
            Xóa
          </button>
        </div>
        <div className="flex-1 overflow-y-auto px-2.5 py-2 font-mono text-[11px] leading-relaxed space-y-1">
          {logs.length === 0 ? (
            <span className="text-slate-500">Đang chờ hoạt động…</span>
          ) : (
            logs.map((l, i) => (
              <div
                key={i}
                className={{
                  error: 'text-red-300 bg-red-950/30 border-l-2 border-red-500 pl-1.5 py-0.5 rounded-r',
                  warn: 'text-amber-300',
                  ok: 'text-emerald-300',
                  dim: 'text-slate-500',
                  info: 'text-slate-300',
                }[l.level] || 'text-slate-400'}
              >
                <span className="text-slate-500">[{l.timestamp}] </span>
                {l.text}
              </div>
            ))
          )}
        </div>
      </div>
    </div>
  );
}

export default React.memo(AnalyzeTab);

