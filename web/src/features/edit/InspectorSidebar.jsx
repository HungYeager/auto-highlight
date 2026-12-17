import React from 'react';
import {
  AlignCenter,
  AlignLeft,
  AlignRight,
  Crop,
  Droplets,
  Eye,
  Film,
  FlipHorizontal,
  FlipVertical,
  FolderOpen,
  Image,
  Layers,
  Loader2,
  MessageSquare,
  Mic,
  Move,
  Music,
  Palette,
  Plus,
  RefreshCw,
  RotateCw,
  Scissors,
  Settings,
  Shield,
  Sparkles,
  Trash2,
  Type,
  Volume2,
  Zap,
} from 'lucide-react';
import { API, post, toAssetUrl } from '../../utils/api';
import {
  ColorPicker,
  FontPicker,
  Section,
  Slider,
  Toggle,
} from '../../components/ui';
import CustomTextInspector from '../../components/CustomTextInspector';
import { FRAMES, frameDims, remapStateToFrame } from '../../utils/frame';
import NamingModeControl from '../../components/NamingModeControl';

function InspectorSidebar({
  inspectorTab,
  setInspectorTab,
  selEditIdx,
  selEditIdxs,
  currentEditItem,
  editState,
  editQueue,
  setEditQueue,
  config,
  updateCfg,
  selectedLayer,
  selectAndFocusLayer,
  syncAllState,
  regenTitle,
  regenningIdx,
  updateClipTitle,
  patchEdit,
  selCustomTextIdx,
  setSelCustomTextIdx,
  updateCustomTexts,
  setFbMockupEnabled,
  inspectorTime,
  currentTimeRef,
  setCurrentTime,
  duration,
  videoRef,
  handleTranscribeSub,
  transcribingSub,
  isCroppingVideo,
  setIsCroppingVideo,
  overlayFileInputRef,
  handleOverlayUpload,
  selOverlayIdx,
  setSelOverlayIdx,
  isRemovingBg,
  handleRemoveBg,
  boxMode,
  setBoxMode,
  drawMode,
  setDrawMode,
  detectingLogo,
  setDetectingLogo,
  detectingSubTracks,
  setDetectingSubTracks,
  ocrInfo,
  setOcrInfo,
  bulkSubJob,
  setBulkSubJob,
  bulkSubPollRef,
  selBlurBoxIdx,
  setSelBlurBoxIdx,
  inpaintJob,
  setInpaintJob,
  audioFileInputRef,
  handleAudioUpload,
  editPresetName,
  setEditPresetName,
  saveEditPreset,
  editPresets,
  loadEditPreset,
  delEditPreset,
  openOutput,
  pickFolder,
  encoders,
  ytCodePrefix,
  handleUpdatePrefix,
  onSwitchNamingMode,
  titlePrompt,
  setTitlePrompt,
  defaultPromptHint,
  applyTitlePrompt,
  onResetTitlePrompt,
  savePresetName,
  setSavePresetName,
  savePromptPreset,
  savedPresets,
  loadPromptPreset,
  deletePromptPreset,
  openConfirm,
  notify,
}) {
  const st = editState;
  const { CW: FW, CH: FH } = frameDims(st?.frame);

  const INSPECTOR_TABS = [
    { id: 'title', label: 'Chữ', title: 'Tiêu đề & Chữ nổi', icon: Type, hasData: Boolean((st?.custom_texts?.length || 0) > 0 || (currentEditItem?.title || '').trim()) },
    { id: 'subtitle', label: 'Phụ đề', title: 'Phụ đề tự động', icon: MessageSquare, hasData: Boolean(st?.subtitles && st?.srt_content) },
    { id: 'visual', label: 'Khung', title: 'Khung hình & Nền', icon: Move, hasData: Boolean((st?.crop_top || 0) > 0 || (st?.crop_bottom || 0) > 0 || (st?.crop_left || 0) > 0 || (st?.crop_right || 0) > 0 || (st?.video_x || 0) !== 0 || (st?.video_y || 0) !== 0 || st?.bg_type !== 'blur') },
    { id: 'overlay', label: 'Lớp phủ', title: 'Lớp phủ & Làm mờ', icon: Layers, hasData: Boolean((st?.overlays?.some((o) => o && o.enabled !== false)) || (st?.blur_boxes?.length || 0) > 0) },
    { id: 'audio', label: 'Âm thanh', title: 'Âm thanh & Bảo vệ bản quyền', icon: Volume2, hasData: Boolean(st?.custom_audio_path || st?.color_grade || st?.flip_h || st?.speed_tweak || st?.add_grain) },
    { id: 'export', label: 'Xuất', title: 'Preset & Cài đặt xuất', icon: Settings, hasData: Boolean(config?.title_prompt) },
  ];
  const activeTabMeta = INSPECTOR_TABS.find((t) => t.id === inspectorTab) || INSPECTOR_TABS[0];

  const capturePlayhead = () => parseFloat(((currentTimeRef?.current ?? inspectorTime) || 0).toFixed(1));

  return (
    <div className="w-[404px] shrink-0 border-l border-[#252b3d] bg-[#12151f] flex min-h-0">
      {/* ── Scrollable Inspector Content ── */}
      <div className="flex-1 min-w-0 flex flex-col min-h-0">
        <div className="px-3.5 py-2.5 border-b border-[#252b3d] bg-[#0e1017] shrink-0 flex items-center justify-between gap-2">
          <div className="min-w-0 flex items-center gap-2">
            <span className="text-[13px] font-bold text-slate-100 truncate">{activeTabMeta.title}</span>
            {selEditIdx >= 0 && (
              <span className="px-1.5 py-0.5 rounded-md bg-[#181c29] border border-[#252b3d] text-[11px] font-mono text-indigo-300 tabular-nums shrink-0">
                #{selEditIdx + 1}
              </span>
            )}
          </div>
          {selEditIdx >= 0 && (
            <button
              type="button"
              onClick={syncAllState}
              className="studio-btn-secondary px-2.5 py-1 rounded-lg text-[11px] border-indigo-500/35 text-indigo-200 hover:bg-indigo-600/20 flex items-center gap-1 shrink-0"
              title={selEditIdxs.size > 1 ? `Đồng bộ cài đặt sang ${selEditIdxs.size} clip đang chọn` : 'Áp dụng cài đặt của clip hiện tại cho TẤT CẢ clip trong hàng đợi'}
            >
              <RefreshCw className="w-3 h-3" />
              <span>{selEditIdxs.size > 1 ? `Đồng bộ (${selEditIdxs.size})` : 'Đồng bộ tất cả'}</span>
            </button>
          )}
        </div>

        <div className="flex-1 min-h-0 overflow-y-auto p-3 space-y-3">
          {selEditIdx < 0 && inspectorTab !== 'export' ? (
            <div className="text-center py-10 px-4">
              <p className="text-xs text-slate-400">← Chọn một clip từ Hàng đợi bên trái để chỉnh sửa</p>
            </div>
          ) : (
            <>
              {inspectorTab === 'title' && selEditIdx >= 0 && (
                <>
                  <Section id="section-title" title="Tiêu đề & Kiểu chữ" icon={<Type className="w-3.5 h-3.5 text-amber-400" />} active={selectedLayer?.type === 'title'} defaultOpen>
                    <div>
                      <div className="flex items-center justify-between mb-1.5">
                        <label className="text-xs font-medium text-slate-300">Nội dung tiêu đề</label>
                        <button
                          type="button"
                          onClick={() => regenTitle(selEditIdx)}
                          disabled={regenningIdx === selEditIdx || selEditIdx < 0}
                          className="text-[11px] text-amber-300 hover:text-amber-200 flex items-center gap-1 px-2 py-1 rounded-lg bg-amber-500/15 hover:bg-amber-500/25 border border-amber-500/35 transition-colors disabled:opacity-40 font-semibold"
                          title="Tạo lại tiêu đề bằng Gemini AI (Xoay key & Tự động Retry)"
                        >
                          {regenningIdx === selEditIdx ? (
                            <>
                              <RefreshCw className="w-3 h-3 animate-spin" />
                              <span>Đang tạo…</span>
                            </>
                          ) : (
                            <>
                              <Sparkles className="w-3 h-3 text-amber-400" />
                              <span>Tạo lại AI Title</span>
                            </>
                          )}
                        </button>
                      </div>
                      <textarea
                        value={currentEditItem?.title || ''}
                        onChange={(e) => updateClipTitle(selEditIdx, e.target.value)}
                        onBlur={(e) => updateClipTitle(selEditIdx, e.target.value, true)}
                        rows={2}
                        className="w-full bg-[#181c29] border border-[#252b3d] focus:border-indigo-500 rounded-lg p-2 text-xs text-white outline-none resize-none leading-relaxed"
                      />

                      {currentEditItem?.title_error && (
                        <div className="mt-1.5 p-2 bg-red-950/50 border border-red-500/35 rounded-lg flex items-center justify-between gap-2">
                          <span className="text-[11px] text-red-300 truncate" title={currentEditItem.title_error_msg}>
                            ⚠️ Lỗi tạo tiêu đề: {currentEditItem.title_error_msg || 'Quota / Lỗi API'}
                          </span>
                          <button
                            type="button"
                            onClick={() => regenTitle(selEditIdx)}
                            disabled={regenningIdx === selEditIdx}
                            className="studio-btn-danger px-2.5 py-1 rounded-md text-[11px] shrink-0 flex items-center gap-1"
                          >
                            {regenningIdx === selEditIdx ? <RefreshCw className="w-3 h-3 animate-spin" /> : <span>Thử lại</span>}
                          </button>
                        </div>
                      )}

                      {currentEditItem?.suggested_titles?.length > 0 && (
                        <div className="mt-2 space-y-1.5">
                          <span className="text-[11px] text-slate-400 font-medium block">Gợi ý AI (Bấm đổi ngay):</span>
                          <div className="flex flex-col gap-1 max-h-32 overflow-y-auto pr-0.5">
                            {currentEditItem.suggested_titles.map((t, i) => (
                              <button
                                key={i}
                                type="button"
                                onClick={() => updateClipTitle(selEditIdx, t, true)}
                                className={`w-full text-left px-2.5 py-1.5 rounded-lg text-[11px] transition-colors truncate ${
                                  currentEditItem.title === t
                                    ? 'bg-indigo-600/25 border border-indigo-500/50 text-indigo-200 font-semibold'
                                    : 'bg-[#181c29] hover:bg-[#22283a] border border-[#252b3d] text-slate-300 hover:text-white'
                                }`}
                                title={t}
                              >
                                <span className="text-amber-400 font-bold mr-1.5 tabular-nums">#{i + 1}</span>
                                {t}
                              </button>
                            ))}
                          </div>
                        </div>
                      )}
                    </div>

                    <div className="grid grid-cols-2 gap-2">
                      <div>
                        <label className="text-xs text-slate-300 font-medium block mb-1">Phông chữ</label>
                        <FontPicker value={st.font_name} onChange={(v) => patchEdit({ font_name: v })} />
                      </div>
                      <Slider label="Cỡ chữ" value={st.font_size} min={18} max={100} onChange={(v) => patchEdit({ font_size: v })} unit="px" />
                    </div>
                    <div className="flex flex-wrap gap-3">
                      <Toggle label="Đậm" value={st.font_bold} onChange={(v) => patchEdit({ font_bold: v })} />
                      <Toggle label="Nghiêng" value={st.font_italic} onChange={(v) => patchEdit({ font_italic: v })} />
                      <Toggle label="CHỮ HOA" value={st.title_uppercase || false} onChange={(v) => patchEdit({ title_uppercase: v })} />
                    </div>
                    <div className="flex gap-1.5">
                      {[['left', <AlignLeft className="w-3.5 h-3.5" />], ['center', <AlignCenter className="w-3.5 h-3.5" />], ['right', <AlignRight className="w-3.5 h-3.5" />]].map(([v, ico]) => (
                        <button
                          type="button"
                          key={v}
                          onClick={() => patchEdit({ text_align: v })}
                          className={`flex-1 py-1.5 rounded-lg flex items-center justify-center transition-colors text-xs ${
                            st.text_align === v
                              ? 'bg-indigo-600 text-white'
                              : 'bg-[#181c29] border border-[#252b3d] text-slate-400 hover:text-white'
                          }`}
                        >
                          {ico}
                        </button>
                      ))}
                    </div>
                    <ColorPicker label="Màu chữ" value={st.text_color_hex} onChange={(v) => patchEdit({ text_color_hex: v, text_color: 'custom' })} presets={['#ffffff', '#ffff00', '#ff4444']} />
                    <ColorPicker label="Màu nền hộp" value={st.box_bg_color_hex} onChange={(v) => patchEdit({ box_bg_color_hex: v, box_bg_color: 'custom' })} presets={['#222222', '#000000', '#1a1a2e', '#7c3aed', '#dc2626', '#FFFFFF']} />
                    <Slider label="Độ đậm nền" value={st.box_opacity} min={0} max={100} onChange={(v) => patchEdit({ box_opacity: v })} unit="%" />

                    {st.box_opacity > 0 && (
                      <div className="space-y-2">
                        <p className="text-xs font-medium text-slate-300">Kiểu hộp nền</p>
                        <div className="grid grid-cols-3 gap-1.5">
                          {[
                            ['capcut', '✨ CapCut'],
                            ['badges', '🏷️ Từng thanh'],
                            ['frame', '⬜ Khung hộp'],
                          ].map(([v, lbl]) => (
                            <button
                              type="button"
                              key={v}
                              onClick={() => patchEdit({ box_mode: v })}
                              className={`py-1.5 px-1 rounded-lg text-[11px] font-semibold transition-colors text-center ${
                                (st.box_mode || 'capcut') === v
                                  ? 'bg-indigo-600 text-white'
                                  : 'bg-[#181c29] border border-[#252b3d] text-slate-300 hover:text-white'
                              }`}
                            >
                              {lbl}
                            </button>
                          ))}
                        </div>
                        {((st.box_mode || 'capcut') === 'capcut' || st.box_mode === 'badges') && (
                          <Slider label="Bo góc" value={st.box_radius ?? 40} min={0} max={80} onChange={(v) => patchEdit({ box_radius: v })} unit="px" />
                        )}
                      </div>
                    )}

                    <div className="flex items-center justify-between py-1.5 border-t border-[#252b3d] mt-1">
                      <span className="text-xs text-slate-200 font-medium">Viền chữ (Stroke)</span>
                      <Toggle
                        label=""
                        value={st.stroke_enabled !== false && (st.stroke_width ?? 0) > 0}
                        onChange={(v) => patchEdit({ stroke_enabled: v, stroke_width: v ? (st.stroke_width > 0 ? st.stroke_width : 2) : 0 })}
                      />
                    </div>
                    {st.stroke_enabled !== false && (st.stroke_width ?? 0) > 0 && (
                      <>
                        <Slider label="Độ dày viền" value={st.stroke_width || 2} min={1} max={10} onChange={(v) => patchEdit({ stroke_width: v, stroke_enabled: true })} unit="px" />
                        <ColorPicker label="Màu viền" value={st.stroke_color_hex || '#000000'} onChange={(v) => patchEdit({ stroke_color_hex: v })} presets={['#000000', '#ffffff', '#ff0000', '#00ff00']} />
                      </>
                    )}

                    <Slider label="Giãn chữ" value={st.letter_spacing ?? 0} min={-5} max={20} step={1} onChange={(v) => patchEdit({ letter_spacing: v })} unit="px" />
                    <Slider label="Giãn dòng" value={st.line_height ?? 1.2} min={0.8} max={2.5} step={0.05} onChange={(v) => patchEdit({ line_height: v })} />
                    <Slider label="Vị trí Y" value={st.text_y} min={0} max={1800} onChange={(v) => patchEdit({ text_y: v })} unit="px" />
                    <Slider label="Bề ngang (%)" value={st.title_wrap_pct} min={0.3} max={1.0} step={0.05} onChange={(v) => patchEdit({ title_wrap_pct: v })} />
                  </Section>

                  <Section
                    id="section-custom-text"
                    title="Chữ & Icon tự do (CapCut Text)"
                    icon={<Type className="w-3.5 h-3.5 text-cyan-400" />}
                    active={selectedLayer?.type === 'custom_text'}
                    defaultOpen={selectedLayer?.type === 'custom_text' || st.custom_texts?.length > 0}
                  >
                    <CustomTextInspector
                      customTexts={st.custom_texts || []}
                      selCustomTextIdx={selCustomTextIdx}
                      setSelCustomTextIdx={setSelCustomTextIdx}
                      onSelectLayer={selectAndFocusLayer}
                      onUpdateCustomTexts={updateCustomTexts}
                      frameW={FW}
                      frameH={FH}
                      onSyncCustomTextsToAll={() => {
                        const srcCustom = JSON.parse(JSON.stringify(st.custom_texts || []));
                        setEditQueue((prev) =>
                          prev.map((item, i) => {
                            if (i === selEditIdx) return item;
                            if (selEditIdxs.size > 1 && !selEditIdxs.has(i)) return item;
                            const cloned = JSON.parse(JSON.stringify(srcCustom));
                            post('/edit_queue/update', { index: i, patch: { custom_texts: cloned } });
                            return { ...item, state: { ...(item.state || {}), custom_texts: cloned } };
                          })
                        );
                        notify('✅ Đã đồng bộ các lớp chữ tự do sang các clip khác!');
                      }}
                      onEnableFbMockup={(val) => setFbMockupEnabled(val)}
                      currentTime={inspectorTime}
                      clipDuration={duration || 16}
                      FontPicker={FontPicker}
                      Slider={Slider}
                      Toggle={Toggle}
                      ColorPicker={ColorPicker}
                    />
                  </Section>
                </>
              )}

              {inspectorTab === 'subtitle' && selEditIdx >= 0 && (
                <Section id="section-subtitles" title="Phụ đề tự động (Subtitles)" icon={<MessageSquare className="w-3.5 h-3.5 text-emerald-400" />} active={selectedLayer?.type === 'subtitle'} defaultOpen>
                  <Toggle label="Bật phụ đề" value={st.subtitles} onChange={(v) => patchEdit({ subtitles: v })} icon={<Eye className="w-3.5 h-3.5" />} />
                  {st.subtitles && (
                    <>
                      <div className="bg-[#181c29] rounded-xl p-2.5 border border-[#252b3d] space-y-2">
                        <p className="text-[11px] text-slate-400 font-semibold uppercase tracking-wider">Công cụ bóc tách (Engine)</p>
                        <div className="flex gap-1.5">
                          {[['gemini_fallback', 'Gemini+FB'], ['gemini', 'Gemini'], ['whisper', 'Whisper']].map(([v, lbl]) => (
                            <button
                              type="button"
                              key={v}
                              onClick={() => patchEdit({ sub_engine: v })}
                              className={`flex-1 py-1.5 rounded-lg text-[11px] font-semibold transition-colors ${
                                (st.sub_engine || 'gemini_fallback') === v
                                  ? 'bg-indigo-600 text-white'
                                  : 'bg-[#12151f] border border-[#252b3d] text-slate-300 hover:text-white'
                              }`}
                            >
                              {lbl}
                            </button>
                          ))}
                        </div>
                        {(st.sub_engine || 'gemini_fallback') === 'gemini_fallback' && (
                          <p className="text-[11px] text-slate-400">Ưu tiên Gemini → tự dự phòng Whisper nếu lỗi</p>
                        )}
                      </div>

                      <div>
                        <label className="text-xs text-slate-300 font-medium block mb-1">Kiểu hiển thị</label>
                        <select
                          value={st.sub_style}
                          onChange={(e) => patchEdit({ sub_style: e.target.value })}
                          className="w-full bg-[#181c29] border border-[#252b3d] rounded-lg px-2.5 py-1.5 text-xs text-slate-100 outline-none focus:border-indigo-500"
                        >
                          <option value="Normal">Bình thường (Normal)</option>
                          <option value="Word Pop">Nhấn từng từ (Word Pop)</option>
                          <option value="Viral Bounce">🔥 Viral Bounce (TikTok/Reels)</option>
                          <option value="Highlight Line">Tô sáng cả dòng (Highlight Line)</option>
                        </select>
                      </div>

                      <div className="flex gap-2 items-center">
                        <button
                          type="button"
                          onClick={handleTranscribeSub}
                          disabled={transcribingSub}
                          className={`flex-1 flex items-center justify-center gap-1.5 py-2 px-3 rounded-xl text-xs font-semibold transition-colors ${
                            transcribingSub
                              ? 'bg-emerald-600/25 text-emerald-200 border border-emerald-500/40 cursor-wait'
                              : 'bg-emerald-600 hover:bg-emerald-500 text-white cursor-pointer'
                          }`}
                        >
                          {transcribingSub ? (
                            <>
                              <Loader2 className="w-3.5 h-3.5 animate-spin" />
                              <span>Đang bóc phụ đề…</span>
                            </>
                          ) : (
                            <>
                              <Mic className="w-3.5 h-3.5" />
                              <span>Tạo phụ đề ({st.sub_engine === 'whisper' ? 'Whisper' : 'Gemini'})</span>
                            </>
                          )}
                        </button>
                        {st.srt_content && (
                          <span className="text-[11px] font-medium text-emerald-300 bg-emerald-500/15 border border-emerald-500/35 px-2 py-1 rounded-lg shrink-0">
                            ✓ Đã có sub
                          </span>
                        )}
                      </div>

                      <div className="bg-[#181c29] rounded-xl p-2.5 border border-[#252b3d] space-y-2">
                        <p className="text-[11px] text-slate-400 font-semibold uppercase tracking-wider">Phông chữ phụ đề</p>
                        <FontPicker value={st.sub_font_name || 'arialbd'} onChange={(v) => patchEdit({ sub_font_name: v })} />
                        <div className="flex flex-wrap gap-2.5">
                          <Toggle label="CHỮ HOA" value={st.sub_uppercase || false} onChange={(v) => patchEdit({ sub_uppercase: v })} />
                          <Toggle label="Đậm" value={st.sub_bold !== false} onChange={(v) => patchEdit({ sub_bold: v })} />
                          <Toggle label="Nghiêng" value={st.sub_italic || false} onChange={(v) => patchEdit({ sub_italic: v })} />
                        </div>
                      </div>

                      <Slider label="Cỡ chữ" value={st.sub_font_size} min={18} max={140} onChange={(v) => patchEdit({ sub_font_size: v })} unit="px" />
                      <div className="grid grid-cols-2 gap-2">
                        <Slider label="Lề đáy (Y)" value={st.sub_margin_v} min={20} max={1800} onChange={(v) => patchEdit({ sub_margin_v: v })} unit="px" />
                        <Slider label="Dịch ngang (X)" value={st.sub_x ?? 0} min={-500} max={500} onChange={(v) => patchEdit({ sub_x: v })} unit="px" />
                      </div>
                      {(st.sub_x || 0) !== 0 && (
                        <div className="flex justify-end">
                          <button
                            type="button"
                            onClick={() => patchEdit({ sub_x: 0 })}
                            className="text-[11px] text-amber-300 hover:text-amber-200 underline cursor-pointer"
                          >
                            ↺ Đưa phụ đề về giữa
                          </button>
                        </div>
                      )}

                      <div className="bg-[#181c29] rounded-xl p-2.5 border border-[#252b3d] space-y-2">
                        <p className="text-[11px] text-slate-400 font-semibold uppercase tracking-wider">Nền bo chữ (CapCut)</p>
                        <Toggle label="Bật nền hộp" value={st.sub_bg_box || false} onChange={(v) => patchEdit({ sub_bg_box: v })} />
                        {st.sub_bg_box && (
                          <>
                            <ColorPicker
                              label="Màu nền hộp"
                              value={st.sub_bg_box_color || '#000000'}
                              onChange={(v) => patchEdit({ sub_bg_box_color: v })}
                              presets={['#000000', '#1a1a1a', '#FFFFFF', '#FFD700', '#FF4444', '#0033FF']}
                            />
                            <Slider label="Độ mờ nền" value={st.sub_bg_box_opacity ?? 80} min={10} max={100} onChange={(v) => patchEdit({ sub_bg_box_opacity: v })} unit="%" />
                          </>
                        )}
                      </div>

                      {st.sub_style !== 'Normal' && (
                        <>
                          <ColorPicker
                            label="Đã nói (sáng)"
                            value={st.sub_highlight_color || '#FFD700'}
                            onChange={(v) => patchEdit({ sub_highlight_color: v })}
                            presets={['#FFD700', '#FF6B35', '#00D4FF', '#FFFFFF', '#FF4444']}
                          />
                          <ColorPicker
                            label="Chưa nói (mờ)"
                            value={st.sub_dim_color || '#FFFFFF'}
                            onChange={(v) => patchEdit({ sub_dim_color: v })}
                            presets={['#FFFFFF', '#AAAAAA', '#888888', '#FFD700', '#00FF88']}
                          />
                        </>
                      )}

                      <div className="bg-[#181c29] rounded-xl p-2.5 border border-[#252b3d] space-y-1.5">
                        <div className="flex justify-between items-center">
                          <span className="text-xs text-slate-300 font-medium">⏱️ Độ trễ phụ đề (Delay)</span>
                          <span
                            className={`text-xs font-mono font-bold tabular-nums px-2 py-0.5 rounded-md ${
                              (st.sub_offset_ms || 0) < 0
                                ? 'text-sky-300 bg-sky-500/15'
                                : (st.sub_offset_ms || 0) > 0
                                  ? 'text-amber-300 bg-amber-500/15'
                                  : 'text-slate-400 bg-[#12151f]'
                            }`}
                          >
                            {(st.sub_offset_ms || 0) > 0 ? '+' : ''}
                            {st.sub_offset_ms || 0} ms
                          </span>
                        </div>
                        <input
                          type="range"
                          min={-3000}
                          max={3000}
                          step={50}
                          value={st.sub_offset_ms || 0}
                          onChange={(e) => patchEdit({ sub_offset_ms: Number(e.target.value) })}
                          className="w-full"
                        />
                        <div className="flex justify-between text-[11px] text-slate-400">
                          <span>-3s (sớm hơn)</span>
                          <button type="button" onClick={() => patchEdit({ sub_offset_ms: 0 })} className="hover:text-white underline transition-colors">
                            Đặt lại
                          </button>
                          <span>+3s (trễ hơn)</span>
                        </div>
                      </div>
                    </>
                  )}
                </Section>
              )}

              {inspectorTab === 'visual' && selEditIdx >= 0 && (
                <>
                  <div className="rounded-xl border border-[#252b3d] bg-[#12151f] p-2.5">
                    <div className="text-[11px] font-semibold text-slate-300 mb-1.5">Khung xuất video</div>
                    <div className="grid grid-cols-4 gap-1.5">
                      {[['9:16', 'Dọc'], ['16:9', 'Ngang'], ['1:1', 'Vuông'], ['4:5', 'Feed']].map(([f, label]) => {
                        const active = (FRAMES[st.frame] ? st.frame : '9:16') === f;
                        return (
                          <button
                            key={f}
                            type="button"
                            onClick={() => { if (!active) patchEdit(remapStateToFrame(st, f)); }}
                            className={`py-1.5 rounded-lg text-[11px] font-semibold flex flex-col items-center leading-tight transition-colors ${
                              active ? 'bg-indigo-600 text-white' : 'bg-[#181c29] text-slate-400 hover:text-slate-200'
                            }`}
                            title={`Xuất khung ${f} (${FRAMES[f][0]}×${FRAMES[f][1]})`}
                          >
                            <span>{f}</span>
                            <span className="text-[9px] font-normal opacity-80">{label}</span>
                          </button>
                        );
                      })}
                    </div>
                  </div>
                  <Section id="section-video" title="Biến đổi & Cắt góc Video" icon={<Move className="w-3.5 h-3.5 text-indigo-400" />} active={selectedLayer?.type === 'video'} defaultOpen>
                    <div className="flex items-center gap-2 pb-2 border-b border-[#252b3d]">
                      <button
                        type="button"
                        onClick={() => {
                          selectAndFocusLayer('video');
                          setIsCroppingVideo((p) => !p);
                        }}
                        className={`flex-1 py-2 px-2.5 rounded-xl text-xs font-semibold flex items-center justify-center gap-1.5 transition-colors ${
                          isCroppingVideo ? 'bg-amber-500 hover:bg-amber-400 text-slate-950' : 'bg-indigo-600 hover:bg-indigo-500 text-white'
                        }`}
                      >
                        <Crop className="w-3.5 h-3.5" />
                        <span>{isCroppingVideo ? '✓ Xong thao tác Crop' : 'Mở khung Cắt góc'}</span>
                      </button>
                      <button
                        type="button"
                        onClick={() => {
                          patchEdit({
                            crop_top: 0.0, crop_bottom: 0.0, crop_left: 0.0, crop_right: 0.0,
                            source_mask_top: 0.0, source_mask_bottom: 0.0,
                            video_x: 0, video_y: 0, video_w_scale: 1.0, video_h_scale: 1.0,
                          });
                          setIsCroppingVideo(false);
                        }}
                        className="studio-btn-secondary py-2 px-2.5 rounded-xl text-xs shrink-0"
                        title="Đặt lại toàn bộ vị trí và crop về mặc định"
                      >
                        ↺ Đặt lại
                      </button>
                    </div>

                    <div className="space-y-1.5">
                      <label className="text-xs text-slate-300 font-medium block">Tỉ lệ cắt góc nhanh</label>
                      <div className="grid grid-cols-5 gap-1">
                        {[
                          { label: 'Tự do', t: 0, b: 0, l: 0, r: 0 },
                          { label: '9:16', t: 0, b: 0, l: 0.22, r: 0.22 },
                          { label: '16:9', t: 0.22, b: 0.22, l: 0, r: 0 },
                          { label: '1:1', t: 0.12, b: 0.12, l: 0.12, r: 0.12 },
                          { label: '4:5', t: 0.10, b: 0.10, l: 0.18, r: 0.18 },
                        ].map((preset) => (
                          <button
                            type="button"
                            key={preset.label}
                            onClick={() => {
                              selectAndFocusLayer('video');
                              setIsCroppingVideo(true);
                              patchEdit({
                                crop_top: preset.t, crop_bottom: preset.b,
                                crop_left: preset.l, crop_right: preset.r,
                                source_mask_top: preset.t, source_mask_bottom: preset.b,
                              });
                            }}
                            className="py-1.5 px-1 bg-[#181c29] hover:bg-indigo-600/25 border border-[#252b3d] hover:border-indigo-500/60 rounded-lg text-[11px] font-mono text-slate-200 text-center transition-colors"
                          >
                            {preset.label}
                          </button>
                        ))}
                      </div>
                    </div>

                    <div className="space-y-2 pt-2 border-t border-[#252b3d]">
                      <span className="text-[11px] text-slate-400 font-semibold uppercase tracking-wider block">4 Mép cắt Video</span>
                      <div className="grid grid-cols-2 gap-2">
                        <Slider label="Trên" value={st.crop_top ?? st.source_mask_top ?? 0} min={0} max={0.45} step={0.01} onChange={(v) => patchEdit({ crop_top: v, source_mask_top: v })} />
                        <Slider label="Dưới" value={st.crop_bottom ?? st.source_mask_bottom ?? 0} min={0} max={0.45} step={0.01} onChange={(v) => patchEdit({ crop_bottom: v, source_mask_bottom: v })} />
                        <Slider label="Trái" value={st.crop_left ?? 0} min={0} max={0.45} step={0.01} onChange={(v) => patchEdit({ crop_left: v })} />
                        <Slider label="Phải" value={st.crop_right ?? 0} min={0} max={0.45} step={0.01} onChange={(v) => patchEdit({ crop_right: v })} />
                      </div>
                    </div>

                    <div className="space-y-2 pt-2 border-t border-[#252b3d]">
                      <span className="text-[11px] text-slate-400 font-semibold uppercase tracking-wider block">Vị trí &amp; Tỉ lệ phóng</span>
                      <div className="grid grid-cols-2 gap-2">
                        <Slider label="X Offset" value={st.video_x ?? 0} min={-500} max={500} onChange={(v) => patchEdit({ video_x: v })} unit="px" />
                        <Slider label="Y Offset" value={st.video_y ?? 0} min={-800} max={800} onChange={(v) => patchEdit({ video_y: v })} unit="px" />
                      </div>
                      <div className="grid grid-cols-2 gap-2">
                        <Slider label="Tỉ lệ ngang" value={st.video_w_scale ?? 1.0} min={0.5} max={2.0} step={0.01} onChange={(v) => patchEdit({ video_w_scale: v })} />
                        <Slider label="Tỉ lệ dọc" value={st.video_h_scale ?? 1.0} min={0.5} max={2.0} step={0.01} onChange={(v) => patchEdit({ video_h_scale: v })} />
                      </div>
                    </div>
                  </Section>

                  <Section title="Nền phía sau (Background)" icon={<Image className="w-3.5 h-3.5 text-sky-400" />} defaultOpen>
                    <div className="flex gap-1.5">
                      {[['blur', 'Làm mờ'], ['image', 'Ảnh'], ['video', 'Video']].map(([v, label]) => (
                        <button
                          type="button"
                          key={v}
                          onClick={() => patchEdit({ bg_type: v })}
                          className={`flex-1 py-1.5 rounded-lg text-xs font-semibold transition-colors ${
                            st.bg_type === v ? 'bg-indigo-600 text-white' : 'bg-[#181c29] border border-[#252b3d] text-slate-300 hover:text-white'
                          }`}
                        >
                          {label}
                        </button>
                      ))}
                    </div>
                    {st.bg_type === 'image' && (
                      <div className="flex gap-1.5 items-center">
                        <input
                          readOnly
                          value={st.bg_image_path ? st.bg_image_path.split(/[\\/]/).pop() : 'Chưa chọn ảnh'}
                          className="flex-1 bg-[#181c29] border border-[#252b3d] rounded-lg px-2.5 py-1.5 text-xs text-slate-300 truncate"
                        />
                        <button
                          type="button"
                          onClick={() =>
                            post('/dialog/pick_bg_image', {})
                              .then((r) => r.json())
                              .then((d) => {
                                if (d.path) {
                                  if (/\.(mp4|mov|webm|mkv|avi|ts|m4v)$/i.test(d.path)) {
                                    patchEdit({ bg_type: 'video', bg_video_path: d.path, bg_image_path: '' });
                                  } else {
                                    patchEdit({ bg_image_path: d.path });
                                  }
                                }
                              })
                          }
                          className="studio-btn-secondary px-3 py-1.5 rounded-lg text-xs"
                        >
                          Chọn…
                        </button>
                      </div>
                    )}
                    {st.bg_type === 'video' && (
                      <div className="flex gap-1.5 items-center">
                        <input
                          readOnly
                          value={st.bg_video_path ? st.bg_video_path.split(/[\\/]/).pop() : 'Chưa chọn video'}
                          className="flex-1 bg-[#181c29] border border-[#252b3d] rounded-lg px-2.5 py-1.5 text-xs text-slate-300 truncate"
                        />
                        <button
                          type="button"
                          onClick={() =>
                            post('/dialog/pick_bg_video', {})
                              .then((r) => r.json())
                              .then((d) => {
                                if (d.path) {
                                  if (/\.(jpg|jpeg|png|webp|bmp|gif)$/i.test(d.path)) {
                                    patchEdit({ bg_type: 'image', bg_image_path: d.path, bg_video_path: '' });
                                  } else {
                                    patchEdit({ bg_video_path: d.path });
                                  }
                                }
                              })
                          }
                          className="studio-btn-secondary px-3 py-1.5 rounded-lg text-xs"
                        >
                          Chọn…
                        </button>
                      </div>
                    )}
                  </Section>
                </>
              )}

              {inspectorTab === 'overlay' && selEditIdx >= 0 && (
                <>
                  <Section id="section-multitrack" title="Lớp phủ Đa tầng (Multitrack)" icon={<Layers className="w-3.5 h-3.5 text-pink-400" />} active={selectedLayer?.type === 'overlay'} defaultOpen>
                    <div className="flex items-center justify-between gap-2 mb-2">
                      <span className="text-xs text-slate-300 font-medium">Ảnh / Video Overlay</span>
                      <input type="file" ref={overlayFileInputRef} onChange={handleOverlayUpload} accept="image/*,video/*" className="hidden" />
                      <button
                        type="button"
                        onClick={() => overlayFileInputRef.current?.click()}
                        className="studio-btn-primary px-2.5 py-1 rounded-lg text-xs flex items-center gap-1"
                      >
                        <Plus className="w-3.5 h-3.5" />
                        <span>Thêm Layer</span>
                      </button>
                    </div>

                    <div
                      onDragOver={(e) => {
                        e.preventDefault();
                        e.stopPropagation();
                        e.currentTarget.classList.add('ring-2', 'ring-pink-500');
                      }}
                      onDragLeave={(e) => {
                        e.currentTarget.classList.remove('ring-2', 'ring-pink-500');
                      }}
                      onDrop={async (e) => {
                        e.preventDefault();
                        e.stopPropagation();
                        e.currentTarget.classList.remove('ring-2', 'ring-pink-500');
                        if (selEditIdx < 0) return;

                        const files = Array.from(e.dataTransfer.files || []).filter((f) => f.type.startsWith('image/') || f.type.startsWith('video/'));
                        if (files.length > 0) {
                          for (const file of files) {
                            const formData = new FormData();
                            formData.append('file', file);
                            try {
                              const res = await fetch(`${API}/overlay/upload`, { method: 'POST', body: formData });
                              if (!res.ok) throw new Error('Upload failed');
                              const data = await res.json();
                              const newOvl = {
                                id: data.id, name: data.name, path: data.path, url: data.url, type: data.type,
                                x: Math.max(0, FW / 2 - Math.round(Math.min(400, data.w || 300) / 2)),
                                y: Math.max(0, FH / 2 - Math.round(Math.min(400, data.h || 300) / 2)),
                                w: Math.min(600, data.w || 300), h: Math.min(600, data.h || 300),
                                opacity: 100, rotation: 0, start_time: 0, end_time: 0,
                                remove_bg: false, remove_bg_path: '', remove_bg_url: '', enabled: true,
                              };
                              const cur = editState?.overlays || [];
                              patchEdit({ overlays: [...cur, newOvl] });
                              setSelOverlayIdx(cur.length);
                            } catch (err) {
                              notify('Lỗi tải lớp phủ: ' + err.message, 'error');
                            }
                          }
                          return;
                        }

                        const imgUrl = e.dataTransfer.getData('text/uri-list') || e.dataTransfer.getData('text/plain');
                        if (imgUrl && (imgUrl.startsWith('http') || imgUrl.startsWith('blob:'))) {
                          try {
                            const uploadRes = await fetch(`${API}/overlay/upload_url`, {
                              method: 'POST',
                              headers: { 'Content-Type': 'application/json' },
                              body: JSON.stringify({ url: imgUrl }),
                            });
                            if (!uploadRes.ok) throw new Error('Fetch URL failed');
                            const data = await uploadRes.json();
                            const newOvl = {
                              id: data.id, name: data.name, path: data.path, url: data.url, type: data.type,
                              x: Math.max(0, FW / 2 - Math.round(Math.min(400, data.w || 300) / 2)),
                              y: Math.max(0, FH / 2 - Math.round(Math.min(400, data.h || 300) / 2)),
                              w: Math.min(600, data.w || 300), h: Math.min(600, data.h || 300),
                              opacity: 100, rotation: 0, start_time: 0, end_time: 0,
                              remove_bg: false, remove_bg_path: '', remove_bg_url: '', enabled: true,
                            };
                            const cur = editState?.overlays || [];
                            patchEdit({ overlays: [...cur, newOvl] });
                            setSelOverlayIdx(cur.length);
                          } catch (err) {
                            notify('Lỗi tải ảnh từ URL: ' + err.message, 'error');
                          }
                        }
                      }}
                      className="rounded-xl transition-shadow duration-150"
                    >
                      {!editState?.overlays || editState.overlays.length === 0 ? (
                        <div className="text-center py-4 px-3 border-2 border-dashed border-[#252b3d] rounded-xl bg-[#181c29]/50">
                          <Layers className="w-5 h-5 mx-auto mb-1 text-slate-500" />
                          <p className="text-xs text-slate-300 font-medium">Chưa có lớp phủ nào</p>
                          <p className="text-[11px] text-slate-400 mt-0.5">Kéo thả ảnh vào đây hoặc bấm &ldquo;Thêm Layer&rdquo;</p>
                        </div>
                      ) : (
                        <div className="space-y-2">
                          {editState.overlays.map((ovl, idx) => {
                            const isSel = selOverlayIdx === idx;
                            const isImg = ovl.type !== 'video';
                            return (
                              <div
                                key={ovl.id || idx}
                                onClick={() => {
                                  setSelOverlayIdx(idx);
                                  setSelBlurBoxIdx(-1);
                                }}
                                className={`p-2 rounded-xl border transition-colors cursor-pointer ${
                                  isSel ? 'bg-pink-500/10 border-pink-500/70' : 'bg-[#181c29] border-[#252b3d] hover:border-slate-500'
                                }`}
                              >
                                <div className="flex items-center gap-2">
                                  <div className="w-8 h-8 rounded-lg bg-black/80 border border-[#252b3d] flex items-center justify-center overflow-hidden shrink-0">
                                    {isImg ? (
                                      <img
                                        src={toAssetUrl(ovl.remove_bg && ovl.remove_bg_url ? ovl.remove_bg_url : ovl.url)}
                                        alt=""
                                        className="w-full h-full object-contain"
                                      />
                                    ) : (
                                      <Film className="w-4 h-4 text-pink-400" />
                                    )}
                                  </div>

                                  <div className="flex-1 min-w-0">
                                    <div className="flex items-center gap-1.5">
                                      <span className="text-xs font-semibold text-slate-100 truncate">{ovl.name || `Layer #${idx + 1}`}</span>
                                      {ovl.remove_bg && (
                                        <span className="text-[11px] font-semibold text-emerald-300 bg-emerald-500/15 border border-emerald-500/35 px-1.5 py-0.5 rounded-md leading-none">
                                          Tách nền
                                        </span>
                                      )}
                                    </div>
                                    <p className="text-[11px] text-slate-400 tabular-nums mt-0.5">
                                      {isImg ? 'Ảnh' : 'Video'} · {ovl.w}×{ovl.h}px · {ovl.opacity ?? 100}%
                                    </p>
                                  </div>

                                  <div className="flex items-center gap-1 shrink-0">
                                    <button
                                      type="button"
                                      onClick={(e) => {
                                        e.stopPropagation();
                                        const updated = editState.overlays.map((o, i) => (i === idx ? { ...o, enabled: !(o.enabled ?? true) } : o));
                                        patchEdit({ overlays: updated });
                                      }}
                                      className={`p-1.5 rounded-lg transition-colors ${
                                        ovl.enabled !== false ? 'text-cyan-400 hover:bg-cyan-500/15' : 'text-slate-500 hover:bg-[#252b3d]'
                                      }`}
                                      title={ovl.enabled !== false ? 'Ẩn layer' : 'Hiện layer'}
                                    >
                                      <Eye className="w-3.5 h-3.5" />
                                    </button>
                                    <button
                                      type="button"
                                      onClick={(e) => {
                                        e.stopPropagation();
                                        const updated = editState.overlays.filter((_, i) => i !== idx);
                                        patchEdit({ overlays: updated });
                                        if (selOverlayIdx === idx) setSelOverlayIdx(-1);
                                      }}
                                      className="p-1.5 rounded-lg text-red-400 hover:bg-red-500/15 hover:text-red-300 transition-colors"
                                      title="Xóa layer"
                                    >
                                      <Trash2 className="w-3.5 h-3.5" />
                                    </button>
                                  </div>
                                </div>

                                {isSel && (
                                  <div className="mt-2.5 pt-2.5 border-t border-[#252b3d] space-y-2.5" onClick={(e) => e.stopPropagation()}>
                                    <div className="bg-[#12151f] p-2.5 rounded-xl border border-pink-500/30 space-y-2">
                                      <div className="flex items-center justify-between">
                                        <span className="text-xs font-semibold text-pink-300 flex items-center gap-1.5">
                                          <Scissors className="w-3.5 h-3.5 text-pink-400" />
                                          <span>Tách nền AI (BiRefNet)</span>
                                        </span>
                                        {ovl.remove_bg && (
                                          <span className="text-[11px] text-emerald-300 font-semibold bg-emerald-500/15 px-1.5 py-0.5 rounded border border-emerald-500/35">
                                            ✓ Đã tách nền
                                          </span>
                                        )}
                                      </div>

                                      <div className="flex gap-1.5">
                                        <button
                                          type="button"
                                          disabled={isRemovingBg}
                                          onClick={() => handleRemoveBg(idx)}
                                          className={`flex-1 py-1.5 px-2.5 rounded-lg text-xs font-semibold flex items-center justify-center gap-1.5 transition-colors ${
                                            isRemovingBg ? 'bg-[#252b3d] text-slate-400 cursor-not-allowed' : 'bg-pink-600 hover:bg-pink-500 text-white'
                                          }`}
                                        >
                                          {isRemovingBg ? (
                                            <>
                                              <RefreshCw className="w-3.5 h-3.5 animate-spin" />
                                              <span>Đang tách nền GPU…</span>
                                            </>
                                          ) : (
                                            <>
                                              <Sparkles className="w-3.5 h-3.5" />
                                              <span>{ovl.remove_bg ? 'Tách lại nền' : 'Tách nền tự động'}</span>
                                            </>
                                          )}
                                        </button>

                                        {ovl.remove_bg && (
                                          <button
                                            type="button"
                                            onClick={() => {
                                              const updated = editState.overlays.map((o, i) => (i === idx ? { ...o, remove_bg: !o.remove_bg } : o));
                                              patchEdit({ overlays: updated });
                                            }}
                                            className="studio-btn-secondary px-2.5 py-1.5 rounded-lg text-xs"
                                          >
                                            {ovl.remove_bg ? 'Dùng ảnh gốc' : 'Dùng cutout'}
                                          </button>
                                        )}
                                      </div>
                                    </div>

                                    <Slider
                                      label="Độ mờ (Opacity)"
                                      value={ovl.opacity ?? 100}
                                      min={10}
                                      max={100}
                                      onChange={(v) => {
                                        const updated = editState.overlays.map((o, i) => (i === idx ? { ...o, opacity: v } : o));
                                        patchEdit({ overlays: updated });
                                      }}
                                      unit="%"
                                    />

                                    <div className="grid grid-cols-2 gap-2">
                                      <Slider
                                        label="Chiều rộng"
                                        value={ovl.w}
                                        min={30}
                                        max={FW}
                                        onChange={(v) => {
                                          const updated = editState.overlays.map((o, i) => (i === idx ? { ...o, w: v } : o));
                                          patchEdit({ overlays: updated });
                                        }}
                                        unit="px"
                                      />
                                      <Slider
                                        label="Chiều cao"
                                        value={ovl.h}
                                        min={30}
                                        max={FH}
                                        onChange={(v) => {
                                          const updated = editState.overlays.map((o, i) => (i === idx ? { ...o, h: v } : o));
                                          patchEdit({ overlays: updated });
                                        }}
                                        unit="px"
                                      />
                                    </div>

                                    <Slider
                                      label="Xoay (Rotation)"
                                      value={ovl.rotation ?? 0}
                                      min={-180}
                                      max={180}
                                      onChange={(v) => {
                                        const updated = editState.overlays.map((o, i) => (i === idx ? { ...o, rotation: v } : o));
                                        patchEdit({ overlays: updated });
                                      }}
                                      unit="°"
                                    />

                                    <div className="p-2.5 rounded-xl bg-[#12151f] border border-[#252b3d] space-y-2">
                                      <div className="flex items-center justify-between gap-2">
                                        <span className="text-xs font-semibold text-slate-200">⏱️ Thời gian hiển thị</span>
                                        <span
                                          className={`text-[11px] font-semibold px-2 py-0.5 rounded-md tabular-nums ${
                                            (ovl.start_time || 0) === 0 && (ovl.end_time || 0) === 0
                                              ? 'bg-indigo-500/15 text-indigo-300 border border-indigo-500/35'
                                              : 'bg-amber-500/15 text-amber-300 border border-amber-500/35'
                                          }`}
                                        >
                                          {(ovl.start_time || 0) === 0 && (ovl.end_time || 0) === 0
                                            ? 'Toàn bộ clip'
                                            : `${(ovl.start_time || 0).toFixed(1)}s → ${(ovl.end_time || 0) > 0 ? (ovl.end_time || 0).toFixed(1) + 's' : 'Hết clip'}`}
                                        </span>
                                      </div>

                                      <div
                                        className="relative h-5 bg-[#090b10] rounded-lg border border-[#252b3d] overflow-hidden cursor-pointer"
                                        title="Bấm để nhảy tới vị trí trên timeline"
                                        onClick={(e) => {
                                          const rect = e.currentTarget.getBoundingClientRect();
                                          const pct = Math.max(0, Math.min(1, (e.clientX - rect.left) / rect.width));
                                          const newT = pct * (duration || 16);
                                          setCurrentTime(newT);
                                          if (videoRef.current) videoRef.current.currentTime = newT;
                                        }}
                                      >
                                        {(() => {
                                          const totalDur = duration || 16;
                                          const startT = Math.max(0, Math.min(totalDur, ovl.start_time || 0));
                                          const endT = ovl.end_time && ovl.end_time > 0 ? Math.min(totalDur, ovl.end_time) : totalDur;
                                          const leftPct = (startT / totalDur) * 100;
                                          const widthPct = Math.max(2, ((endT - startT) / totalDur) * 100);
                                          return (
                                            <div
                                              className="absolute top-0 bottom-0 bg-pink-600/80 border-x border-white/70 flex items-center justify-center"
                                              style={{ left: `${leftPct}%`, width: `${widthPct}%` }}
                                            >
                                              <span className="text-[11px] font-semibold text-white truncate px-1 select-none tabular-nums">
                                                {startT.toFixed(0)}s–{endT.toFixed(0)}s
                                              </span>
                                            </div>
                                          );
                                        })()}
                                        <div
                                          className="absolute top-0 bottom-0 w-0.5 bg-cyan-300 pointer-events-none z-10"
                                          style={{ left: `${((inspectorTime || 0) / (duration || 16)) * 100}%` }}
                                        />
                                      </div>

                                      <div className="grid grid-cols-2 gap-2">
                                        <div>
                                          <label className="text-[11px] text-slate-400 block mb-1">Bắt đầu (s)</label>
                                          <div className="flex items-center gap-1">
                                            <input
                                              type="number"
                                              min={0}
                                              max={duration || 16}
                                              step={0.5}
                                              value={ovl.start_time ?? 0}
                                              onChange={(e) => {
                                                const val = Math.max(0, parseFloat(e.target.value) || 0);
                                                const updated = editState.overlays.map((o, i) => (i === idx ? { ...o, start_time: val } : o));
                                                patchEdit({ overlays: updated });
                                              }}
                                              className="w-full bg-[#181c29] border border-[#252b3d] rounded-lg px-2 py-1 text-xs text-white font-mono tabular-nums outline-none"
                                            />
                                            <button
                                              type="button"
                                              onClick={() => {
                                                const t = capturePlayhead();
                                                const updated = editState.overlays.map((o, i) => (i === idx ? { ...o, start_time: t } : o));
                                                patchEdit({ overlays: updated });
                                              }}
                                              className="studio-btn-secondary px-2 py-1 rounded-lg text-[11px] shrink-0"
                                              title="Lấy thời gian hiện tại của Playhead"
                                            >
                                              Lấy
                                            </button>
                                          </div>
                                        </div>

                                        <div>
                                          <label className="text-[11px] text-slate-400 block mb-1">Kết thúc (0 = hết)</label>
                                          <div className="flex items-center gap-1">
                                            <input
                                              type="number"
                                              min={0}
                                              max={duration || 16}
                                              step={0.5}
                                              value={ovl.end_time ?? 0}
                                              onChange={(e) => {
                                                const val = Math.max(0, parseFloat(e.target.value) || 0);
                                                const updated = editState.overlays.map((o, i) => (i === idx ? { ...o, end_time: val } : o));
                                                patchEdit({ overlays: updated });
                                              }}
                                              className="w-full bg-[#181c29] border border-[#252b3d] rounded-lg px-2 py-1 text-xs text-white font-mono tabular-nums outline-none"
                                            />
                                            <button
                                              type="button"
                                              onClick={() => {
                                                const t = capturePlayhead();
                                                const updated = editState.overlays.map((o, i) => (i === idx ? { ...o, end_time: t } : o));
                                                patchEdit({ overlays: updated });
                                              }}
                                              className="studio-btn-secondary px-2 py-1 rounded-lg text-[11px] shrink-0"
                                              title="Lấy thời gian hiện tại của Playhead"
                                            >
                                              Lấy
                                            </button>
                                          </div>
                                        </div>
                                      </div>

                                      <div className="grid grid-cols-4 gap-1 pt-1.5 border-t border-[#252b3d]">
                                        <button
                                          type="button"
                                          onClick={() => {
                                            const updated = editState.overlays.map((o, i) => (i === idx ? { ...o, start_time: 0, end_time: 20 } : o));
                                            patchEdit({ overlays: updated });
                                          }}
                                          className="py-1 bg-[#181c29] hover:bg-[#22283a] border border-[#252b3d] rounded-md text-[11px] font-medium text-pink-200 transition-colors"
                                          title="Chỉ hiện trong 20 giây đầu tiên"
                                        >
                                          20s đầu
                                        </button>
                                        <button
                                          type="button"
                                          onClick={() => {
                                            const updated = editState.overlays.map((o, i) => (i === idx ? { ...o, start_time: 0, end_time: 10 } : o));
                                            patchEdit({ overlays: updated });
                                          }}
                                          className="py-1 bg-[#181c29] hover:bg-[#22283a] border border-[#252b3d] rounded-md text-[11px] font-medium text-slate-200 transition-colors"
                                          title="Chỉ hiện trong 10 giây đầu tiên"
                                        >
                                          10s đầu
                                        </button>
                                        <button
                                          type="button"
                                          onClick={() => {
                                            const total = duration || 16;
                                            const updated = editState.overlays.map((o, i) =>
                                              i === idx ? { ...o, start_time: Math.max(0, total - 20), end_time: total } : o
                                            );
                                            patchEdit({ overlays: updated });
                                          }}
                                          className="py-1 bg-[#181c29] hover:bg-[#22283a] border border-[#252b3d] rounded-md text-[11px] font-medium text-slate-200 transition-colors"
                                          title="Chỉ hiện trong 20 giây cuối clip"
                                        >
                                          20s cuối
                                        </button>
                                        <button
                                          type="button"
                                          onClick={() => {
                                            const updated = editState.overlays.map((o, i) => (i === idx ? { ...o, start_time: 0, end_time: 0 } : o));
                                            patchEdit({ overlays: updated });
                                          }}
                                          className="py-1 bg-[#181c29] hover:bg-[#22283a] border border-indigo-500/40 rounded-md text-[11px] font-medium text-indigo-200 transition-colors"
                                          title="Hiện xuyên suốt toàn bộ video"
                                        >
                                          Toàn bộ
                                        </button>
                                      </div>
                                    </div>

                                    <div className="flex items-center justify-between pt-1.5 border-t border-[#252b3d]">
                                      <span className="text-xs text-slate-400">Thứ tự layer:</span>
                                      <div className="flex gap-1.5">
                                        <button
                                          type="button"
                                          disabled={idx === 0}
                                          onClick={() => {
                                            if (idx === 0) return;
                                            const arr = [...editState.overlays];
                                            [arr[idx - 1], arr[idx]] = [arr[idx], arr[idx - 1]];
                                            patchEdit({ overlays: arr });
                                            setSelOverlayIdx(idx - 1);
                                          }}
                                          className="studio-btn-secondary px-2 py-1 disabled:opacity-30 rounded-md text-[11px]"
                                        >
                                          ▲ Lên
                                        </button>
                                        <button
                                          type="button"
                                          disabled={idx === editState.overlays.length - 1}
                                          onClick={() => {
                                            if (idx === editState.overlays.length - 1) return;
                                            const arr = [...editState.overlays];
                                            [arr[idx], arr[idx + 1]] = [arr[idx + 1], arr[idx]];
                                            patchEdit({ overlays: arr });
                                            setSelOverlayIdx(idx + 1);
                                          }}
                                          className="studio-btn-secondary px-2 py-1 disabled:opacity-30 rounded-md text-[11px]"
                                        >
                                          ▼ Xuống
                                        </button>
                                      </div>
                                    </div>
                                  </div>
                                )}
                              </div>
                            );
                          })}
                        </div>
                      )}
                    </div>
                  </Section>

                  <Section id="section-blur" title="Vùng làm mờ & Xóa chữ (Blur / OCR)" icon={<Layers className="w-3.5 h-3.5 text-cyan-400" />} active={selectedLayer?.type === 'blur_box'} defaultOpen>
                    <p className="text-xs text-slate-400 leading-relaxed">
                      Bật chế độ vẽ rồi kéo thả trên khung xem trước để tạo vùng che/làm mờ logo hoặc phụ đề cứng.
                    </p>

                    <div className="grid grid-cols-3 gap-1.5">
                      {[['blur', '🫧 Làm mờ'], ['delogo', '🔍 Xóa logo'], ['inpaint', '🧹 Xóa vật thể']].map(([m, lbl]) => (
                        <button
                          type="button"
                          key={m}
                          onClick={() => setBoxMode(m)}
                          className={`py-1.5 px-1 rounded-lg text-[11px] font-semibold transition-colors ${
                            boxMode === m ? 'bg-cyan-600/25 border border-cyan-500/50 text-cyan-200' : 'bg-[#181c29] border border-[#252b3d] text-slate-300 hover:text-white'
                          }`}
                        >
                          {lbl}
                        </button>
                      ))}
                    </div>

                    <div className="flex gap-1.5">
                      <button
                        type="button"
                        onClick={() => setDrawMode(!drawMode)}
                        className={`flex-1 py-2 px-2.5 rounded-xl text-xs font-semibold transition-colors flex items-center justify-center gap-1.5 ${
                          drawMode ? 'bg-indigo-600 text-white' : 'bg-[#181c29] border border-[#252b3d] text-slate-200 hover:bg-[#22283a]'
                        }`}
                      >
                        <span>🎯</span>
                        <span>{drawMode ? 'Chế độ vẽ: ĐANG BẬT' : 'Vẽ vùng chọn'}</span>
                      </button>
                      <button
                        type="button"
                        onClick={() => patchEdit({ blur_boxes: [] })}
                        className="studio-btn-danger px-2.5 py-2 rounded-xl text-xs flex items-center gap-1"
                      >
                        <Trash2 className="w-3.5 h-3.5" />
                        <span>Xóa hết</span>
                      </button>
                    </div>

                    <div className="grid grid-cols-2 gap-1.5">
                      <button
                        type="button"
                        disabled={!currentEditItem || detectingLogo}
                        onClick={async () => {
                          if (!currentEditItem) return;
                          setDetectingLogo(true);
                          try {
                            const clipPath = currentEditItem.clip_path || currentEditItem.path || '';
                            if (!clipPath) {
                              notify('Clip chưa có đường dẫn tệp.', 'warning');
                              return;
                            }
                            const res = await post('/detect_logo', { clip_path: clipPath });
                            const r = await res.json();
                            if (res.ok && r.bbox) {
                              const newBox = r.bbox.video_rel
                                ? {
                                    x: r.bbox.x_rel, y: r.bbox.y_rel, w: r.bbox.w_rel, h: r.bbox.h_rel,
                                    video_rel: true, _vw: r.bbox._vw, _vh: r.bbox._vh,
                                    id: Date.now(), mode: boxMode || 'delogo',
                                  }
                                : { ...r.bbox, id: Date.now(), mode: boxMode || 'delogo' };
                              patchEdit({ blur_boxes: [...(st.blur_boxes || []), newBox] });
                              notify('✅ Đã phát hiện và thêm vùng che logo!');
                            } else {
                              notify(r.detail || 'Không phát hiện thấy logo tĩnh ở các góc video này.', 'warning');
                            }
                          } catch (err) {
                            console.error('Auto logo error:', err);
                            notify('Lỗi nhận diện logo: ' + (err.message || String(err)), 'error');
                          } finally {
                            setDetectingLogo(false);
                          }
                        }}
                        className="py-1.5 px-2 bg-[#181c29] hover:bg-indigo-600/20 border border-indigo-500/35 rounded-lg text-[11px] font-semibold text-indigo-200 disabled:opacity-40 transition-colors"
                      >
                        {detectingLogo ? '⏳ Đang dò…' : '🔍 Dò Logo tự động'}
                      </button>
                      <button
                        type="button"
                        disabled={!currentEditItem || detectingSubTracks}
                        onClick={async () => {
                          if (!currentEditItem || selEditIdx < 0) return;
                          setDetectingSubTracks(true);
                          try {
                            const res = await post('/detect_subtitle_tracks', { clip_path: currentEditItem.clip_path });
                            const r = await res.json();
                            if (r.device) setOcrInfo({ device: r.device, is_gpu: r.device.includes('GPU') });
                            if (r.tracks && r.tracks.length > 0) {
                              const newBoxes = r.tracks.map((tr) => ({
                                id: Date.now() + Math.random(),
                                x: tr.bbox.x, y: tr.bbox.y, w: tr.bbox.w, h: tr.bbox.h,
                                mode: boxMode || 'delogo',
                                start_time: tr.start, end_time: tr.end,
                              }));
                              const targetIdx = selEditIdx;
                              setEditQueue((prev) =>
                                prev.map((item, i) => {
                                  if (i !== targetIdx) return item;
                                  const cur = item.state?.blur_boxes || [];
                                  const updated = [...cur, ...newBoxes];
                                  post('/edit_queue/update', { index: targetIdx, patch: { blur_boxes: updated } });
                                  return { ...item, state: { ...item.state, blur_boxes: updated } };
                                })
                              );
                              notify(`✨ RapidOCR đã phát hiện ${r.tracks.length} đoạn phụ đề cứng!`);
                            } else {
                              notify('Không phát hiện phụ đề cứng trên video này.', 'warning');
                            }
                          } catch (err) {
                            console.error('Subtitle detection error:', err);
                            notify('Quét phụ đề OCR thất bại.', 'error');
                          } finally {
                            setDetectingSubTracks(false);
                          }
                        }}
                        className="py-1.5 px-2 bg-[#181c29] hover:bg-emerald-600/20 border border-emerald-500/35 rounded-lg text-[11px] font-semibold text-emerald-200 disabled:opacity-40 transition-colors"
                      >
                        {detectingSubTracks ? '⏳ Đang quét…' : `✨ Quét Sub (${ocrInfo.is_gpu ? 'GPU' : 'CPU'})`}
                      </button>
                    </div>

                    {bulkSubJob ? (
                      <div className="w-full rounded-xl border border-indigo-500/40 bg-[#181c29] p-2.5 space-y-2">
                        <div className="flex items-center justify-between">
                          <span className="text-xs font-semibold text-indigo-200 flex items-center gap-1.5">
                            <span>Quét Sub hàng loạt</span>
                            <span className="text-[11px] px-1.5 py-0.5 bg-emerald-500/15 text-emerald-300 border border-emerald-500/35 rounded font-mono">
                              {bulkSubJob.device || (ocrInfo.is_gpu ? 'GPU' : 'CPU')}
                            </span>
                          </span>
                          <span className="text-xs font-mono text-indigo-300 tabular-nums">
                            {bulkSubJob.done}/{bulkSubJob.total}
                          </span>
                        </div>
                        <div className="w-full h-1.5 bg-[#12151f] rounded-full overflow-hidden">
                          <div
                            className="h-full bg-indigo-500 transition-[width] duration-300 rounded-full"
                            style={{ width: `${bulkSubJob.total > 0 ? (bulkSubJob.done / bulkSubJob.total) * 100 : 0}%` }}
                          />
                        </div>
                        {(bulkSubJob.current_clips || []).length > 0 && (
                          <div className="space-y-0.5">
                            {(bulkSubJob.current_clips || []).map((name) => (
                              <p key={name} className="text-[11px] text-slate-400 truncate">
                                ⚙ {name}
                              </p>
                            ))}
                          </div>
                        )}
                        {Object.keys(bulkSubJob.errors || {}).length > 0 && (
                          <p className="text-[11px] text-red-400">⚠ {Object.keys(bulkSubJob.errors).length} lỗi</p>
                        )}
                        {bulkSubJob.status === 'done' && (
                          <div className="flex gap-1.5">
                            <button
                              type="button"
                              onClick={() => {
                                fetch(`${API}/edit_queue`)
                                  .then((r) => r.json())
                                  .then((data) => {
                                    const serverClips = data.clips || [];
                                    if (serverClips.length > 0) setEditQueue(serverClips);
                                  })
                                  .catch(() => {});
                                setBulkSubJob(null);
                                clearInterval(bulkSubPollRef.current);
                              }}
                              className="flex-1 text-xs py-1 rounded-lg bg-emerald-600 hover:bg-emerald-500 text-white font-semibold transition-colors"
                            >
                              ✅ Áp dụng &amp; Đóng
                            </button>
                            <button
                              type="button"
                              onClick={() => {
                                setBulkSubJob(null);
                                clearInterval(bulkSubPollRef.current);
                              }}
                              className="studio-btn-secondary text-xs px-2.5 py-1 rounded-lg"
                            >
                              Đóng
                            </button>
                          </div>
                        )}
                      </div>
                    ) : (
                      <button
                        type="button"
                        disabled={editQueue.length === 0 || detectingSubTracks}
                        onClick={async () => {
                          if (editQueue.length === 0) return;
                          const clipPaths = editQueue.map((item) => item.clip_path || item.path).filter(Boolean);
                          try {
                            const res = await post('/detect_subtitle_tracks_bulk', {
                              clip_paths: clipPaths,
                              box_mode: boxMode || 'delogo',
                            });
                            const { job_id } = await res.json();
                            setBulkSubJob({ jobId: job_id, status: 'running', total: clipPaths.length, done: 0, current_clip: '', errors: {} });
                            bulkSubPollRef.current = setInterval(async () => {
                              try {
                                const s = await fetch(`${API}/detect_subtitle_tracks_bulk/${job_id}`).then((r) => r.json());
                                if (s && s.device) setOcrInfo({ device: s.device, is_gpu: s.device.includes('GPU') });
                                setBulkSubJob((prev) => (prev?.jobId === job_id ? { ...s, jobId: job_id } : prev));
                                if (s.status === 'done') clearInterval(bulkSubPollRef.current);
                              } catch {}
                            }, 1500);
                          } catch (err) {
                            notify('Quét phụ đề hàng loạt thất bại: ' + err.message, 'error');
                          }
                        }}
                        className="studio-btn-secondary w-full py-2 px-3 rounded-xl border-indigo-500/35 text-xs text-indigo-200 hover:bg-indigo-600/20 disabled:opacity-40 flex items-center justify-center gap-2"
                      >
                        <span>🤖 Quét phụ đề cứng tất cả ({editQueue.length} clip)</span>
                        <span className={`text-[11px] px-1.5 py-0.5 rounded font-mono ${ocrInfo.is_gpu ? 'bg-emerald-500/15 text-emerald-300' : 'bg-[#12151f] text-slate-400'}`}>
                          {ocrInfo.is_gpu ? '⚡ GPU' : 'CPU'}
                        </span>
                      </button>
                    )}

                    <div className="bg-[#181c29] border border-[#252b3d] rounded-xl p-1.5 max-h-32 overflow-y-auto space-y-1">
                      {(st.blur_boxes || []).length === 0 ? (
                        <p className="text-xs text-slate-500 text-center py-2 italic">Chưa có vùng làm mờ nào</p>
                      ) : (
                        (st.blur_boxes || []).map((b, idx) => (
                          <div
                            key={b.id || idx}
                            onClick={() => setSelBlurBoxIdx(idx)}
                            className={`flex items-center justify-between px-2 py-1.5 rounded-lg text-[11px] font-mono cursor-pointer transition-colors ${
                              selBlurBoxIdx === idx ? 'bg-indigo-600/25 border border-indigo-500/50 text-white' : 'text-slate-300 hover:bg-[#22283a]'
                            }`}
                          >
                            <span className="truncate tabular-nums">
                              {b.mode === 'delogo' ? '🔍' : b.mode === 'inpaint' ? '🧹' : '🫧'} #{idx + 1} [{b.x},{b.y} {b.w}×{b.h}]
                              {((b.start_time !== undefined && b.start_time >= 0) || (b.end_time !== undefined && b.end_time > 0)) && (
                                <span
                                  className={`font-semibold ml-1.5 px-1 py-0.5 rounded text-[11px] ${
                                    inspectorTime >= (b.start_time || 0) && inspectorTime <= (b.end_time || 9999)
                                      ? 'text-amber-300 bg-amber-500/15'
                                      : 'text-slate-400 bg-[#12151f]'
                                  }`}
                                >
                                  {(b.start_time || 0).toFixed(1)}s–{(b.end_time || 0).toFixed(1)}s
                                </span>
                              )}
                              {b.tracked && <span className="text-emerald-400 ml-1">🎯</span>}
                            </span>
                            <div className="flex items-center gap-1 shrink-0">
                              <button
                                type="button"
                                onClick={(e) => {
                                  e.stopPropagation();
                                  const cycle = { blur: 'delogo', delogo: 'inpaint', inpaint: 'blur' };
                                  const updated = (st.blur_boxes || []).map((box, i) =>
                                    i === idx ? { ...box, mode: cycle[box.mode] || 'blur' } : box
                                  );
                                  patchEdit({ blur_boxes: updated });
                                }}
                                className="text-slate-400 hover:text-cyan-300 p-1 text-xs"
                                title="Đổi chế độ: làm mờ / xóa logo / xóa vật thể"
                              >
                                🔄
                              </button>
                              <button
                                type="button"
                                onClick={(e) => {
                                  e.stopPropagation();
                                  patchEdit({ blur_boxes: (st.blur_boxes || []).filter((_, i) => i !== idx) });
                                  if (selBlurBoxIdx === idx) setSelBlurBoxIdx(-1);
                                }}
                                className="text-slate-400 hover:text-red-400 p-1 text-xs font-bold"
                              >
                                ×
                              </button>
                            </div>
                          </div>
                        ))
                      )}
                    </div>

                    <div className="flex gap-1.5 justify-between">
                      <button
                        type="button"
                        onClick={() => {
                          if (selBlurBoxIdx >= 0 && st.blur_boxes) {
                            patchEdit({ blur_boxes: st.blur_boxes.filter((_, i) => i !== selBlurBoxIdx) });
                            setSelBlurBoxIdx(-1);
                          }
                        }}
                        disabled={selBlurBoxIdx < 0}
                        className="studio-btn-secondary px-2.5 py-1.5 disabled:opacity-40 rounded-lg text-xs"
                      >
                        Xóa vùng chọn
                      </button>

                      <button
                        type="button"
                        disabled={selBlurBoxIdx < 0 || !currentEditItem}
                        onClick={async () => {
                          const box = (st.blur_boxes || [])[selBlurBoxIdx];
                          if (!box || !currentEditItem) return;
                          const startSec = videoRef.current?.currentTime || 0;
                          const clipPath = currentEditItem.clip_path || currentEditItem.path || '';
                          if (!clipPath) {
                            notify('❌ Không tìm thấy đường dẫn clip.', 'error');
                            return;
                          }
                          const ok = await openConfirm({
                            title: 'Bám vật thể tự động (Track Object)',
                            message: `Theo dõi vùng #${selBlurBoxIdx + 1} (${box.w}×${box.h}px) từ mốc ${startSec.toFixed(1)}s?\nQuá trình mất khoảng 10–60 giây tùy độ dài video.`,
                            confirmLabel: 'Bắt đầu theo dõi',
                          });
                          if (!ok) return;
                          try {
                            const resp = await post('/track_object', {
                              clip_path: clipPath,
                              bbox: { x: box.x, y: box.y, w: box.w, h: box.h },
                              start_time: startSec,
                            });
                            const r = await resp.json();
                            if (r.track_file) {
                              const updated = (st.blur_boxes || []).map((b, i) =>
                                i === selBlurBoxIdx ? { ...b, tracked: true, track_file: r.track_file } : b
                              );
                              patchEdit({ blur_boxes: updated });
                              notify(`✅ Đã bám theo ${r.frame_count} khung hình!`);
                            } else {
                              const errMsg = r.error || r.detail || JSON.stringify(r);
                              notify('❌ Tracking thất bại: ' + errMsg, 'error');
                            }
                          } catch (e) {
                            notify('Lỗi tracking: ' + e.message, 'error');
                          }
                        }}
                        className={`px-2.5 py-1.5 border rounded-lg text-xs font-semibold transition-colors flex items-center gap-1 ${
                          selBlurBoxIdx >= 0 && currentEditItem
                            ? 'bg-emerald-500/15 hover:bg-emerald-500/25 border-emerald-500/40 text-emerald-200'
                            : 'bg-[#181c29] border-[#252b3d] text-slate-500 cursor-not-allowed opacity-40'
                        }`}
                      >
                        🎯 Bám vật thể
                      </button>
                    </div>

                    {(st.blur_boxes || []).some((b) => b.mode === 'inpaint') && (
                      <div>
                        {inpaintJob && inpaintJob.status === 'running' ? (
                          <div className="w-full rounded-xl bg-[#181c29] border border-amber-500/40 p-2.5 space-y-1.5">
                            <div className="flex items-center justify-between text-xs font-semibold text-amber-300">
                              <span>🧹 Đang xóa vật thể…</span>
                              <span className="tabular-nums">{Math.round((inpaintJob.pct || 0) * 100)}%</span>
                            </div>
                            <div className="w-full h-1.5 bg-[#12151f] rounded-full overflow-hidden">
                              <div className="h-full bg-amber-500 transition-[width] duration-500" style={{ width: `${Math.round((inpaintJob.pct || 0) * 100)}%` }} />
                            </div>
                            <p className="text-[11px] text-slate-400 truncate">{inpaintJob.msg}</p>
                          </div>
                        ) : inpaintJob && inpaintJob.status === 'done' ? (
                          <div className="w-full rounded-xl bg-emerald-500/10 border border-emerald-500/35 p-2.5">
                            <p className="text-xs text-emerald-300 font-semibold">✅ Đã xóa vật thể xong!</p>
                            <p className="text-[11px] text-slate-400 truncate">{inpaintJob.output_path}</p>
                            <button type="button" onClick={() => setInpaintJob(null)} className="mt-1 text-[11px] text-slate-300 hover:text-white underline">
                              Đóng
                            </button>
                          </div>
                        ) : inpaintJob && inpaintJob.status === 'error' ? (
                          <div className="w-full rounded-xl bg-red-500/10 border border-red-500/35 p-2.5">
                            <p className="text-xs text-red-300 font-semibold">❌ Lỗi xóa vật thể</p>
                            <p className="text-[11px] text-slate-400 truncate">{inpaintJob.error}</p>
                            <button type="button" onClick={() => setInpaintJob(null)} className="mt-1 text-[11px] text-slate-300 hover:text-white underline">
                              Đóng
                            </button>
                          </div>
                        ) : (
                          <button
                            type="button"
                            disabled={!currentEditItem}
                            onClick={async () => {
                              if (!currentEditItem) return;
                              const boxes = (st.blur_boxes || []).filter((b) => b.mode === 'inpaint');
                              if (!boxes.length) {
                                notify('Không tìm thấy vùng inpaint nào.', 'warning');
                                return;
                              }
                              const ok = await openConfirm({
                                title: 'AI Xóa vật thể (ProPainter)',
                                message: `Xử lý ${boxes.length} vùng xóa vật thể bằng GPU ProPainter cho:\n${currentEditItem.clip_path}\n\nFile mới (_inpainted) sẽ được lưu cạnh file gốc.`,
                                confirmLabel: 'Chạy AI Xóa vật thể',
                              });
                              if (!ok) return;
                              try {
                                const res = await post('/inpaint_object', {
                                  clip_path: currentEditItem.clip_path,
                                  blur_boxes: boxes,
                                });
                                const r = await res.json();
                                if (!r.job_id) {
                                  notify('Không thể khởi chạy: ' + (r.error || r.detail || 'unknown'), 'error');
                                  return;
                                }
                                setInpaintJob({ jobId: r.job_id, status: 'running', pct: 0, msg: 'Đang khởi tạo ProPainter…' });
                                const poll = async () => {
                                  try {
                                    const s = await fetch(`${API}/inpaint_status/${r.job_id}`).then((x) => x.json());
                                    setInpaintJob((prev) => (prev?.jobId === r.job_id ? { ...prev, ...s, jobId: r.job_id } : prev));
                                    if (s.status === 'running') setTimeout(poll, 2000);
                                  } catch {
                                    setTimeout(poll, 3000);
                                  }
                                };
                                setTimeout(poll, 2000);
                              } catch (e) {
                                notify('Lỗi: ' + e.message, 'error');
                              }
                            }}
                            className="w-full py-2 bg-amber-500/15 hover:bg-amber-500/25 border border-amber-500/40 rounded-xl text-xs font-semibold text-amber-200 disabled:opacity-40 transition-colors flex items-center justify-center gap-1.5"
                          >
                            🧹 AI Xóa vật thể
                          </button>
                        )}
                      </div>
                    )}
                  </Section>
                </>
              )}

              {inspectorTab === 'audio' && selEditIdx >= 0 && (
                <>
                  <Section title="Âm thanh & Lồng tiếng" icon={<Volume2 className="w-3.5 h-3.5 text-emerald-400" />} defaultOpen>
                    <input type="file" ref={audioFileInputRef} onChange={handleAudioUpload} accept="audio/*,video/*" className="hidden" />

                    {!st.custom_audio_path ? (
                      <div className="text-center py-4 px-3 border-2 border-dashed border-[#252b3d] rounded-xl bg-[#181c29]/50 hover:border-emerald-500/40 transition-colors">
                        <Music className="w-5 h-5 mx-auto mb-1.5 text-emerald-400" />
                        <p className="text-xs text-slate-300 mb-2">Chưa có âm thanh ngoài (Đang dùng tiếng gốc)</p>
                        <button
                          type="button"
                          onClick={() => audioFileInputRef.current?.click()}
                          className="px-3 py-1.5 bg-emerald-600 hover:bg-emerald-500 text-white rounded-lg text-xs font-semibold inline-flex items-center gap-1.5 transition-colors"
                        >
                          <Plus className="w-3.5 h-3.5" />
                          <span>Thêm Audio / Video lồng tiếng</span>
                        </button>
                      </div>
                    ) : (
                      <div className="space-y-2.5 bg-[#181c29] border border-emerald-500/35 rounded-xl p-2.5">
                        <div className="flex items-center justify-between gap-2">
                          <div className="flex items-center gap-2 min-w-0">
                            <div className="w-7 h-7 rounded-lg bg-emerald-500/15 border border-emerald-500/35 flex items-center justify-center shrink-0">
                              <Volume2 className="w-3.5 h-3.5 text-emerald-300" />
                            </div>
                            <div className="min-w-0">
                              <p className="text-xs font-semibold text-emerald-200 truncate">{st.custom_audio_name || 'custom_audio.m4a'}</p>
                              <p className="text-[11px] text-emerald-400 font-mono tabular-nums">{st.custom_audio_dur}s</p>
                            </div>
                          </div>
                          <div className="flex items-center gap-1 shrink-0">
                            <button
                              type="button"
                              onClick={() => audioFileInputRef.current?.click()}
                              className="studio-btn-secondary px-2.5 py-1 rounded-lg text-[11px]"
                              title="Đổi audio khác"
                            >
                              Đổi
                            </button>
                            <button
                              type="button"
                              onClick={() =>
                                patchEdit({ custom_audio_path: '', custom_audio_name: '', custom_audio_url: '', custom_audio_dur: 0, orig_volume: 100 })
                              }
                              className="p-1.5 rounded-lg text-red-400 hover:bg-red-500/15 transition-colors"
                              title="Gỡ bỏ audio ngoài"
                            >
                              <Trash2 className="w-3.5 h-3.5" />
                            </button>
                          </div>
                        </div>

                        <div className="p-2.5 rounded-lg bg-[#12151f] border border-[#252b3d] space-y-1.5">
                          <div className="flex items-center justify-between text-xs text-emerald-300 font-semibold">
                            <span>✂️ Kéo cắt trên Timeline</span>
                            <span className="text-[11px] font-mono bg-emerald-500/15 text-emerald-200 px-1.5 py-0.5 rounded">Tự bù màn đen</span>
                          </div>
                          <p className="text-[11px] text-slate-400 leading-relaxed">
                            Kéo tay nắm 2 đầu trên Timeline bên dưới để cắt đầu/đuôi. Nếu audio dài hơn video sẽ tự giữ màn đen khi xuất.
                          </p>
                          <div className="flex items-center justify-between text-[11px] text-slate-300 font-mono tabular-nums pt-1 border-t border-[#252b3d]">
                            <span>Cắt đầu: {(st.custom_audio_trim_start || 0).toFixed(1)}s</span>
                            <span>Độ dài: {(st.custom_audio_trim_dur > 0 ? st.custom_audio_trim_dur : st.custom_audio_dur || 0).toFixed(1)}s</span>
                            {((st.custom_audio_trim_start || 0) > 0 ||
                              (st.custom_audio_trim_dur > 0 && st.custom_audio_trim_dur < (st.custom_audio_dur || 0)) ||
                              (st.custom_audio_offset || 0) !== 0) && (
                              <button
                                type="button"
                                onClick={() => patchEdit({ custom_audio_trim_start: 0, custom_audio_trim_dur: st.custom_audio_dur, custom_audio_offset: 0 })}
                                className="text-amber-300 hover:text-amber-200 underline"
                              >
                                ↺ Đặt lại
                              </button>
                            )}
                          </div>
                        </div>

                        <div className="space-y-1.5 pt-1 border-t border-[#252b3d]">
                          <Slider label="Tiếng video gốc" value={st.orig_volume ?? 0} min={0} max={100} onChange={(v) => patchEdit({ orig_volume: v })} unit="%" />
                          <Slider label="Tiếng lồng ngoài" value={st.custom_volume ?? 100} min={0} max={200} onChange={(v) => patchEdit({ custom_volume: v })} unit="%" />
                          <Slider label="Độ lệch bắt đầu" value={st.custom_audio_offset ?? 0} min={-30} max={30} step={0.1} onChange={(v) => patchEdit({ custom_audio_offset: v })} unit="s" />
                        </div>
                      </div>
                    )}
                  </Section>

                  <Section title="Bảo vệ bản quyền (Deep Evasion)" icon={<Shield className="w-3.5 h-3.5 text-emerald-400" />} defaultOpen>
                    <Toggle label="Đổi mã MD5 tự động" value={st.change_md5 ?? true} onChange={(v) => patchEdit({ change_md5: v })} icon={<Shield className="w-3.5 h-3.5 text-indigo-400" />} />
                    <Toggle label="Chỉnh màu (Color Grade)" value={st.color_grade} onChange={(v) => patchEdit({ color_grade: v })} icon={<Palette className="w-3.5 h-3.5" />} />
                    <Toggle label="Lật ngang (Flip H)" value={st.flip_h} onChange={(v) => patchEdit({ flip_h: v })} icon={<FlipHorizontal className="w-3.5 h-3.5" />} />
                    <Toggle label="Lật dọc (Flip V)" value={st.flip_v} onChange={(v) => patchEdit({ flip_v: v })} icon={<FlipVertical className="w-3.5 h-3.5" />} />
                    <Toggle label="Xoay nhẹ 1.2°" value={st.micro_rotate} onChange={(v) => patchEdit({ micro_rotate: v })} icon={<RotateCw className="w-3.5 h-3.5" />} />
                    <Toggle label="Tối góc 3D (Vignette)" value={st.vignette} onChange={(v) => patchEdit({ vignette: v })} icon={<Layers className="w-3.5 h-3.5" />} />
                    {st.vignette && <Slider label="Cường độ tối góc" value={st.vignette_strength ?? 50} min={5} max={100} onChange={(v) => patchEdit({ vignette_strength: v })} unit="%" />}

                    <Toggle label="Phóng thông minh 2%" value={st.smart_zoom} onChange={(v) => patchEdit({ smart_zoom: v })} icon={<Move className="w-3.5 h-3.5" />} />
                    <Slider label="Dịch tông màu (Hue)" value={st.hue_shift} min={-180} max={180} onChange={(v) => patchEdit({ hue_shift: v })} unit="°" />
                    <Slider label="Độ bão hòa (Saturation)" value={st.saturation} min={0.5} max={2.0} step={0.05} onChange={(v) => patchEdit({ saturation: v })} />

                    <div className={`rounded-lg transition-colors ${st.add_grain ? 'bg-amber-500/10 border border-amber-500/25 px-2 py-1' : ''}`}>
                      <Toggle label="Nhiễu hạt phim (Film Grain)" value={st.add_grain} onChange={(v) => patchEdit({ add_grain: v })} icon={<Droplets className={`w-3.5 h-3.5 ${st.add_grain ? 'text-amber-400' : ''}`} />} />
                      {st.add_grain && (
                        <div className="flex items-center gap-1.5 pl-5 mt-1">
                          <span className="w-1.5 h-1.5 rounded-full bg-amber-400" />
                          <span className="text-[11px] text-amber-300 font-mono">GRAIN ×{st.grain_strength || 3} · xem trước trực tiếp</span>
                        </div>
                      )}
                    </div>
                    {st.add_grain && <Slider label="Độ mạnh hạt" value={st.grain_strength} min={1} max={10} onChange={(v) => patchEdit({ grain_strength: v })} />}

                    <div className={`rounded-lg transition-colors ${st.speed_tweak ? 'bg-amber-500/10 border border-amber-500/25 px-2 py-1' : ''}`}>
                      <Toggle label="Tốc độ ±2% (Speed)" value={st.speed_tweak} onChange={(v) => patchEdit({ speed_tweak: v })} icon={<Zap className="w-3.5 h-3.5 text-amber-400" />} />
                      {st.speed_tweak && (
                        <div className="flex items-center gap-1.5 pl-5 mt-1">
                          <span className="w-1.5 h-1.5 rounded-full bg-amber-400" />
                          <span className="text-[11px] text-amber-300 font-mono">1.0204× · phát thử trực tiếp</span>
                        </div>
                      )}
                    </div>

                    <div className={`rounded-lg transition-colors ${st.audio_pitch ? 'bg-emerald-500/10 border border-emerald-500/25 px-2 py-1' : ''}`}>
                      <Toggle label="Đổi cao độ ±3% (Audio Pitch)" value={st.audio_pitch} onChange={(v) => patchEdit({ audio_pitch: v })} icon={<Zap className="w-3.5 h-3.5 text-emerald-400" />} />
                      {st.audio_pitch && (
                        <div className="flex items-center gap-1.5 pl-5 mt-1">
                          <span className="w-1.5 h-1.5 rounded-full bg-emerald-400" />
                          <span className="text-[11px] text-emerald-300 font-mono">+3% pitch · áp dụng khi xuất</span>
                        </div>
                      )}
                    </div>

                    <div className={`rounded-lg transition-colors ${st.audio_eq ? 'bg-cyan-500/10 border border-cyan-500/25 px-2 py-1' : ''}`}>
                      <Toggle label="Bộ lọc tần số âm thanh (EQ)" value={st.audio_eq} onChange={(v) => patchEdit({ audio_eq: v })} icon={<Zap className="w-3.5 h-3.5 text-cyan-400" />} />
                      {st.audio_eq && (
                        <div className="flex items-center gap-1.5 pl-5 mt-1">
                          <span className="w-1.5 h-1.5 rounded-full bg-cyan-400" />
                          <span className="text-[11px] text-cyan-300 font-mono">EQ + highpass + lowpass · khi xuất</span>
                        </div>
                      )}
                    </div>
                  </Section>
                </>
              )}

              {inspectorTab === 'export' && (
                <>
                  {selEditIdx >= 0 && (
                    <div className="p-3 rounded-xl bg-[#181c29] border border-[#252b3d] space-y-2">
                      <div className="flex items-center justify-between gap-2">
                        <span className="text-xs font-semibold text-indigo-300">🎨 Bộ cài đặt mẫu (Style Presets)</span>
                        <span className="text-[11px] text-slate-400">Ctrl+Z = hoàn tác</span>
                      </div>
                      <div className="flex gap-1.5">
                        <input
                          value={editPresetName}
                          onChange={(e) => setEditPresetName(e.target.value)}
                          onKeyDown={(e) => e.key === 'Enter' && saveEditPreset()}
                          placeholder="Tên preset mới…"
                          className="flex-1 bg-[#12151f] border border-[#252b3d] focus:border-indigo-500 rounded-lg px-2.5 py-1.5 text-xs text-white placeholder-slate-500 outline-none"
                        />
                        <button
                          type="button"
                          onClick={saveEditPreset}
                          className="studio-btn-primary px-3 py-1.5 rounded-lg text-xs"
                          title="Lưu cấu hình hiện tại thành preset"
                        >
                          Lưu
                        </button>
                      </div>
                      {editPresets.length === 0 ? (
                        <p className="text-[11px] text-slate-400 text-center py-1">Chưa có preset nào được lưu</p>
                      ) : (
                        <div className="flex flex-col gap-1 max-h-32 overflow-y-auto">
                          {editPresets.map((name) => (
                            <div key={name} className="flex items-center gap-1 group">
                              <button
                                type="button"
                                onClick={() => loadEditPreset(name)}
                                className="flex-1 text-left px-2.5 py-1.5 rounded-lg text-xs text-slate-200 bg-[#12151f] border border-[#252b3d] hover:border-indigo-500/50 hover:text-indigo-200 transition-colors truncate"
                                title={`Áp dụng preset: ${name}`}
                              >
                                📋 {name}
                              </button>
                              <button
                                type="button"
                                onClick={() => delEditPreset(name)}
                                className="w-7 h-7 flex items-center justify-center rounded-lg bg-[#12151f] hover:bg-red-600/30 border border-[#252b3d] text-slate-400 hover:text-red-300 text-sm font-bold transition-colors shrink-0"
                                title="Xóa preset"
                              >
                                ×
                              </button>
                            </div>
                          ))}
                        </div>
                      )}
                    </div>
                  )}

                  <Section title="Cài đặt xuất video" icon={<Settings className="w-3.5 h-3.5 text-slate-300" />} defaultOpen>
                    <div className="flex gap-1.5 items-center">
                      <input
                        readOnly
                        value={config.output_folder || 'Mặc định'}
                        onClick={() => openOutput()}
                        className="flex-1 bg-[#181c29] border border-[#252b3d] rounded-lg px-2.5 py-1.5 text-xs text-indigo-300 truncate cursor-pointer hover:border-indigo-500/50"
                        title="Bấm để mở thư mục trong Windows Explorer"
                      />
                      <button
                        type="button"
                        onClick={() => openOutput()}
                        className="studio-btn-secondary p-2 rounded-lg text-amber-400 shrink-0"
                        title="Mở thư mục xuất"
                      >
                        <FolderOpen className="w-3.5 h-3.5" />
                      </button>
                      <button
                        type="button"
                        onClick={pickFolder}
                        className="studio-btn-primary px-2.5 py-1.5 rounded-lg text-xs shrink-0"
                        title="Đổi thư mục xuất"
                      >
                        Chọn…
                      </button>
                    </div>
                    <div className="grid grid-cols-2 gap-2">
                      {[
                        ['Chất lượng xuất', 'export_resolution', [['1080x1920', '1080p (nét nhất)'], ['720x1280', '720p'], ['540x960', '540p (nhẹ nhất)']]],
                        [
                          'Bộ mã hóa (Encoder)',
                          'export_encoder',
                          (encoders.length ? encoders : ['libx264']).map((e) => [
                            e,
                            {
                              h264_nvenc: '🚀 NVIDIA H.264 (GPU)',
                              hevc_nvenc: '🚀 NVIDIA HEVC (GPU)',
                              h264_qsv: '🚀 Intel QSV H.264 (GPU)',
                              hevc_qsv: '🚀 Intel QSV HEVC (GPU)',
                              h264_amf: '🚀 AMD AMF H.264 (GPU)',
                              hevc_amf: '🚀 AMD AMF HEVC (GPU)',
                              h264_mf: '🚀 Windows MF (GPU)',
                              libx264: '💻 CPU (libx264)',
                              libx265: '💻 CPU (libx265)',
                            }[e] || e,
                          ]),
                        ],
                        ['Tốc độ nén', 'export_preset', [['ultrafast', 'Rất nhanh'], ['fast', 'Nhanh'], ['medium', 'Cân bằng'], ['slow', 'Chậm (nén tốt)']]],
                      ].map(([label, key, opts]) => (
                        <div key={key}>
                          <label className="text-[11px] text-slate-400 block mb-1">{label}</label>
                          <select
                            value={config[key]}
                            onChange={(e) => updateCfg({ [key]: e.target.value })}
                            className="w-full bg-[#181c29] border border-[#252b3d] rounded-lg px-2 py-1.5 text-xs text-slate-100 outline-none focus:border-indigo-500"
                          >
                            {opts.map(([v, l]) => (
                              <option key={v} value={v}>
                                {l}
                              </option>
                            ))}
                          </select>
                        </div>
                      ))}
                      <div>
                        <label className="text-[11px] text-slate-400 block mb-1">Khung hình (FPS)</label>
                        <select
                          value={config.export_fps ?? ''}
                          onChange={(e) => updateCfg({ export_fps: e.target.value ? parseInt(e.target.value, 10) : null })}
                          className="w-full bg-[#181c29] border border-[#252b3d] rounded-lg px-2 py-1.5 text-xs text-slate-100 outline-none focus:border-indigo-500"
                        >
                          <option value="">Giữ nguyên gốc</option>
                          <option value="30">30 FPS</option>
                          <option value="60">60 FPS</option>
                        </select>
                      </div>
                    </div>
                    <Slider label="Chất lượng (CRF)" value={config.export_crf} min={15} max={30} onChange={(v) => updateCfg({ export_crf: v })} />
                    <Slider label="Số luồng xuất" value={config.export_threads} min={1} max={8} onChange={(v) => updateCfg({ export_threads: v })} />
                    <div className="pt-2 border-t border-[#252b3d]">
                      <Toggle label="Dọn file tạm sau khi xuất" value={config.auto_clean_temp !== false} onChange={(v) => updateCfg({ auto_clean_temp: v })} />
                    </div>
                    <NamingModeControl
                      variant="sidebar"
                      config={config}
                      updateCfg={updateCfg}
                      ytCodePrefix={ytCodePrefix}
                      handleUpdatePrefix={handleUpdatePrefix}
                      onSwitchNamingMode={onSwitchNamingMode}
                      sampleTitle={(() => {
                        const rawT = (currentEditItem?.title || st?.title || '').trim();
                        if (!rawT) return 'TieuDe';
                        return rawT.slice(0, 18).trim() || 'TieuDe';
                      })()}
                    />
                  </Section>

                  <Section title="Prompt tạo tiêu đề (Title Prompt)" icon={<Sparkles className="w-3.5 h-3.5 text-amber-400" />} defaultOpen={false}>
                    <p className="text-[11px] text-slate-400 leading-relaxed mb-2">
                      Biến dùng được:&nbsp;
                      <span className="text-indigo-300 font-mono">&#123;description&#125;</span>,&nbsp;
                      <span className="text-indigo-300 font-mono">&#123;highlight_reason&#125;</span>,&nbsp;
                      <span className="text-indigo-300 font-mono">&#123;old_title&#125;</span>
                    </p>

                    <textarea
                      value={titlePrompt}
                      onChange={(e) => setTitlePrompt(e.target.value)}
                      rows={6}
                      placeholder={defaultPromptHint}
                      className="w-full bg-[#181c29] border border-[#252b3d] rounded-lg p-2.5 text-xs font-mono text-slate-200 outline-none focus:border-indigo-500 resize-y leading-relaxed"
                    />

                    {config.title_prompt && (
                      <p className="text-[11px] text-emerald-400 flex items-center gap-1.5 mt-1">
                        <span className="w-2 h-2 rounded-full bg-emerald-400 inline-block" />
                        <span>Prompt tùy chỉnh đang được áp dụng</span>
                      </p>
                    )}

                    <div className="flex gap-1.5 mt-1.5">
                      <button type="button" onClick={applyTitlePrompt} className="studio-btn-primary flex-1 py-1.5 rounded-lg text-xs">
                        ✅ Áp dụng
                      </button>
                      <button
                        type="button"
                        onClick={onResetTitlePrompt}
                        className="studio-btn-secondary px-3 py-1.5 rounded-lg text-xs"
                        title="Xóa custom, dùng mặc định"
                      >
                        Đặt lại
                      </button>
                    </div>

                    <div className="flex gap-1.5 mt-2">
                      <input
                        value={savePresetName}
                        onChange={(e) => setSavePresetName(e.target.value)}
                        onKeyDown={(e) => e.key === 'Enter' && savePromptPreset()}
                        placeholder="Tên preset prompt…"
                        className="flex-1 bg-[#181c29] border border-[#252b3d] rounded-lg px-2.5 py-1.5 text-xs text-slate-200 outline-none focus:border-amber-500"
                      />
                      <button
                        type="button"
                        onClick={savePromptPreset}
                        className="px-3 py-1.5 bg-amber-500/20 hover:bg-amber-500/30 border border-amber-500/40 text-amber-200 rounded-lg text-xs font-semibold transition-colors"
                      >
                        Lưu
                      </button>
                    </div>

                    {savedPresets.length > 0 && (
                      <div className="mt-2 space-y-1">
                        <p className="text-[11px] text-slate-400 font-semibold uppercase tracking-wider">Presets đã lưu</p>
                        {savedPresets.map((name) => (
                          <div key={name} className="flex items-center gap-1">
                            <button
                              type="button"
                              onClick={() => loadPromptPreset(name)}
                              className="flex-1 text-left px-2.5 py-1.5 bg-[#181c29] hover:bg-[#22283a] border border-[#252b3d] rounded-lg text-xs text-indigo-300 truncate transition-colors"
                            >
                              📋 {name}
                            </button>
                            <button
                              type="button"
                              onClick={() => deletePromptPreset(name)}
                              className="p-1.5 text-slate-400 hover:text-red-400 transition-colors"
                              title="Xóa preset"
                            >
                              <Trash2 className="w-3.5 h-3.5" />
                            </button>
                          </div>
                        ))}
                      </div>
                    )}
                  </Section>
                </>
              )}
            </>
          )}
        </div>
      </div>

      {/* ── Right Edge Vertical Icon Rail ── */}
      <nav aria-label="Thanh công cụ thuộc tính" className="w-16 shrink-0 border-l border-[#252b3d] bg-[#0e1017] flex flex-col items-center py-2.5 px-1 gap-1.5">
        {INSPECTOR_TABS.map((item) => {
          const Icon = item.icon;
          const active = inspectorTab === item.id;
          return (
            <button
              key={item.id}
              type="button"
              data-testid={`inspector-tab-${item.id}`}
              onClick={() => setInspectorTab(item.id)}
              title={item.title}
              className={`relative w-full py-2 px-1 rounded-xl flex flex-col items-center justify-center gap-1 transition-colors border ${
                active ? 'bg-indigo-600/20 border-indigo-500/50 text-white' : 'border-transparent text-slate-400 hover:text-slate-100 hover:bg-[#181c29]'
              }`}
            >
              <Icon className={`w-4 h-4 ${active ? 'text-indigo-300' : ''}`} />
              <span className="text-[11px] font-medium leading-none truncate max-w-full">{item.label}</span>
              {item.hasData && <span className="absolute top-1.5 right-1.5 w-1.5 h-1.5 rounded-full bg-emerald-400" />}
            </button>
          );
        })}
      </nav>
    </div>
  );
}

export default React.memo(InspectorSidebar);

