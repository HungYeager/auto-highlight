import React from 'react';
import {
  CheckCircle2,
  ChevronRight,
  Download,
  Film,
  Layers,
  Play,
  Plus,
  RefreshCw,
  RotateCw,
  Scissors,
  Sparkles,
  Trash2,
} from 'lucide-react';
import { VirtualList, Toggle } from '../../components/ui';
import { buildDongFilename } from '../../utils/namingFormat';

function QueueSidebar({
  batches,
  activeBatchId,
  batchNameInput,
  setBatchNameInput,
  isEditingBatchName,
  setIsEditingBatchName,
  editQueue,
  selEditIdx,
  setSelEditIdx,
  selEditIdxs,
  setSelEditIdxs,
  lastSelEditIdxRef,
  editState,
  config,
  updateCfg,
  titlePrompt,
  setTitlePrompt,
  savedPresets,
  showQueuePromptDrawer,
  setShowQueuePromptDrawer,
  redownloadingMap,
  isRedownloadingAll,
  regenningIdx,
  isExporting,
  exportProg,
  handleDropTab2,
  createNewBatch,
  switchBatch,
  deleteBatch,
  saveBatchName,
  openOutput,
  pickBatchOutputFolder,
  onPickEditFiles,
  onClearQueue,
  applyTitlePrompt,
  onResetTitlePrompt,
  loadPromptPreset,
  retryAllFailedTitles,
  redownloadAllFailedClips,
  handleRedownloadClip,
  regenTitle,
  removeEditClip,
  startExport,
  startExportAllBatches,
  resetExportedStatus,
  onOpenSupportModal,
}) {
  const exportedInQueueCount = editQueue.filter((c) => Boolean(c?.exported)).length;
  const unexportedCount = editQueue.length - exportedInQueueCount;
  const totalBatchClips = batches.reduce((acc, b) => acc + (b.count || 0), 0);
  const totalBatchExported = batches.reduce((acc, b) => acc + (b.exported_count || 0), 0);
  const totalBatchRemaining = Math.max(0, totalBatchClips - totalBatchExported);

  return (
    <div
      className="w-72 shrink-0 border-r border-[#252b3d] bg-[#12151f] flex flex-col min-h-0"
      onDragOver={(e) => e.preventDefault()}
      onDrop={handleDropTab2}
    >
      {/* ── BATCH TABS / QUẢN LÝ CỤM VIDEO ── */}
      <div className="px-3 py-2.5 border-b border-[#252b3d] bg-[#0e1017] shrink-0 space-y-2">
        <div className="flex items-center justify-between">
          <span className="text-[11px] font-bold text-indigo-300 uppercase tracking-wider flex items-center gap-1.5">
            <Layers className="w-3.5 h-3.5" />
            <span>Cụm Video ({batches.length})</span>
          </span>
          <button
            type="button"
            onClick={createNewBatch}
            className="px-2.5 py-1 bg-indigo-500/20 hover:bg-indigo-500/35 border border-indigo-500/40 rounded-lg text-[11px] font-semibold text-indigo-200 flex items-center gap-1 transition-colors"
            title="Tạo thêm cụm video mới"
          >
            <Plus className="w-3 h-3" />
            <span>Thêm cụm</span>
          </button>
        </div>

        <div className="flex items-center gap-1.5 overflow-x-auto pb-0.5 no-scrollbar">
          {batches.map((b) => {
            const isActive = b.id === activeBatchId;
            const bCount = b.count || 0;
            const bExported = b.exported_count || 0;
            return (
              <div
                key={b.id}
                onClick={() => switchBatch(b.id)}
                className={`shrink-0 px-2.5 py-1 rounded-lg text-[11px] cursor-pointer flex items-center gap-1.5 border transition-colors ${
                  isActive
                    ? 'bg-indigo-600 border-indigo-400 text-white font-semibold'
                    : 'bg-[#181c29] border-[#252b3d] text-slate-300 hover:text-white hover:border-slate-500'
                }`}
                title={`${b.name} (${bCount} clip${bExported > 0 ? `, đã xuất ${bExported}` : ''})${b.output_folder ? '\nThư mục xuất riêng: ' + b.output_folder : ''}`}
              >
                <span className="max-w-[80px] truncate">{b.name}</span>
                <span
                  className={`px-1.5 py-0.5 rounded-full text-[11px] leading-none tabular-nums ${
                    isActive
                      ? 'bg-black/25 text-white'
                      : bExported > 0 && bExported >= bCount && bCount > 0
                        ? 'bg-emerald-500/20 text-emerald-300'
                        : 'bg-[#12151f] text-slate-400'
                  }`}
                >
                  {bExported > 0 ? `${bExported}/${bCount}` : bCount}
                </span>
                {batches.length > 1 && (
                  <button
                    type="button"
                    onClick={(e) => deleteBatch(b.id, e)}
                    className={`hover:text-red-300 ml-0.5 ${isActive ? 'text-indigo-200' : 'text-slate-400'}`}
                    title="Xóa cụm này"
                  >
                    ×
                  </button>
                )}
              </div>
            );
          })}
        </div>

        {(() => {
          const curB = batches.find((b) => b.id === activeBatchId);
          if (!curB) return null;
          return (
            <div className="pt-1.5 border-t border-[#252b3d] flex flex-col gap-1.5">
              <div className="flex items-center justify-between text-xs">
                {isEditingBatchName ? (
                  <div className="flex items-center gap-1.5 w-full">
                    <input
                      type="text"
                      value={batchNameInput}
                      onChange={(e) => setBatchNameInput(e.target.value)}
                      onKeyDown={(e) => {
                        if (e.key === 'Enter') saveBatchName();
                        if (e.key === 'Escape') setIsEditingBatchName(false);
                      }}
                      className="flex-1 bg-[#181c29] border border-indigo-500 rounded-lg px-2 py-1 text-xs text-white outline-none"
                      autoFocus
                    />
                    <button type="button" onClick={saveBatchName} className="studio-btn-primary px-2.5 py-1 rounded-lg text-[11px]">
                      Lưu
                    </button>
                    <button type="button" onClick={() => setIsEditingBatchName(false)} className="text-slate-400 hover:text-white text-[11px]">
                      Hủy
                    </button>
                  </div>
                ) : (
                  <div className="flex items-center justify-between w-full gap-2">
                    <span className="text-slate-200 font-medium truncate flex-1">
                      📌 <strong className="text-white">{curB.name}</strong>
                    </span>
                    <button
                      type="button"
                      onClick={() => {
                        setBatchNameInput(curB.name);
                        setIsEditingBatchName(true);
                      }}
                      className="text-[11px] text-indigo-400 hover:text-indigo-300 hover:underline shrink-0"
                    >
                      Đổi tên
                    </button>
                  </div>
                )}
              </div>

              <div className="flex items-center gap-1.5 text-[11px] text-slate-300 bg-[#181c29] px-2 py-1 rounded-lg border border-[#252b3d]">
                <span className="text-slate-400 shrink-0">📁 Xuất:</span>
                <span
                  onClick={() => openOutput(curB.output_folder || null)}
                  className={`truncate flex-1 cursor-pointer hover:underline ${curB.output_folder ? 'text-amber-300' : 'text-slate-300'}`}
                  title={curB.output_folder ? `${curB.output_folder} (Bấm để mở thư mục)` : 'Theo thư mục chung của ứng dụng (Bấm để mở)'}
                >
                  {curB.output_folder ? curB.output_folder : 'Chung (Mặc định)'}
                </span>
                <button
                  type="button"
                  onClick={() => pickBatchOutputFolder(curB.id)}
                  className="text-indigo-400 hover:text-indigo-300 shrink-0 font-medium"
                  title="Chọn thư mục riêng cho cụm này"
                >
                  Đổi
                </button>
              </div>
            </div>
          );
        })()}
      </div>

      <div className="px-3 py-2 border-b border-[#252b3d] flex items-center justify-between shrink-0 bg-[#12151f]">
        <div className="flex items-center gap-1.5">
          <span className="text-[11px] font-bold text-slate-300 uppercase tracking-wider flex items-center gap-1.5">
            <Film className="w-3.5 h-3.5 text-emerald-400" />
            <span className="tabular-nums">Hàng đợi ({editQueue.length})</span>
          </span>
          {(() => {
            const stickeredCount = editQueue.filter((c) => {
              const ovls = c.state?.overlays || c.overlays || [];
              return ovls.some((o) => o && (o.enabled ?? true));
            }).length;
            if (stickeredCount > 0) {
              return (
                <span
                  className="text-[11px] font-semibold text-pink-300 flex items-center gap-1 px-1.5 py-0.5 rounded-full bg-pink-500/15 border border-pink-500/35 tabular-nums"
                  title={`${stickeredCount}/${editQueue.length} video trong queue đã gắn sticker / lớp phủ`}
                >
                  <Layers className="w-3 h-3" />
                  <span>{stickeredCount}</span>
                </span>
              );
            }
            return null;
          })()}
        </div>
        <div className="flex gap-1 items-center">
          <button
            type="button"
            onClick={onPickEditFiles}
            className="px-2 py-1 bg-indigo-500/20 hover:bg-indigo-500/35 border border-indigo-500/40 rounded-lg text-[11px] font-semibold text-indigo-200 transition-colors flex items-center gap-1"
            title="Thêm video trực tiếp vào Hàng đợi"
          >
            <Plus className="w-3 h-3" />
            <span>Thêm video</span>
          </button>
          <button
            type="button"
            onClick={onClearQueue}
            className="p-1.5 text-slate-400 hover:text-red-400 rounded-lg hover:bg-[#181c29] transition-colors"
            title="Xóa hết hàng đợi"
          >
            <Trash2 className="w-3.5 h-3.5" />
          </button>
        </div>
      </div>

      <div className="px-3 py-2 border-b border-[#252b3d] bg-[#0e1017]/60 flex items-center justify-between gap-2 shrink-0">
        <div className="min-w-0">
          <span className="text-xs font-medium text-slate-200 block">🤖 Tạo tiêu đề AI khi thả video</span>
          <span className="text-[11px] text-slate-400 block truncate">
            {config.direct_import_gen_title !== false ? 'Bật: AI tự viết tiêu đề' : 'Tắt: Thêm nhanh không tiêu đề'}
          </span>
        </div>
        <Toggle
          label=""
          value={config.direct_import_gen_title !== false}
          onChange={(v) => updateCfg({ direct_import_gen_title: v })}
        />
      </div>

      {/* Collapsible Title Prompt Drawer */}
      <div className="border-b border-[#252b3d] bg-[#12151f] shrink-0">
        <button
          type="button"
          data-testid="toggle-queue-prompt-drawer"
          onClick={() => setShowQueuePromptDrawer((p) => !p)}
          className="w-full px-3 py-2 flex items-center justify-between gap-2 text-left hover:bg-[#181c29] transition-colors"
        >
          <span className="text-xs font-semibold text-amber-300 flex items-center gap-1.5">
            <Sparkles className="w-3.5 h-3.5" />
            <span>Prompt tạo tiêu đề</span>
          </span>
          <div className="flex items-center gap-1.5 shrink-0">
            <span
              className={`text-[11px] font-medium px-1.5 py-0.5 rounded-md ${
                config.title_prompt ? 'bg-emerald-500/15 text-emerald-300' : 'bg-[#181c29] text-slate-400'
              }`}
            >
              {config.title_prompt ? 'Tùy chỉnh' : 'Mặc định'}
            </span>
            <ChevronRight className={`w-3.5 h-3.5 text-slate-400 transition-transform ${showQueuePromptDrawer ? 'rotate-90' : ''}`} />
          </div>
        </button>

        {showQueuePromptDrawer && (
          <div className="px-3 pb-2.5 space-y-2">
            <textarea
              value={titlePrompt}
              onChange={(e) => setTitlePrompt(e.target.value)}
              rows={3}
              placeholder={'Viết prompt tùy chỉnh.\nBiến: {old_title} {description} {highlight_reason}'}
              className="w-full bg-[#181c29] border border-[#252b3d] rounded-lg p-2 text-xs font-mono text-slate-200 outline-none focus:border-amber-500/60 resize-none leading-relaxed placeholder:text-slate-500"
            />
            <div className="flex gap-1.5">
              <button
                type="button"
                onClick={applyTitlePrompt}
                className="flex-1 py-1.5 bg-amber-500/20 hover:bg-amber-500/30 border border-amber-500/40 text-amber-200 rounded-lg text-xs font-semibold transition-colors"
              >
                ✅ Lưu prompt
              </button>
              <button
                type="button"
                onClick={onResetTitlePrompt}
                className="studio-btn-secondary px-2.5 py-1.5 rounded-lg text-xs"
                title="Khôi phục về mặc định"
              >
                Đặt lại
              </button>
            </div>
            {savedPresets.length > 0 && (
              <select
                onChange={(e) => e.target.value && loadPromptPreset(e.target.value)}
                defaultValue=""
                className="w-full bg-[#181c29] border border-[#252b3d] rounded-lg px-2 py-1.5 text-xs text-slate-300 outline-none"
              >
                <option value="">📂 Chọn preset đã lưu…</option>
                {savedPresets.map((n) => (
                  <option key={n} value={n}>
                    {n}
                  </option>
                ))}
              </select>
            )}
          </div>
        )}
      </div>

      {editQueue.some((c) => c.title_error) && (
        <div className="px-3 py-2 bg-amber-950/50 border-b border-amber-500/35 flex items-center justify-between gap-2 shrink-0">
          <span className="text-[11px] font-semibold text-amber-200 truncate">
            ⚠️ {editQueue.filter((c) => c.title_error).length} clip lỗi tiêu đề
          </span>
          <button
            type="button"
            onClick={retryAllFailedTitles}
            className="px-2 py-1 bg-amber-600/80 hover:bg-amber-500 text-white rounded-md text-[11px] font-semibold transition-colors flex items-center gap-1 shrink-0"
            title="Thử lại tạo tiêu đề AI cho tất cả clip lỗi (xoay key tự động)"
          >
            <RefreshCw className="w-3 h-3" />
            <span>Thử lại hết</span>
          </button>
        </div>
      )}

      {editQueue.some((c) => c.file_valid === false) && (
        <div className="px-3 py-2 bg-red-950/60 border-b border-red-500/40 flex items-center justify-between gap-2 shrink-0">
          <span className="text-[11px] font-semibold text-red-200 truncate">
            ⚠️ {editQueue.filter((c) => c.file_valid === false).length} clip lỗi file
          </span>
          <button
            type="button"
            onClick={redownloadAllFailedClips}
            disabled={isRedownloadingAll}
            className="studio-btn-danger px-2 py-1 rounded-md text-[11px] flex items-center gap-1 shrink-0"
            title="Tự động tải lại / cắt lại toàn bộ clip bị lỗi file do mất mạng hoặc ngắt kết nối"
          >
            <RefreshCw className={`w-3 h-3 ${isRedownloadingAll ? 'animate-spin' : ''}`} />
            <span>{isRedownloadingAll ? 'Đang tải…' : 'Tải lại hết'}</span>
          </button>
        </div>
      )}

      {/* ── Queue list (virtualized) ── */}
      <div className="flex-1 min-h-0 overflow-hidden">
        {editQueue.length === 0 ? (
          <div
            onClick={onPickEditFiles}
            className="m-3 p-4 border-2 border-dashed border-[#252b3d] rounded-xl text-center text-slate-400 hover:border-indigo-500/50 hover:text-indigo-200 cursor-pointer transition-colors text-xs flex flex-col items-center justify-center gap-1.5"
          >
            <Scissors className="w-6 h-6 text-indigo-400/70 mb-0.5" />
            <span className="font-semibold text-slate-200">+ Thêm video để chỉnh sửa</span>
            <span className="text-[11px] text-slate-400 leading-relaxed">
              Chọn hoặc kéo thả file video vào đây.<br />Gemini AI sẽ tự tìm cảnh &amp; viết tiêu đề!
            </span>
          </div>
        ) : (
          <VirtualList
            items={editQueue}
            itemHeight={62}
            renderItem={(clip, idx) => {
              const isActive = selEditIdx === idx;
              const isMultiSel = selEditIdxs.has(idx);
              const isExported = Boolean(clip?.exported);

              const ovlList = (isActive ? (editState?.overlays || clip.state?.overlays) : clip.state?.overlays) || clip.overlays || [];
              const activeOvls = ovlList.filter((o) => o && (o.enabled ?? true));
              const stickerCount = activeOvls.length;
              const totalOvls = ovlList.length;

                const rawFileName = (clip.clip_path || clip.path || '').split(/[\\/]/).pop();
                const exportedFileName = isExported && clip.exported_path
                  ? String(clip.exported_path).split(/[\\/]/).pop()
                  : '';
                const isDongMode = config?.naming_mode === 'dong';
                const dongStart = Math.max(1, parseInt(config?.dong_start_index ?? 1, 10) || 1);
                const predictedDongName = isDongMode
                  ? buildDongFilename(config, dongStart + idx, clip.title || '')
                  : '';
                const displayFileName = exportedFileName || predictedDongName || rawFileName;

                return (
                <div
                  onClick={(e) => {
                    if (e.shiftKey && lastSelEditIdxRef.current >= 0) {
                      const from = Math.min(lastSelEditIdxRef.current, idx);
                      const to = Math.max(lastSelEditIdxRef.current, idx);
                      const range = new Set();
                      for (let i = from; i <= to; i++) range.add(i);
                      setSelEditIdxs(range);
                    } else if (e.ctrlKey || e.metaKey) {
                      setSelEditIdxs((prev) => {
                        const n = new Set(prev);
                        n.has(idx) ? n.delete(idx) : n.add(idx);
                        return n;
                      });
                      lastSelEditIdxRef.current = idx;
                    } else {
                      setSelEditIdx(idx);
                      lastSelEditIdxRef.current = idx;
                      setSelEditIdxs(new Set());
                    }
                  }}
                  style={{ height: 62 }}
                  className={`px-3 py-2 border-b border-[#252b3d]/50 cursor-pointer transition-colors flex items-center gap-2 ${
                    isActive ? 'bg-indigo-600/20' : isMultiSel ? 'bg-indigo-500/15' : 'hover:bg-[#181c29]'
                  } ${
                    isMultiSel
                      ? 'border-l-2 border-l-indigo-400'
                      : isExported
                        ? 'border-l-2 border-l-emerald-500'
                        : stickerCount > 0
                          ? 'border-l-2 border-l-pink-500'
                          : 'border-l-2 border-l-transparent'
                  }`}
                >
                  <div className="flex-1 overflow-hidden min-w-0">
                    <p className="text-xs font-medium text-slate-100 truncate">{clip.title || '—'}</p>
                    <div className="flex items-center gap-1.5 mt-1">
                      <p
                        className={`text-[11px] truncate flex-1 ${
                          exportedFileName
                            ? 'text-emerald-300/90 font-mono'
                            : predictedDongName
                              ? 'text-amber-300/90 font-mono'
                              : 'text-slate-400'
                        }`}
                        title={
                          exportedFileName
                            ? `File đã xuất: ${exportedFileName}\nNguồn: ${rawFileName}`
                            : predictedDongName
                              ? `Tên sẽ xuất (Đông): ${predictedDongName}\nNguồn: ${rawFileName}`
                              : rawFileName
                        }
                      >
                        {displayFileName}
                      </p>
                      {isExported && (
                        <span
                          className="inline-flex items-center gap-0.5 px-1.5 py-0.5 rounded-md text-[11px] leading-none font-semibold bg-emerald-500/15 text-emerald-300 border border-emerald-500/35 shrink-0"
                          title={clip.exported_path ? `Đã xuất: ${clip.exported_path}` : 'Clip này đã xuất thành công'}
                        >
                          <CheckCircle2 className="w-2.5 h-2.5 shrink-0" />
                          <span>Đã xuất</span>
                        </span>
                      )}
                      {stickerCount > 0 ? (
                        <span
                          className="inline-flex items-center gap-1 px-1.5 py-0.5 rounded-md text-[11px] leading-none font-semibold bg-pink-500/15 text-pink-300 border border-pink-500/35 shrink-0 tabular-nums"
                          title={`Đã gắn ${stickerCount} sticker / layer ảnh-video`}
                        >
                          <Layers className="w-2.5 h-2.5 text-pink-400 shrink-0" />
                          <span>{stickerCount}</span>
                        </span>
                      ) : totalOvls > 0 ? (
                        <span
                          className="inline-flex items-center gap-1 px-1.5 py-0.5 rounded-md text-[11px] leading-none font-medium bg-[#181c29] text-slate-400 border border-[#252b3d] shrink-0"
                          title={`${totalOvls} sticker đang tắt`}
                        >
                          <span>{totalOvls} tắt</span>
                        </span>
                      ) : null}
                    </div>
                  </div>
                  <div className="flex items-center gap-1 shrink-0">
                    {clip.file_valid === false && (
                      <button
                        type="button"
                        onClick={(e) => {
                          e.stopPropagation();
                          handleRedownloadClip(clip, idx);
                        }}
                        disabled={redownloadingMap[clip.clip_path || clip.path]}
                        className="px-2 py-0.5 rounded-md bg-red-600/25 hover:bg-red-600/40 border border-red-500/45 text-red-200 text-[11px] font-semibold flex items-center gap-1 transition-colors"
                        title="File clip bị lỗi hoặc rỗng — Click để tải lại ngay!"
                      >
                        <RefreshCw className={`w-3 h-3 ${redownloadingMap[clip.clip_path || clip.path] ? 'animate-spin' : ''}`} />
                        <span>{redownloadingMap[clip.clip_path || clip.path] ? 'Đang tải…' : 'Tải lại'}</span>
                      </button>
                    )}
                    {clip.title_error ? (
                      <button
                        type="button"
                        onClick={(e) => {
                          e.stopPropagation();
                          regenTitle(idx);
                        }}
                        disabled={regenningIdx === idx}
                        className="px-2 py-0.5 rounded-md bg-red-600/20 hover:bg-red-600/35 border border-red-500/45 text-red-200 text-[11px] font-semibold flex items-center gap-1 transition-colors"
                        title={clip.title_error_msg ? `Lỗi: ${clip.title_error_msg} — Bấm để thử lại AI Title` : 'Lỗi tạo tiêu đề — Bấm để thử lại'}
                      >
                        {regenningIdx === idx ? <RefreshCw className="w-3 h-3 animate-spin" /> : <span>⚠️ Thử lại</span>}
                      </button>
                    ) : (
                      <button
                        type="button"
                        onClick={(e) => {
                          e.stopPropagation();
                          regenTitle(idx);
                        }}
                        disabled={regenningIdx === idx}
                        className="text-amber-400 hover:text-amber-300 disabled:opacity-40 p-1 rounded hover:bg-[#252b3d]/50 text-xs transition-colors"
                        title="Tạo lại tiêu đề bằng AI (Xoay key & Tự động Retry)"
                      >
                        {regenningIdx === idx ? '⏳' : '✨'}
                      </button>
                    )}
                    <button
                      type="button"
                      onClick={(e) => {
                        e.stopPropagation();
                        removeEditClip(idx);
                      }}
                      className="shrink-0 text-slate-400 hover:text-red-400 p-1 rounded hover:bg-[#252b3d]/50 transition-colors"
                      title="Xóa clip khỏi hàng đợi"
                    >
                      <Trash2 className="w-3.5 h-3.5" />
                    </button>
                  </div>
                </div>
              );
            }}
          />
        )}
      </div>

      {/* Footer export actions — keep button 'Xuất cụm hiện tại' direct child right after VirtualList wrapper */}
      <div className="shrink-0 p-3 border-t border-[#252b3d] bg-[#0e1017] space-y-2">
        <button
          type="button"
          onClick={() => startExport({ onlyUnexported: false })}
          disabled={isExporting || editQueue.length === 0}
          className="w-full py-2.5 px-3 rounded-xl bg-emerald-600 hover:bg-emerald-500 disabled:opacity-45 text-white font-semibold text-[13px] flex items-center justify-center gap-2 transition-colors tabular-nums"
        >
          <Download className="w-4 h-4" />
          <span>{isExporting ? `${exportProg.completed}/${exportProg.total} Đang xuất…` : `Xuất cụm hiện tại (${editQueue.length})`}</span>
        </button>

        {unexportedCount > 0 && exportedInQueueCount > 0 && (
          <div className="flex items-center gap-1.5">
            <button
              type="button"
              data-testid="resume-export-queue-btn"
              onClick={() => startExport({ onlyUnexported: true })}
              disabled={isExporting}
              className="flex-1 py-2 px-2.5 rounded-xl bg-sky-600 hover:bg-sky-500 disabled:opacity-45 text-white font-semibold text-xs flex items-center justify-center gap-1.5 transition-colors tabular-nums"
              title={`Bỏ qua ${exportedInQueueCount} clip đã xuất, chỉ xuất tiếp ${unexportedCount} clip còn lại`}
            >
              <Play className="w-3.5 h-3.5" />
              <span>Xuất tiếp ({unexportedCount})</span>
            </button>
            <button
              type="button"
              data-testid="reset-exported-btn"
              onClick={() => resetExportedStatus(activeBatchId)}
              disabled={isExporting}
              className="studio-btn-secondary px-2.5 py-2 rounded-xl text-xs"
              title="Đặt lại trạng thái Đã xuất cho cụm hiện tại"
            >
              <RotateCw className="w-3.5 h-3.5" />
            </button>
          </div>
        )}

        {exportedInQueueCount > 0 && unexportedCount === 0 && (
          <div className="flex items-center justify-between gap-2 bg-emerald-950/35 border border-emerald-500/30 rounded-xl px-2.5 py-1.5">
            <span className="text-[11px] font-medium text-emerald-300 tabular-nums">
              ✓ Đã xuất hết {exportedInQueueCount}/{editQueue.length} clip
            </span>
            <button
              type="button"
              data-testid="reset-exported-btn"
              onClick={() => resetExportedStatus(activeBatchId)}
              disabled={isExporting}
              className="text-[11px] font-semibold text-amber-300 hover:text-amber-200 underline shrink-0"
            >
              Đặt lại
            </button>
          </div>
        )}

        {batches.length > 1 && (
          <>
            <button
              type="button"
              onClick={() => startExportAllBatches({ onlyUnexported: false })}
              disabled={isExporting}
              className="studio-btn-primary w-full py-2 px-3 rounded-xl text-xs flex items-center justify-center gap-1.5 tabular-nums"
            >
              <Sparkles className="w-3.5 h-3.5 text-amber-300" />
              <span>Xuất tất cả {batches.length} cụm ({totalBatchClips} clip)</span>
            </button>
            {totalBatchRemaining > 0 && totalBatchExported > 0 && (
              <button
                type="button"
                data-testid="resume-export-all-batches-btn"
                onClick={() => startExportAllBatches({ onlyUnexported: true })}
                disabled={isExporting}
                className="w-full py-1.5 px-3 rounded-xl bg-sky-600/20 hover:bg-sky-600/35 border border-sky-500/40 text-sky-200 text-xs font-semibold flex items-center justify-center gap-1.5 transition-colors tabular-nums"
              >
                <Play className="w-3 h-3" />
                <span>Xuất tiếp các cụm ({totalBatchRemaining} còn lại)</span>
              </button>
            )}
          </>
        )}

        {isExporting && <p className="text-[11px] text-emerald-300 text-center truncate">{exportProg.current}</p>}
      </div>

      {/* ── Copyright & Zalo Support Card ── */}
      <div
        onClick={onOpenSupportModal}
        className="shrink-0 border-t border-[#252b3d] bg-[#0e1017] hover:bg-[#181c29] px-3 py-2 flex items-center gap-2.5 cursor-pointer transition-colors group"
        title="Bấm để phóng to mã QR Zalo hỗ trợ kỹ thuật"
      >
        <img
          src="/zalo_qr_support.png"
          alt="QR Zalo Hỗ Trợ"
          className="w-9 h-9 rounded-lg bg-white p-0.5 object-contain shrink-0 studio-img-frame group-hover:scale-105 transition-transform"
        />
        <div className="min-w-0 flex-1 leading-tight">
          <p className="text-xs font-bold text-slate-100 truncate">© Nguyễn Phú Hưng</p>
          <p className="text-[11px] text-sky-400 font-medium truncate mt-0.5">
            Zalo: <span className="font-mono font-bold text-sky-300 tabular-nums">0372859185</span>
          </p>
        </div>
      </div>
    </div>
  );
}

export default React.memo(QueueSidebar);

