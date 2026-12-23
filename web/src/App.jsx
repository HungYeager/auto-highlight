import React, { useState, useEffect, useRef, useCallback, useMemo } from 'react';
import {
  Film, Download, Trash2, Plus, Sparkles, CheckCircle2, AlertCircle,
  RefreshCw, Terminal, FolderOpen, Scissors, Square, Settings,
  Shield, Droplets, Zap, AlignLeft, AlignCenter, AlignRight,
  FlipHorizontal, FlipVertical, Image, Move, MessageSquare, Key,
  ChevronRight, Type, Layers, Palette, Copy, Eye, ChevronDown, Send, RotateCw,
  Volume2, VolumeX, Music, Crop, Mic, Loader2, Youtube, ExternalLink, Link2, X,
  Play, Clipboard, Search
} from 'lucide-react';

import { API, post, toAssetUrl } from './utils/api';
import {
  VirtualList,
  Slider,
  Toggle,
  ColorPicker,
  Section,
  FontPicker,
  FONT_OPTIONS,
  Badge,
  ToastContainer,
  StudioDialog
} from './components/ui';

import { DEF, FONT_MAP, wrapTitleText, buildTitleOverlayBlob, buildTimedCustomTextBlobs } from './utils/canvasCompositor';
import { sanitizePrefix } from './utils/namingFormat';
import { frameDims } from './utils/frame';
import YouTubeModal from './components/YouTubeModal';
import SendTitleToggle from './components/SendTitleToggle';
import FacebookReelsMockup from './components/FacebookReelsMockup';
import CustomTextStageLayer from './components/CustomTextStageLayer';
import CustomTextInspector from './components/CustomTextInspector';
import { useToastDialog } from './hooks/useToastDialog';
import AnalyzeTab from './features/analyze/AnalyzeTab';
import QueueSidebar from './features/edit/QueueSidebar';
import InspectorSidebar from './features/edit/InspectorSidebar';
import SupportModal from './features/modals/SupportModal';
import ForceUpdateModal from './features/modals/ForceUpdateModal';
// ── App ──
export default 
function App() {
  const [tab, setTab]         = useState('analyze');
  const [config, setConfig]   = useState({ api_keys: [''], output_folder: '', model_name: 'gemini-3.5-flash-lite', analysis_parallel: 3, export_threads: 2, export_crf: 20, export_preset: 'fast', export_encoder: 'libx264', export_resolution: '1080x1920', export_fps: null, box_bg_color_hex: '#222222', naming_mode: 'default', dong_prefix: 'Đ', dong_day: '', dong_month: '', dong_start_index: 1, dong_sub_code: '01' });
  const [videos, setVideos]   = useState([]);           // ── all videos in queue ────────────────────────────────────────────────────────
  const totalAllCandidates = useMemo(() => {
    return (videos || []).reduce((acc, v) => acc + (v.candidates?.length || 0), 0);
  }, [videos]);
const [editQueue, setEditQueue] = useState([]);       // Tab 2 queue: {clip_path, title, suggested_titles, state}
  const [selVideo, setSelVideo]   = useState(null);     // ── selected video in Tab 1
const [selCand, setSelCand]     = useState(0);        // ── selected candidate index
const [selTitle, setSelTitle]   = useState('');       // ── title user clicked in Tab 1
const [lastCutPath, setLastCutPath] = useState('');   // path of last cut clip (from /api/cut)
  const [trimStart, setTrimStart] = useState(() => Number(localStorage.getItem('trimStart') || 0));
  const [trimEnd,   setTrimEnd]   = useState(() => Number(localStorage.getItem('trimEnd') || 0));
  // analysisMode persists via localStorage: 'short' | 'story'
  const [analysisMode, setAnalysisMode] = useState(() => localStorage.getItem('analysisMode') || 'short');
  // clipDuration: user-set target length in Short Mode (persists via localStorage)
  const [clipDuration, setClipDuration] = useState(() => {
    const saved = Number(localStorage.getItem('clipDuration'));
    return Number.isFinite(saved) && saved >= 5 && saved <= 90 ? saved : 16;
  });
  const [selEditIdx, setSelEditIdx]   = useState(-1);   // ── selected item in Tab 2 edit queue ────────────────────────────────────────────────────────
const [fonts, setFonts]     = useState([]);
  const [encoders, setEncoders] = useState(['libx264']);
  const [logs, setLogs]       = useState([]);
  const [showLog, setShowLog] = useState(true);
  const [showKeys, setShowKeys] = useState(true);
  const [isAnalyzing, setIsAnalyzing] = useState(false);
  const [cutBusy, setCutBusy] = useState(false);
  const [sendAllBusy, setSendAllBusy] = useState(false);
  const [sendAllVideosBusy, setSendAllVideosBusy] = useState(false);
  const [bulkCutProg, setBulkCutProg] = useState({ status: 'idle', completed: 0, added: 0, failed: 0, total: 0, current: '', scope: '' });
  const [exportProg, setExportProg] = useState({ status: 'idle', completed: 0, total: 0, current: '' });
  const [inspectorTab, setInspectorTab] = useState('title');
  const [showQueuePromptDrawer, setShowQueuePromptDrawer] = useState(false);
  const {
    toasts,
    dismissToast,
    notify,
    dialogState,
    handleDialogConfirm,
    handleDialogCancel,
    openConfirm,
    openPrompt,
  } = useToastDialog();
  const [batches, setBatches]                     = useState([]);
  const [activeBatchId, setActiveBatchId]         = useState('default');
  const [batchNameInput, setBatchNameInput]       = useState('');
  const [isEditingBatchName, setIsEditingBatchName] = useState(false);
  const [titlePrompt, setTitlePrompt]   = useState('');
  const [savedPresets, setSavedPresets] = useState([]);
  const [savePresetName, setSavePresetName] = useState('');
  const [editPresets, setEditPresets]     = useState([]);          // F2: edit style preset list
  const [editPresetName, setEditPresetName] = useState('');        // F2: new preset name input
  const [boxMode, setBoxMode]         = useState('blur');   // 'blur' | 'delogo' | 'inpaint'
  const [detectingLogo, setDetectingLogo]   = useState(false);
  const [detectingSub,  setDetectingSub]    = useState(false);
  const [detectingSubTracks, setDetectingSubTracks] = useState(false);
  const [ocrInfo, setOcrInfo] = useState({ device: 'CPU', is_gpu: false });
  const [transcribingSub, setTranscribingSub] = useState(false);
  // ── null ──
  const [bulkSubJob, setBulkSubJob] = useState(null);
  const bulkSubPollRef = useRef(null);

  const [videoLoaded, setVideoLoaded] = useState(false);
  const [regenningIdx,  setRegenningIdx]    = useState(-1);  // queue idx being regenerated
  // Inpaint job polling state: null | {jobId, pct, msg, status}
  const [inpaintJob, setInpaintJob] = useState(null);
  // ── YouTube Direct Visual Analysis State ──
  const [showYtModal, setShowYtModal]             = useState(false);
  const [ytUrl, setYtUrl]                         = useState('');
  const [ytMode, setYtMode]                       = useState('short');
  const [ytStatus, setYtStatus]                   = useState('idle'); // 'idle' | 'analyzing' | 'done' | 'error'
  const [ytLoadingMsg, setYtLoadingMsg]           = useState('');
  const [ytInfo, setYtInfo]                       = useState(null);
  const [ytCandidates, setYtCandidates]           = useState([]);
  const [ytDownloadingMap, setYtDownloadingMap]   = useState({}); // { [idx]: { percent: number, statusText: string } }
  const [ytDownloadedSet, setYtDownloadedSet]     = useState(() => new Set());
  const [ytError, setYtError]                     = useState('');
  const [ytDownloadAllBusy, setYtDownloadAllBusy] = useState(false);
  const [ytDownloadAllProg, setYtDownloadAllProg] = useState({ completed: 0, total: 0 });
  const ytDownloadAllCancelRef                    = useRef(false);
  const ytDownloadAllAbortRef                     = useRef(new Set());
  const [ytCookiesStatus, setYtCookiesStatus]     = useState({ has_cookies: false, filename: '', size: 0 });
  const [showCookieGuide, setShowCookieGuide]     = useState(false);
  const [cookieInputText, setCookieInputText]     = useState('');
  const [showCookiePasteModal, setShowCookiePasteModal] = useState(false);
  const [ytBatchTab, setYtBatchTab]               = useState('single'); // 'single' | 'batch'
  const [ytBatchText, setYtBatchText]             = useState('');
  const [ytBatchBusy, setYtBatchBusy]             = useState(false);
  const [ytDupCheck, setYtDupCheck]               = useState(null); // { valid, exists, record, next_code }
  const [ytHistoryList, setYtHistoryList]         = useState([]);
  const [ytHistorySearch, setYtHistorySearch]     = useState('');
  const [ytHistoryLoading, setYtHistoryLoading]   = useState(false);
  const [minScoreFilter, setMinScoreFilter]       = useState(() => {
    const saved = localStorage.getItem('minScoreFilter');
    return saved !== null ? Number(saved) : 6;
  });
  const [ytCopiedCode, setYtCopiedCode]           = useState('');
  const [ytCopiedAssetCode, setYtCopiedAssetCode] = useState('');
  const copyAssetCode = (code) => {
    if (!code) return;
    navigator.clipboard.writeText(code);
    setYtCopiedAssetCode(code);
    setTimeout(() => setYtCopiedAssetCode(''), 2000);
  };
  const [ytCodePrefix, setYtCodePrefix]           = useState(() => {
    const rawSaved = localStorage.getItem('ytCodePrefix') || 'COP';
    const cleaned = sanitizePrefix(rawSaved, 'COP');
    if (cleaned !== rawSaved) {
      localStorage.setItem('ytCodePrefix', cleaned);
    }
    return cleaned;
  });
  const [ytDownloadErrors, setYtDownloadErrors]   = useState({}); // { [candIdx]: string }
  const [redownloadingMap, setRedownloadingMap]   = useState({}); // { [clipPath]: boolean }
  const [isRedownloadingAll, setIsRedownloadingAll] = useState(false);
  const ytCookieFileInputRef                      = useRef(null);

  // ── Preview ──
  // (Tab 2 ?? GPU CUDA + OpenCV background preview stream)
  const [previewUrl, setPreviewUrl] = useState('');
  const [previewErr, setPreviewErr] = useState('');
  const prevTimer  = useRef(null);
  // ── Video Playback ──
  const [isPlaying, setIsPlaying] = useState(false);
  const [isEditingTitleInline, setIsEditingTitleInline] = useState(false);
  const [currentTime, setCurrentTime]     = useState(0);
  const [duration, setDuration]           = useState(0);
  const [drawMode, setDrawMode]           = useState(false);
  const [selBlurBoxIdx, setSelBlurBoxIdx] = useState(-1);
  const [drawStart, setDrawStart]         = useState(null);
  const [drawCurrent, setDrawCurrent]     = useState(null);
  const [selOverlayIdx, setSelOverlayIdx] = useState(-1);
  const [selectedLayer, setSelectedLayer] = useState({ type: null, id: null });
  const [isCroppingVideo, setIsCroppingVideo] = useState(false);
  const [isRemovingBg, setIsRemovingBg]   = useState(false);
  const overlayFileInputRef               = useRef(null);
  const audioFileInputRef                 = useRef(null);
  const customAudioRef                    = useRef(null);
  const videoRef       = useRef(null);
  const videoCanvasRef = useRef(null); // transparent canvas draws video frames
  const rafRef         = useRef(null); // requestAnimationFrame handle
  const bgImageRef     = useRef(null); // hidden <img> for bg_type='image' preview
  const bgVideoRef     = useRef(null); // hidden <video> for bg_type='video' preview
  const bgCacheRef     = useRef(null); // offscreen canvas caching pre-scaled background (avoids drawImage from large raw image every frame)
const canvasRef  = useRef(null);
  const logRef     = useRef(null);
  // F1: tracks video's rendered position in canvas each frame (for blur-box coord mapping)
  const videoFrameRef  = useRef({ fgX: 0, fgY: 0, fgW: 324, fgH: 576, vw: 1920, vh: 1080 });
  // F1: ref mirror of drawStart so onMove/onUp closures never go stale — avoids remove+readd listener on every mouse move
  const drawStartRef   = useRef(null);
  // F1: reusable pixelation canvas — avoids createElement on every RAF frame for each blur box
  const pxCvsRef       = useRef(null);
  // F4: undo history (destructive actions only — remove clip, change title)
  const undoStack      = useRef([]);
  // F3: multi-selection sets for Tab1 + Tab2
  const [selVideos, setSelVideos]         = useState(new Set());
  const [selEditIdxs, setSelEditIdxs]     = useState(new Set());
  const lastSelVideoIdxRef = useRef(-1);
  const lastSelEditIdxRef  = useRef(-1);
  // ── Track whether ──
  // we've done the initial edit_queue load from server
  const editQueueInited = useRef(false);

  // ── Text-box drag state ──
  // (refs so they don't stale-capture in pointermove closure)
  const dragActive    = useRef(false);  // ── true while pointer is held down on text box ────────────────────────────────────────────────────────
const dragRect      = useRef(null);   // ── canvas BoundingClientRect at drag start ────────────────────────────────────────────────────────
const dragStartPos  = useRef({ x: 0, y: 0 }); // ── cursor position at drag start ────────────────────────────────────────────────────────
const dragStartText = useRef({ x: 0, y: 0 }); // text_x/text_y at drag start
const dragFinalText = useRef(null);
const subDragActive = useRef(false);  // ── true while pointer is held down on subtitle box
const dragStartSub  = useRef({ margin_v: 200, x: 0 });
const dragFinalSub  = useRef(null);

  // ── Always merge with DEF so controls always show correct defaults ──
  const currentEditItem = editQueue[selEditIdx] || null;
  const editState = useMemo(
    () => ({ ...DEF, ...(currentEditItem?.state || {}) }),
    [currentEditItem]
  );
  // Design canvas (CW×CH) and on-screen stage (SW×SH) of the selected clip's export frame.
  const { CW: FW, CH: FH, SW, SH } = frameDims(editState.frame);

  // Quantize time passed to InspectorSidebar to 0.25s ONLY when an inspector pane displays live time.
  // Keeps QueueSidebar & InspectorSidebar isolated from 60fps video playback updates.
  const needsLiveInspectorTime =
    tab === 'edit' &&
    (inspectorTab === 'overlay' ||
      inspectorTab === 'blur' ||
      (inspectorTab === 'title' && (editState.custom_texts?.length || 0) > 0));
  const inspectorQuarterTick = needsLiveInspectorTime ? Math.round(currentTime * 4) : 0;
  const inspectorTime = useMemo(() => inspectorQuarterTick / 4, [inspectorQuarterTick]);

  const editQueueRef = useRef(editQueue);
  editQueueRef.current = editQueue;

  const patchEdit = useCallback((patch) => {
    if (selEditIdx < 0) return;
    setEditQueue(prev => prev.map((item, i) =>
      i === selEditIdx ? { ...item, state: { ...item.state, ...patch } } : item
    ));
    post('/edit_queue/update', { index: selEditIdx, patch });
  }, [selEditIdx]);

  // ── Freeform Custom Text Layers & Facebook Reels Mobile UI Mockup State ──
  const [selCustomTextIdx, setSelCustomTextIdx] = useState(-1);
  const [fbMockupEnabled, setFbMockupEnabled]   = useState(false);
  const [fbMockupMode, setFbMockupMode]         = useState('vector'); // 'vector' | 'image'
  const [fbMockupOpacity, setFbMockupOpacity]   = useState(85);

  const updateCustomTexts = useCallback((nextCustomTexts, commitToServer = true) => {
    if (selEditIdx < 0) return;
    setEditQueue(prev => prev.map((item, i) =>
      i === selEditIdx ? { ...item, state: { ...item.state, custom_texts: nextCustomTexts } } : item
    ));
    if (commitToServer) {
      post('/edit_queue/update', { index: selEditIdx, patch: { custom_texts: nextCustomTexts } });
    }
  }, [selEditIdx]);

  // ── Debounced Title Auto-Save & Synchronization ─────────────────────────────────
  const titleDebounceTimerRef = useRef(null);
  const pendingTitleUpdatesRef = useRef(new Map()); // clipKey -> { title, time }

  const updateClipTitle = useCallback((idx, newTitle, syncImmediately = false) => {
    if (idx < 0) return;
    const cur = editQueueRef.current[idx];
    const key = cur?.clip_path || cur?.path || idx;
    pendingTitleUpdatesRef.current.set(key, { title: newTitle, time: Date.now() });

    // 1. Immediately update React state for instant UI & Canvas responsiveness
    setEditQueue(prev => prev.map((it, i) => i === idx ? {
      ...it,
      title: newTitle,
      title_error: false,
      title_error_msg: ''
    } : it));

    // 2. Debounced save to backend / edit_queue
    if (titleDebounceTimerRef.current) {
      clearTimeout(titleDebounceTimerRef.current);
      titleDebounceTimerRef.current = null;
    }

    const doSync = () => {
      const p = cur?.clip_path || cur?.path;
      post('/edit_queue/update', {
        index: idx,
        patch: { title: newTitle, ...(p ? { clip_path: p } : {}) }
      });
    };

    if (syncImmediately) {
      doSync();
    } else {
      titleDebounceTimerRef.current = setTimeout(doSync, 300);
    }
  }, []);

  const handleTranscribeSub = useCallback(async () => {
    const vPath = currentEditItem?.clip_path || currentEditItem?.path;
    if (!vPath) {
      notify('Vui lòng chọn một clip trong danh sách chỉnh sửa để tạo phụ đề.', 'warning');
      return;
    }
    setTranscribingSub(true);
    try {
      const res = await post('/transcribe', {
        video_path: vPath,
        style: editState?.sub_style || 'Normal',
        engine: editState?.sub_engine || 'whisper',
        edit_state: editState,
      });
      if (!res.ok) {
        const errData = await res.json().catch(() => ({}));
        throw new Error(errData.detail || `Lỗi server HTTP ${res.status}`);
      }
      const data = await res.json();
      if (data && data.status === 'ok') {
        const nWords = data.words?.length || 0;
        patchEdit({
          subtitles: true,
          srt_content: data.srt,
          srt_path: data.path,
          words_data: data.words,
        });
        notify(`✅ Đã bóc phụ đề thành công!\n• Nguồn: ${editState?.sub_engine === 'whisper' ? 'Stable Whisper (Khớp âm học từng từ)' : 'Gemini AI'}\n• Số từ: ${nWords > 0 ? nWords + ' từ (Acoustic Words)' : 'SRT cues'}`, 'success');
      } else {
        notify(`⚠️ Không tạo được phụ đề: ${data?.detail || 'Lỗi xử lý âm thanh'}`, 'warning');
      }
    } catch (err) {
      notify(`❌ Lỗi kết nối khi tạo phụ đề: ${err.message}`, 'error');
    } finally {
      setTranscribingSub(false);
    }
  }, [currentEditItem, editState, patchEdit, notify]);

  // ── Auto-sync computed title_lines to clip state so Export uses identical lines ──
  useEffect(() => {
    if (selEditIdx < 0 || !currentEditItem) return;
    const rawTitleText = currentEditItem.title || '';
    const titleText = editState?.title_uppercase ? rawTitleText.toUpperCase() : rawTitleText;
    if (!titleText.trim()) return;

    const wrapPct = Math.max(0.3, Math.min(1.0, editState?.title_wrap_pct ?? 1.0));
    const fullContainerW = FW - 2 * 26.67;
    const boxW1080 = fullContainerW * wrapPct;
    const fontSize1080 = editState?.font_size || 52;
    const boxMode = editState?.box_mode || 'frame';
    const isBubbleMode = (boxMode === 'capcut' || boxMode === 'badges');
    const lPadX1080 = Math.max(6.0, Math.round(fontSize1080 * 0.35));
    const padX1080 = isBubbleMode ? (20.0 + lPadX1080) : 40.0;
    const maxTextW1080 = Math.max(50.0, boxW1080 - 2 * padX1080);
    const fontKey = (editState?.font_name || 'impact').toLowerCase();
    const fontFamily = FONT_MAP[fontKey] || `"${fontKey}", Impact, sans-serif`;
    const fontSpec1080 = `${editState?.font_italic ? 'italic' : 'normal'} ${editState?.font_bold ? 'bold' : 'normal'} ${fontSize1080}px ${fontFamily}`;
    const letterSp1080 = editState?.letter_spacing ?? 0;

    const computed = wrapTitleText(titleText, fontSpec1080, maxTextW1080, letterSp1080);
    const existing = editState?.title_lines || [];
    if (computed.length !== existing.length || computed.some((l, idx) => l !== existing[idx])) {
      patchEdit({ title_lines: computed });
    }
  }, [
    currentEditItem?.title,
    editState?.title_uppercase,
    editState?.title_wrap_pct,
    editState?.font_size,
    editState?.box_mode,
    editState?.font_name,
    editState?.font_bold,
    editState?.font_italic,
    editState?.letter_spacing,
    FW,
    selEditIdx,
    patchEdit
  ]);

  // CapCut-style 4-corner resize for title box:
  // Horizontal drag → adjusts title_wrap_pct (narrower/wider lines, matching CapCut text bounding box)
  // Vertical drag   → adjusts font_size (smaller/bigger text)
  const startTitleCornerResize = useCallback((e, corner) => {
    e.stopPropagation();
    e.preventDefault();
    const startX    = e.clientX;
    const startY    = e.clientY;
    const startWrap = editState?.title_wrap_pct ?? 1.0;
    const startSize = editState?.font_size || 52;
    // canvas is 324px wide, usable box range maps to [0.3, 1.0] over 308px
    const CANVAS_USABLE = 308;
    const hDir = corner.includes('r') ? 1 : -1;
    const vDir = corner.includes('b') ? 1 : -1;

    const onMove = (me) => {
      const dx = me.clientX - startX;
      const dy = me.clientY - startY;
      // Width: each px of horizontal drag = 1px of canvas width change, mapped to wrap units
      const newWrap = Math.max(0.3, Math.min(1.0, startWrap + (dx * hDir) / CANVAS_USABLE));
      // Font: each px of vertical drag = ~0.25pt font change
      const newSize = Math.max(14, Math.min(160, Math.round(startSize + dy * vDir * 0.35)));
      patchEdit({ title_wrap_pct: parseFloat(newWrap.toFixed(3)), font_size: newSize });
    };
    const onUp = () => {
      window.removeEventListener('pointermove', onMove);
      window.removeEventListener('pointerup', onUp);
    };
    window.addEventListener('pointermove', onMove);
    window.addEventListener('pointerup', onUp);
  }, [editState, patchEdit]);

  // ── Unified Layer Selection & Auto-Focus Sidebar ──
  const selectAndFocusLayer = useCallback((type, id = null) => {
    setSelectedLayer({ type, id });
    if (type !== 'video') {
      setIsCroppingVideo(false);
    }
    if (type === 'overlay') setSelOverlayIdx(id);
    else setSelOverlayIdx(-1);
    if (type === 'blur_box') setSelBlurBoxIdx(id);
    else setSelBlurBoxIdx(-1);
    if (type === 'custom_text' && id !== null && id >= 0) setSelCustomTextIdx(id);

    const tabMap = {
      title: 'title',
      custom_text: 'title',
      subtitle: 'subtitle',
      video: 'visual',
      overlay: 'overlay',
      blur_box: 'overlay',
    };
    if (tabMap[type]) setInspectorTab(tabMap[type]);

    const sectionMap = {
      video: 'section-video',
      title: 'section-title',
      custom_text: 'section-custom-text',
      subtitle: 'section-subtitles',
      overlay: 'section-multitrack',
      blur_box: 'section-blur',
    };
    const targetId = sectionMap[type];
    if (targetId) {
      setTimeout(() => {
        const el = document.getElementById(targetId);
        if (el) {
          el.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
          const btn = el.querySelector('button');
          if (el.children.length < 2 && btn) btn.click();
        }
      }, 60);
    }
  }, []);

  // ── Interactive Main Video Drag & Move ──
  const startVideoMove = useCallback((e) => {
    e.stopPropagation();
    e.preventDefault();
    selectAndFocusLayer('video');
    const startX = e.clientX;
    const startY = e.clientY;
    const initialVx = editState?.video_x || 0;
    const initialVy = editState?.video_y || 0;

    const onMove = (moveEv) => {
      const dx = Math.round((moveEv.clientX - startX) * (1080 / 324));
      const dy = Math.round((moveEv.clientY - startY) * (1920 / 576));
      patchEdit({
        video_x: Math.max(-FW / 2, Math.min(FW / 2, initialVx + dx)),
        video_y: Math.max(-FH / 2, Math.min(FH / 2, initialVy + dy)),
      });
    };
    const onUp = () => {
      window.removeEventListener('pointermove', onMove);
      window.removeEventListener('pointerup', onUp);
    };
    window.addEventListener('pointermove', onMove);
    window.addEventListener('pointerup', onUp);
  }, [editState, patchEdit, selectAndFocusLayer]);

  // ── Interactive Main Video Corner Scale ──
  const startVideoScale = useCallback((e, handle) => {
    e.stopPropagation();
    e.preventDefault();
    selectAndFocusLayer('video');
    const startX = e.clientX;
    const startY = e.clientY;
    const initialWScale = editState?.video_w_scale ?? 1.0;
    const initialHScale = editState?.video_h_scale ?? 1.0;

    const onMove = (moveEv) => {
      const hDir = (handle === 'tr' || handle === 'br') ? 1 : -1;
      const vDir = (handle === 'bl' || handle === 'br') ? 1 : -1;
      const delta = ((moveEv.clientX - startX) * hDir / 162 + (moveEv.clientY - startY) * vDir / 288) / 2;
      const newScale = Math.max(0.4, Math.min(2.5, parseFloat((initialWScale + delta).toFixed(3))));
      patchEdit({ video_w_scale: newScale, video_h_scale: newScale });
    };
    const onUp = () => {
      window.removeEventListener('pointermove', onMove);
      window.removeEventListener('pointerup', onUp);
    };
    window.addEventListener('pointermove', onMove);
    window.addEventListener('pointerup', onUp);
  }, [editState, patchEdit, selectAndFocusLayer]);

  // ── Interactive 8-Handle Video Freeform Crop ──
  const startVideoCrop = useCallback((e, handle) => {
    e.stopPropagation();
    e.preventDefault();
    selectAndFocusLayer('video');
    setIsCroppingVideo(true);
    const startX = e.clientX;
    const startY = e.clientY;
    const vf = videoFrameRef.current || { fgW: 324, fgH: 182 };
    const curTop = editState?.crop_top ?? editState?.source_mask_top ?? 0.0;
    const curBot = editState?.crop_bottom ?? ((editState?.source_mask_mode === 'bottom' || editState?.source_mask_mode === 'both') ? (editState?.source_mask_bottom ?? 0.0) : 0.0);
    const curLeft = editState?.crop_left ?? 0.0;
    const curRight = editState?.crop_right ?? 0.0;

    const onMove = (moveEv) => {
      const dxNorm = (moveEv.clientX - startX) / (vf.fgW || 324);
      const dyNorm = (moveEv.clientY - startY) / (vf.fgH || 182);
      const updates = {};

      if (handle.includes('t')) {
        const maxT = Math.min(0.48, 1.0 - curBot - 0.04);
        updates.crop_top = parseFloat(Math.max(0.0, Math.min(maxT, curTop + dyNorm)).toFixed(4));
        updates.source_mask_top = updates.crop_top;
      }
      if (handle.includes('b')) {
        const maxB = Math.min(0.48, 1.0 - curTop - 0.04);
        updates.crop_bottom = parseFloat(Math.max(0.0, Math.min(maxB, curBot - dyNorm)).toFixed(4));
        updates.source_mask_bottom = updates.crop_bottom;
      }
      if (handle.includes('l')) {
        const maxL = Math.min(0.48, 1.0 - curRight - 0.04);
        updates.crop_left = parseFloat(Math.max(0.0, Math.min(maxL, curLeft + dxNorm)).toFixed(4));
      }
      if (handle.includes('r')) {
        const maxR = Math.min(0.48, 1.0 - curLeft - 0.04);
        updates.crop_right = parseFloat(Math.max(0.0, Math.min(maxR, curRight - dxNorm)).toFixed(4));
      }

      patchEdit(updates);
    };

    const onUp = () => {
      window.removeEventListener('pointermove', onMove);
      window.removeEventListener('pointerup', onUp);
    };
    window.addEventListener('pointermove', onMove);
    window.addEventListener('pointerup', onUp);
  }, [editState, patchEdit, selectAndFocusLayer]);



  // ── Interactive Subtitle 4-Corner Resize (Smooth Font Scaling) ──
  const startSubtitleCornerResize = useCallback((e, corner) => {
    e.stopPropagation();
    e.preventDefault();
    selectAndFocusLayer('subtitle');
    const startX = e.clientX;
    const startY = e.clientY;
    const startSize = editState?.sub_font_size || 36;
    const hDir = corner.includes('r') ? 1 : -1;
    const vDir = corner.includes('t') ? -1 : 1;

    let finalPatch = null;

    const onMove = (me) => {
      const dx = (me.clientX - startX) * hDir;
      const dy = (me.clientY - startY) * vDir;
      const delta = (dx + dy) * 0.4;
      const newSize = Math.max(18, Math.min(140, Math.round(startSize + delta)));
      finalPatch = { sub_font_size: newSize };
      setEditQueue(prev => prev.map((item, i) =>
        i === selEditIdx ? { ...item, state: { ...item.state, ...finalPatch } } : item
      ));
    };

    const onUp = () => {
      window.removeEventListener('pointermove', onMove);
      window.removeEventListener('pointerup', onUp);
      if (finalPatch) {
        patchEdit(finalPatch);
      }
    };
    window.addEventListener('pointermove', onMove);
    window.addEventListener('pointerup', onUp);
  }, [editState, patchEdit, selectAndFocusLayer, selEditIdx]);

  // ── Interactive Blur Box Move ──
  const startBlurBoxMove = useCallback((e, idx) => {
    e.stopPropagation();
    e.preventDefault();
    setSelBlurBoxIdx(idx);
    const startX = e.clientX;
    const startY = e.clientY;
    const box = editState?.blur_boxes?.[idx];
    if (!box) return;
    const initialX = box.x;
    const initialY = box.y;

    const onMove = (moveEv) => {
      if (box.video_rel) {
        // New format: video-local fractions (follow video on video_y change)
        const { fgW, fgH } = videoFrameRef.current;
        const newX = Math.max(0, Math.min(1 - (box.w || 0.1), initialX + (moveEv.clientX - startX) / fgW));
        const newY = Math.max(0, Math.min(1 - (box.h || 0.1), initialY + (moveEv.clientY - startY) / fgH));
        const updated = (editState?.blur_boxes || []).map((b, i) => i === idx ? { ...b, x: newX, y: newY } : b);
        patchEdit({ blur_boxes: updated });
      } else {
        // Legacy: output-frame pixels (design canvas FW×FH)
        const dxVideo = Math.round((moveEv.clientX - startX) * (1080 / 324));
        const dyVideo = Math.round((moveEv.clientY - startY) * (1920 / 576));
        const newX = Math.max(0, Math.min(FW - box.w, initialX + dxVideo));
        const newY = Math.max(0, Math.min(FH - box.h, initialY + dyVideo));
        const updated = (editState?.blur_boxes || []).map((b, i) => i === idx ? { ...b, x: newX, y: newY } : b);
        patchEdit({ blur_boxes: updated });
      }
    };

    const onUp = () => {
      window.removeEventListener('pointermove', onMove);
      window.removeEventListener('pointerup', onUp);
    };
    window.addEventListener('pointermove', onMove);
    window.addEventListener('pointerup', onUp);
  }, [editState, patchEdit]);

  const startBlurBoxResize = useCallback((e, idx, handle) => {
    e.stopPropagation();
    e.preventDefault();
    setSelBlurBoxIdx(idx);
    const startX = e.clientX;
    const startY = e.clientY;
    const box = editState?.blur_boxes?.[idx];
    if (!box) return;
    const initialX = box.x;
    const initialY = box.y;
    const initialW = box.w;
    const initialH = box.h;

    const onMove = (moveEv) => {
      let newX = initialX, newY = initialY, newW = initialW, newH = initialH;
      if (box.video_rel) {
        // New format: video-local fractions
        const { fgW, fgH } = videoFrameRef.current;
        const dxF = (moveEv.clientX - startX) / fgW;
        const dyF = (moveEv.clientY - startY) / fgH;
        const minSz = 0.015; // 1.5% of video dimension minimum
        if (handle.includes('r')) newW = Math.max(minSz, Math.min(1 - initialX, initialW + dxF));
        if (handle.includes('l')) { const pw = initialW - dxF; if (pw >= minSz) { newX = Math.max(0, initialX + dxF); newW = pw; } }
        if (handle.includes('b')) newH = Math.max(minSz, Math.min(1 - initialY, initialH + dyF));
        if (handle.includes('t')) { const ph = initialH - dyF; if (ph >= minSz) { newY = Math.max(0, initialY + dyF); newH = ph; } }
      } else {
        // Legacy: output-frame pixels
        const dxVideo = Math.round((moveEv.clientX - startX) * (1080 / 324));
        const dyVideo = Math.round((moveEv.clientY - startY) * (1920 / 576));
        if (handle.includes('r')) newW = Math.max(20, Math.min(FW - initialX, initialW + dxVideo));
        if (handle.includes('l')) { const pw = initialW - dxVideo; if (pw >= 20) { newX = Math.max(0, initialX + dxVideo); newW = pw; } }
        if (handle.includes('b')) newH = Math.max(20, Math.min(FH - initialY, initialH + dyVideo));
        if (handle.includes('t')) { const ph = initialH - dyVideo; if (ph >= 20) { newY = Math.max(0, initialY + dyVideo); newH = ph; } }
      }
      const updated = (editState?.blur_boxes || []).map((b, i) =>
        i === idx ? { ...b, x: newX, y: newY, w: newW, h: newH } : b
      );
      patchEdit({ blur_boxes: updated });
    };

    const onUp = () => {
      window.removeEventListener('pointermove', onMove);
      window.removeEventListener('pointerup', onUp);
    };
    window.addEventListener('pointermove', onMove);
    window.addEventListener('pointerup', onUp);
  }, [editState, patchEdit]);

  // ── Custom Audio Upload Handler ──
  const handleAudioUpload = async (e) => {
    const file = e.target?.files?.[0];
    if (!file || selEditIdx < 0) return;
    const formData = new FormData();
    formData.append('file', file);
    try {
      const res = await fetch(`${API}/audio/upload`, { method: 'POST', body: formData });
      if (!res.ok) throw new Error('Upload audio failed');
      const data = await res.json();
      patchEdit({
        custom_audio_path: data.path,
        custom_audio_name: data.name,
        custom_audio_url: data.url,
        custom_audio_dur: data.duration,
        custom_audio_offset: 0,
        custom_audio_trim_start: 0,
        custom_audio_trim_dur: data.duration,
        orig_volume: 0,
        custom_volume: 100,
      });
    } catch (err) {
      notify(`Lỗi upload audio: ${err.message}`, 'error');
    } finally {
      if (e.target) e.target.value = '';
    }
  };

  // ── Multitrack Overlay Handlers ──
const handleOverlayUpload = async (e) => {
    const file = e.target?.files?.[0];
    if (!file || selEditIdx < 0) return;
    const formData = new FormData();
    formData.append('file', file);
    try {
      const res = await fetch(`${API}/overlay/upload`, { method: 'POST', body: formData });
      if (!res.ok) throw new Error('Upload failed');
      const data = await res.json();
      const newOverlay = {
        id: data.id,
        name: data.name,
        path: data.path,
        url: data.url,
        type: data.type,
        x: Math.max(0, FW / 2 - Math.round(Math.min(400, data.w || 300) / 2)),
        y: Math.max(0, FH / 2 - Math.round(Math.min(400, data.h || 300) / 2)),
        w: Math.min(600, data.w || 300),
        h: Math.min(600, data.h || 300),
        opacity: 100,
        rotation: 0,
        start_time: 0,
        end_time: 0,
        remove_bg: false,
        remove_bg_path: '',
        remove_bg_url: '',
        enabled: true,
      };
      const curOverlays = editState?.overlays || [];
      patchEdit({ overlays: [...curOverlays, newOverlay] });
      setSelOverlayIdx(curOverlays.length);
    } catch (err) {
      notify(`Lỗi upload layer: ${err.message}`, 'error');
    } finally {
      if (e.target) e.target.value = '';
    }
  };

  const handleRemoveBg = async (idx) => {
    const ovl = editState?.overlays?.[idx];
    if (!ovl) return;
    setIsRemovingBg(true);
    try {
      const res = await post('/overlay/remove_bg', { path: ovl.path, type: ovl.type });
      if (!res.ok) {
        const errData = await res.json().catch(() => ({}));
        throw new Error(errData.detail || 'Lỗi tách nền');
      }
      const data = await res.json();
      const updated = (editState?.overlays || []).map((o, i) =>
        i === idx ? { ...o, remove_bg: true, remove_bg_path: data.remove_bg_path, remove_bg_url: data.remove_bg_url } : o
      );
      patchEdit({ overlays: updated });
    } catch (err) {
      notify(`Lỗi tách nền BiRefNet: ${err.message}`, 'error');
    } finally {
      setIsRemovingBg(false);
    }
  };

  const startOverlayMove = useCallback((e, idx) => {
    e.stopPropagation();
    e.preventDefault();
    setSelOverlayIdx(idx);
    setSelBlurBoxIdx(-1);
    const startX = e.clientX;
    const startY = e.clientY;
    const ovl = editState?.overlays?.[idx];
    if (!ovl) return;
    const initialX = ovl.x;
    const initialY = ovl.y;

    let finalUpdated = null;

    const onMove = (moveEv) => {
      const dxVideo = Math.round((moveEv.clientX - startX) * (1080 / 324));
      const dyVideo = Math.round((moveEv.clientY - startY) * (1920 / 576));
      const MARGIN = FW;
      const newX = Math.max(-MARGIN, Math.min(FW + MARGIN - ovl.w, initialX + dxVideo));
      const newY = Math.max(-FH, Math.min(FH + FH - ovl.h, initialY + dyVideo));
      const updated = (editState?.overlays || []).map((o, i) =>
        i === idx ? { ...o, x: newX, y: newY } : o
      );
      finalUpdated = updated;
      setEditQueue(prev => prev.map((item, i) =>
        i === selEditIdx ? { ...item, state: { ...item.state, overlays: updated } } : item
      ));
    };

    const onUp = () => {
      window.removeEventListener('pointermove', onMove);
      window.removeEventListener('pointerup', onUp);
      if (finalUpdated) {
        patchEdit({ overlays: finalUpdated });
      }
    };
    window.addEventListener('pointermove', onMove);
    window.addEventListener('pointerup', onUp);
  }, [editState, patchEdit, selEditIdx]);

  const startOverlayResize = useCallback((e, idx, handle) => {
    e.stopPropagation();
    e.preventDefault();
    setSelOverlayIdx(idx);
    const startX = e.clientX;
    const startY = e.clientY;
    const ovl = editState?.overlays?.[idx];
    if (!ovl) return;
    const initialX = ovl.x;
    const initialY = ovl.y;
    const initialW = ovl.w;
    const initialH = ovl.h;

    let finalUpdated = null;

    const onMove = (moveEv) => {
      const dxVideo = Math.round((moveEv.clientX - startX) * (1080 / 324));
      const dyVideo = Math.round((moveEv.clientY - startY) * (1920 / 576));
      let newX = initialX;
      let newY = initialY;
      let newW = initialW;
      let newH = initialH;

      if (handle.includes('r')) {
        newW = Math.max(30, initialW + dxVideo);
      }
      if (handle.includes('l')) {
        const possibleW = initialW - dxVideo;
        if (possibleW >= 30) {
          newX = initialX + dxVideo;
          newW = possibleW;
        }
      }
      if (handle.includes('b')) {
        newH = Math.max(30, initialH + dyVideo);
      }
      if (handle.includes('t')) {
        const possibleH = initialH - dyVideo;
        if (possibleH >= 30) {
          newY = initialY + dyVideo;
          newH = possibleH;
        }
      }

      const updated = (editState?.overlays || []).map((o, i) =>
        i === idx ? { ...o, x: newX, y: newY, w: newW, h: newH } : o
      );
      finalUpdated = updated;
      setEditQueue(prev => prev.map((item, i) =>
        i === selEditIdx ? { ...item, state: { ...item.state, overlays: updated } } : item
      ));
    };

    const onUp = () => {
      window.removeEventListener('pointermove', onMove);
      window.removeEventListener('pointerup', onUp);
      if (finalUpdated) {
        patchEdit({ overlays: finalUpdated });
      }
    };
    window.addEventListener('pointermove', onMove);
    window.addEventListener('pointerup', onUp);
  }, [editState, patchEdit, selEditIdx]);

  const startOverlayRotate = useCallback((e, idx) => {
    e.stopPropagation();
    e.preventDefault();
    setSelOverlayIdx(idx);
    const startX = e.clientX;
    const ovl = editState?.overlays?.[idx];
    if (!ovl) return;
    const startRot = ovl.rotation || 0;

    let finalUpdated = null;

    const onRotateMove = (re) => {
      const deltaX = re.clientX - startX;
      const newRot = Math.max(-180, Math.min(180, Math.round(startRot + deltaX * 0.5)));
      const updated = (editState?.overlays || []).map((o, i) =>
        i === idx ? { ...o, rotation: newRot } : o
      );
      finalUpdated = updated;
      setEditQueue(prev => prev.map((item, i) =>
        i === selEditIdx ? { ...item, state: { ...item.state, overlays: updated } } : item
      ));
    };

    const onRotateUp = () => {
      window.removeEventListener('pointermove', onRotateMove);
      window.removeEventListener('pointerup', onRotateUp);
      if (finalUpdated) {
        patchEdit({ overlays: finalUpdated });
      }
    };
    window.addEventListener('pointermove', onRotateMove);
    window.addEventListener('pointerup', onRotateUp);
  }, [editState, patchEdit, selEditIdx]);

  // ── Bootstrap ──
useEffect(() => {
    let pollCancelled = false;
    let pollTimer = null;

    const pollEncoders = async (attempt = 0) => {
      if (pollCancelled || attempt >= 10) return;
      try {
        const encR = await fetch(`${API}/encoders`).then(r => r.json());
        if (pollCancelled) return;
        const newEncoders = encR.encoders || ['libx264'];
        setEncoders(newEncoders);
        setConfig(prev => {
          if (encR.best && encR.best !== 'libx264' &&
              (!prev.export_encoder || prev.export_encoder === 'libx264')) {
            return { ...prev, export_encoder: encR.best };
          }
          return prev;
        });
        if (encR.probing && attempt + 1 < 10) {
          pollTimer = setTimeout(() => pollEncoders(attempt + 1), 2000);
        }
      } catch {
        if (!pollCancelled && attempt + 1 < 10) {
          pollTimer = setTimeout(() => pollEncoders(attempt + 1), 2000);
        }
      }
    };

    (async () => {
      try {
        const [cfgR, fontsR, encR] = await Promise.all([
          fetch(`${API}/config`).then(r => r.json()),
          fetch(`${API}/fonts`).then(r => r.json()),
          fetch(`${API}/encoders`).then(r => r.json()),
        ]);
        // ── Load title prompts presets list ──
        try {
          const prR = await fetch(`${API}/title_prompts`).then(r => r.json());
          setSavedPresets(prR.presets || []);
        } catch {}
        // F2: Load edit style presets
        try {
          const epR = await fetch(`${API}/edit_presets`).then(r => r.json());
          setEditPresets(epR.presets || []);
        } catch {}
        // Load OCR hardware engine status
        try {
          const ocrR = await fetch(`${API}/ocr_status`).then(r => r.json());
          if (ocrR && ocrR.device) setOcrInfo(ocrR);
        } catch {}
        setConfig(p => ({ ...p, ...cfgR }));
        if (cfgR && cfgR.min_viral_score !== undefined) {
          setMinScoreFilter(Number(cfgR.min_viral_score));
        }
        if (cfgR && cfgR.youtube_code_prefix) {
          const cleanCfgPfx = sanitizePrefix(cfgR.youtube_code_prefix, 'COP');
          setYtCodePrefix(cleanCfgPfx);
          localStorage.setItem('ytCodePrefix', cleanCfgPfx);
          if (cleanCfgPfx !== cfgR.youtube_code_prefix) {
            updateCfg({ youtube_code_prefix: cleanCfgPfx });
          }
        }
        setFonts(fontsR.fonts || []);
        setEncoders(encR.encoders || ['libx264']);
  // ── Auto-apply GPU encoder if server detected one and user ──
  // hasn't manually chosen
        if (encR.best && encR.best !== 'libx264' && (!cfgR.export_encoder || cfgR.export_encoder === 'libx264')) {
          setConfig(p => ({ ...p, export_encoder: encR.best }));
        }
        if (encR.probing !== false) {
          pollTimer = setTimeout(() => pollEncoders(0), 1500);
        }
      } catch {
        pollTimer = setTimeout(() => pollEncoders(0), 1500);
      }

  // ── Load title prompts presets list ──
try {
        const prR = await fetch(`${API}/title_prompts`).then(r => r.json());
        setSavedPresets(prR.presets || []);
      } catch {}
    })();

    return () => {
      pollCancelled = true;
      if (pollTimer) clearTimeout(pollTimer);
    };
  }, []);

  const loadPromptPreset = async (name) => {
    try {
      const r = await fetch(`${API}/title_prompts/${encodeURIComponent(name)}`).then(r => r.json());
      setTitlePrompt(r.content || '');
    } catch {}
  };

  const savePromptPreset = async () => {
    const n = savePresetName.trim();
    if (!n || !titlePrompt.trim()) { notify('Nhập tên preset và nội dung prompt.', 'warning'); return; }
    await post('/title_prompts/save', { name: n, content: titlePrompt });
    const prR = await fetch(`${API}/title_prompts`).then(r => r.json());
    setSavedPresets(prR.presets || []);
    setSavePresetName('');
    notify(`✅ Đã lưu preset prompt "${n}".`);
  };

  const deletePromptPreset = async (name) => {
    await fetch(`${API}/title_prompts/${encodeURIComponent(name)}`, { method: 'DELETE' });
    const prR = await fetch(`${API}/title_prompts`).then(r => r.json());
    setSavedPresets(prR.presets || []);
  };

  // ── F2: Edit style presets ────────────────────────────────────────────────
  const refreshEditPresets = async () => {
    try { const r = await fetch(`${API}/edit_presets`).then(r => r.json()); setEditPresets(r.presets || []); } catch {}
  };
  const saveEditPreset = async () => {
    const n = editPresetName.trim();
    if (!n) { notify('Nhập tên preset trước khi lưu.', 'warning'); return; }
    // Exclude clip-specific title and title_lines from visual styling presets
    const { title: _t, title_lines: _tl, ...presetState } = editState;
    await post('/edit_presets/save', { name: n, state: presetState });
    setEditPresetName('');
    refreshEditPresets();
    notify(`✅ Đã lưu style preset "${n}".`);
  };
  const loadEditPreset = async (name) => {
    if (selEditIdx < 0) { notify('Chọn một clip trước khi áp dụng preset.', 'warning'); return; }
    try {
      const r = await fetch(`${API}/edit_presets/${encodeURIComponent(name)}`).then(r => r.json());
      if (r.state) {
        const { title: _t, title_lines: _tl, ...cleanState } = r.state;
        patchEdit({ ...cleanState, title_lines: null });
      }
    } catch {}
  };
  const delEditPreset = async (name) => {
    await fetch(`${API}/edit_presets/${encodeURIComponent(name)}`, { method: 'DELETE' });
    refreshEditPresets();
  };

  // ── F4: Undo ─────────────────────────────────────────────────────────────
  const pushUndo = useCallback((entry) => {
    undoStack.current = [...undoStack.current.slice(-49), entry];
  }, []);
  const applyUndo = useCallback(() => {
    if (!undoStack.current.length) return;
    const entry = undoStack.current.pop();
    if (entry.type === 'removeEditClip') {
      setEditQueue(prev => { const n = [...prev]; n.splice(entry.idx, 0, entry.item); return n; });
      setSelEditIdx(entry.idx);
    } else if (entry.type === 'setTitle') {
      updateClipTitle(entry.idx, entry.prevTitle, true);
    }
  }, []);

  const applyTitlePrompt = async () => {
    await post('/config', { title_prompt: titlePrompt || null });
    setConfig(p => ({ ...p, title_prompt: titlePrompt || null }));
    notify('✅ Đã cập nhật prompt tạo tiêu đề!');
  };

  const regenTitle = async (idx) => {
    const clip = editQueue[idx];
    if (!clip) return;
    setRegenningIdx(idx);
    try {
      const res = await post('/edit_queue/regen_title', {
        clip_path:        clip.clip_path || clip.path || '',
        current_title:    clip.title || '',
        description:      clip.description || '',
        highlight_reason: clip.highlight_reason || '',
        custom_prompt:    titlePrompt || config.title_prompt || null,
      });
      const data = await res.json();
      if (!res.ok) {
        throw new Error(data.detail || 'Lỗi tạo tiêu đề AI');
      }
      if (data.title) {
        setEditQueue(prev => prev.map((item, i) => i === idx ? {
          ...item,
          title: data.title,
          title_error: false,
          title_error_msg: '',
          suggested_titles: data.suggested_titles || (item.suggested_titles ? [data.title, ...item.suggested_titles.filter(t => t !== data.title)] : [data.title]),
        } : item));
      }
    } catch (err) {
      const msg = err?.message || err;
      notify(`Tạo lại tiêu đề thất bại: ${msg}`, 'error');
      setEditQueue(prev => prev.map((item, i) => i === idx ? {
        ...item,
        title_error: true,
        title_error_msg: String(msg),
      } : item));
    } finally {
      setRegenningIdx(-1);
    }
  };

  const retryAllFailedTitles = async () => {
    try {
      const res = await post('/edit_queue/retry_all_failed_titles', {});
      const data = await res.json();
      if (data.count > 0) {
        notify(`🔄 Đang thử lại tạo tiêu đề AI cho ${data.count} clip lỗi (xoay key tự động)...`, 'info');
      } else {
        notify('Không có clip nào bị lỗi tiêu đề.', 'info');
      }
    } catch (err) {
      notify(`Lỗi: ${err?.message || err}`, 'error');
    }
  };

  const DEFAULT_PROMPT_HINT = `You generate short, viral, emotionally-charged YouTube Shorts / TikTok titles for bodycam footage.

Clip context:
- Description: {description}
- Highlight reason: {highlight_reason}
- Previous title: {old_title}

Rules:
1. ALL CAPS, 3-8 words max.
2. No hashtags, no emoji, no quotes.
3. Must be emotionally gripping — shock, urgency, outrage, or triumph.
4. Output ONLY the title, nothing else.`;

  // ── State fetch helpers (called on-demand by SSE events or fallback poll) ──
  const fetchVideos = React.useCallback(async () => {
    try {
      const vR = await fetch(`${API}/videos`).then(r => r.json());
      const vids = vR.videos || [];
      setVideos(vids);
      setIsAnalyzing(Boolean(vR.is_analyzing) || vids.some(v => v.status === 'uploading' || v.status === 'analyzing'));
      if (selVideo) {
        const upd = vids.find(v => v.path === selVideo.path);
        if (upd && (upd.status !== selVideo.status ||
          (upd.candidates?.length ?? 0) !== (selVideo.candidates?.length ?? 0) ||
          upd.error !== selVideo.error)) setSelVideo(upd);
      }
    } catch {}
  }, [selVideo]);

  const fetchQueue = React.useCallback(async () => {
    try {
      const eqR = await fetch(`${API}/edit_queue`).then(r => r.json());
      const serverClips = eqR.clips || [];
      setEditQueue(prev => {
        if (!editQueueInited.current) { editQueueInited.current = true; return serverClips; }
        const serverMap = new Map(serverClips.map(c => [c.clip_path || c.path, c]));
        const merged = prev
          .filter(c => serverMap.has(c.clip_path || c.path))
          .map(c => {
            const sc = serverMap.get(c.clip_path || c.path);
            const key = c.clip_path || c.path;
            const pending = pendingTitleUpdatesRef.current.get(key);
            // If user recently modified the title locally within 5s or sync is pending, retain local title
            const useLocalTitle = pending && (Date.now() - pending.time < 5000);
            return {
              ...c,
              ...sc,
              title: useLocalTitle ? c.title : (sc.title !== undefined ? sc.title : c.title),
            };
          });
        const prevPaths = new Set(prev.map(c => c.clip_path || c.path));
        const added = serverClips.filter(c => !prevPaths.has(c.clip_path || c.path));
        return [...merged, ...added];
      });
    } catch {}
  }, []);

  const fetchBatches = React.useCallback(async () => {
    try {
      const res = await fetch(`${API}/batches`).then(r => r.json());
      if (res && res.batches) {
        setBatches(res.batches);
        setActiveBatchId(res.active_batch_id || 'default');
      }
    } catch {}
  }, []);

  const switchBatch = async (id) => {
    try {
      const r = await post('/batches/switch', { batch_id: id });
      const res = await r.json();
      if (res.status === 'ok') {
        setActiveBatchId(res.active_batch_id);
        setEditQueue(res.clips || []);
        setSelEditIdx(-1);
        setSelEditIdxs(new Set());
        fetchBatches();
      }
    } catch (e) {
      notify(`Lỗi chuyển cụm: ${e}`, 'error');
    }
  };

  const createNewBatch = async () => {
    const name = await openPrompt({
      title: 'Tạo cụm video mới',
      message: 'Nhập tên cho cụm video mới:',
      defaultValue: `Cụm ${batches.length + 1}`,
      confirmLabel: 'Tạo cụm',
    });
    if (!name || !name.trim()) return;
    try {
      const r = await post('/batches/create', { name: name.trim() });
      const res = await r.json();
      if (res.status === 'ok') {
        await switchBatch(res.batch_id);
      }
    } catch (e) {
      notify(`Lỗi tạo cụm: ${e}`, 'error');
    }
  };

  const deleteBatch = async (id, e) => {
    e?.stopPropagation();
    const ok = await openConfirm({
      title: 'Xóa cụm video',
      message: 'Bạn có chắc muốn xóa cụm này không? Toàn bộ clip trong cụm này sẽ bị xóa khỏi hàng đợi.',
      confirmLabel: 'Xóa cụm',
      danger: true,
    });
    if (!ok) return;
    try {
      const r = await post('/batches/delete', { batch_id: id });
      const res = await r.json();
      if (res.status === 'ok') {
        setActiveBatchId(res.active_batch_id);
        setEditQueue(res.clips || []);
        setSelEditIdx(-1);
        setSelEditIdxs(new Set());
        fetchBatches();
      } else {
        notify(res.detail || 'Không thể xóa cụm', 'error');
      }
    } catch (err) {
      notify(`Không thể xóa cụm: ${err}`, 'error');
    }
  };

  const saveBatchName = async () => {
    if (!batchNameInput.trim()) return;
    try {
      await post('/batches/rename', { batch_id: activeBatchId, name: batchNameInput.trim() });
      setIsEditingBatchName(false);
      fetchBatches();
    } catch (e) {
      notify(`Lỗi đổi tên cụm: ${e}`, 'error');
    }
  };

  const pickBatchOutputFolder = async (batchId) => {
    try {
      const r = await post('/dialog/pick_folder', { batch_id: batchId });
      const res = await r.json();
      const folder = res?.folder || res?.path;
      if (folder) {
        await post('/batches/update_folder', { batch_id: batchId, output_folder: folder });
        await fetchBatches();
      }
    } catch (e) {
      notify(`Lỗi chọn thư mục: ${e}`, 'error');
    }
  };

  const fetchExport = React.useCallback(async () => {
    try { setExportProg(await fetch(`${API}/export/status`).then(r => r.json())); } catch {}
  }, []);

  const fetchBulkCutStatus = React.useCallback(async () => {
    try {
      const d = await fetch(`${API}/candidates/bulk_cut_status`).then(r => r.json());
      if (d && typeof d === 'object') setBulkCutProg(d);
    } catch {}
  }, []);

  const isBulkCutting = sendAllVideosBusy || sendAllBusy || bulkCutProg.status === 'running' || bulkCutProg.status === 'stopping';
  const isBulkStopping = bulkCutProg.status === 'stopping';
  const bulkDone = bulkCutProg.completed ?? 0;
  const bulkTotal = bulkCutProg.total || (sendAllBusy ? (selVideo?.candidates?.length || 0) : totalAllCandidates);
  const bulkPct = bulkTotal > 0 ? Math.min(100, Math.round((bulkDone / bulkTotal) * 100)) : 0;

  // ── SSE connection — replaces interval polling ──────────────────────────────
  // Receives push events from server; falls back to a slow 30s safety poll.
  // During active analysis also runs a 3s poll for video status (frequent transitions).
  useEffect(() => {
    // Initial load
    Promise.all([fetchVideos(), fetchQueue(), fetchBatches(), fetchExport(), fetchBulkCutStatus(),
      fetch(`${API}/logs?n=150`).then(r => r.json()).then(d => setLogs(d.logs || [])).catch(() => {})
    ]);

    const es = new EventSource(`${API}/events`);

    es.onmessage = async (e) => {
      try {
        const evt = JSON.parse(e.data);
        switch (evt.type) {
          case 'log':
            setLogs(prev => {
              const entry = { text: evt.data.text, level: evt.data.level, timestamp: evt.data.ts };
              const next  = [...prev, entry];
              return next.length > 500 ? next.slice(-500) : next;
            });
            break;
          case 'videos_changed':
            await fetchVideos();
            break;
          case 'queue_changed':
            await fetchQueue();
            await fetchBatches();
            break;
          case 'batches_changed':
            await fetchBatches();
            await fetchQueue();
            break;
          case 'export_changed':
            await fetchExport();
            break;
          case 'bulk_cut_changed':
            if (evt.data && typeof evt.data === 'object') {
              setBulkCutProg(evt.data);
            } else {
              await fetchBulkCutStatus();
            }
            break;
          case 'encoders_ready':
            if (evt.data && Array.isArray(evt.data.encoders)) {
              setEncoders(evt.data.encoders);
              const bestEnc = evt.data.best;
              if (bestEnc && bestEnc !== 'libx264') {
                setConfig(prev => (
                  !prev.export_encoder || prev.export_encoder === 'libx264'
                    ? { ...prev, export_encoder: bestEnc }
                    : prev
                ));
              }
            }
            break;
          // heartbeat / connected — no action needed
        }
      } catch {}
    };

    es.onerror = () => {
      // SSE disconnected — browser auto-reconnects; fetchVideos on reconnect covers any gap
    };

    // 30s safety fallback poll — catches any events missed during SSE gaps/reconnects
    const fallbackIv = setInterval(() => {
      Promise.all([fetchVideos(), fetchQueue(), fetchBatches(), fetchExport(), fetchBulkCutStatus()]);
    }, 30_000);

    return () => { es.close(); clearInterval(fallbackIv); };
  }, []);   // run once; fetchVideos/Queue/Export are stable useCallbacks

  // Fast 3s poll ONLY while analysis is active (frequent status transitions not in SSE)
  useEffect(() => {
    if (!isAnalyzing) return;
    const iv = setInterval(fetchVideos, 3000);
    return () => clearInterval(iv);
  }, [isAnalyzing, fetchVideos]);

  // Fast 1s fallback poll ONLY while bulk cut/download is active
  useEffect(() => {
    if (!isBulkCutting) return;
    const iv = setInterval(fetchBulkCutStatus, 1000);
    return () => clearInterval(iv);
  }, [isBulkCutting, fetchBulkCutStatus]);



  // ── auto-scroll log ──
useEffect(() => { if (logRef.current) logRef.current.scrollTop = logRef.current.scrollHeight; }, [logs]);

  // ???? Preview: Ultra-fast OpenCV background rendering ??????????????????????????????????
  // ── Fetch as binary ──
  // Preview: OpenCV background rendering — skip while playing (canvas is live, preview is hidden behind it)
  useEffect(() => {
    if (tab !== 'edit' || !currentEditItem || isPlaying) return;
    if (prevTimer.current) clearTimeout(prevTimer.current);
    prevTimer.current = setTimeout(async () => {
      try {
        const r = await fetch(`${API}/preview`, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json', 'Accept': 'image/jpeg' },
          body: JSON.stringify({
            clip_path: currentEditItem.clip_path || currentEditItem.path || '',
            title: '',
            no_title: true,
            width: SW, height: SH,
            state: currentEditItem.state,
          }),
        });
        if (!r.ok) { setPreviewErr('Preview Error'); return; }
        const blob = await r.blob();
        const objectUrl = URL.createObjectURL(blob);
        const img = new window.Image();
        img.onload = () => {
          setPreviewUrl(prev => {
            if (prev) URL.revokeObjectURL(prev); // ── FREES GPU TEXTURE MEMORY IN CHROMIUM IMMEDIATELY ────────────────────────────────────────────────────────
return objectUrl;
          });
          setPreviewErr('');
        };
        img.src = objectUrl;
      } catch (e) { setPreviewErr(String(e)); }
    }, 60);
    return () => { if (prevTimer.current) clearTimeout(prevTimer.current); };
  }, [tab, currentEditItem, isPlaying]);

  // ── Window-level pointer drag (text move + draw blur box) ──
  // IMPORTANT: drawStartRef (not state) is used so the closure never goes stale.
  // This avoids remove+readd of window listeners on every mouse move (which caused rubber band to lag).
  useEffect(() => {
    const onMove = (e) => {
      // ── Draw blur box rubber band ──
      if (drawMode && drawStartRef.current && canvasRef.current) {
        const rect = canvasRef.current.getBoundingClientRect();
        const normX = Math.max(0, Math.min(1, (e.clientX - rect.left) / (rect.width || 1)));
        const normY = Math.max(0, Math.min(1, (e.clientY - rect.top) / (rect.height || 1)));
        setDrawCurrent({ x: normX * SW, y: normY * SH });
        return;
      }
      // ── Text-box drag (delta-based so box doesn't jump to cursor) ──
      if (dragActive.current && dragRect.current) {
        const scaleY = FH / dragRect.current.height;
        const scaleX = FW / dragRect.current.width;
        const deltaX = (e.clientX - dragStartPos.current.x) * scaleX;
        const deltaY = (e.clientY - dragStartPos.current.y) * scaleY;
        const newY = Math.round(Math.max(0, Math.min(FH - 20, dragStartText.current.y + deltaY)));
        const newX = Math.round(Math.max(-(FW / 2 - 40), Math.min(FW / 2 - 40, dragStartText.current.x + deltaX)));
        dragFinalText.current = { text_y: newY, text_x: newX };
        setEditQueue(prev => prev.map((item, i) =>
          i === selEditIdx ? { ...item, state: { ...item.state, text_y: newY, text_x: newX } } : item
        ));
      }

      // ── Subtitle drag (delta-based, 100% unified with Title drag engine) ──
      if (subDragActive.current && dragRect.current) {
        const scaleY = FH / dragRect.current.height;
        const scaleX = FW / dragRect.current.width;
        const deltaX = (e.clientX - dragStartPos.current.x) * scaleX;
        const deltaY = (e.clientY - dragStartPos.current.y) * scaleY;
        const newMargin = Math.round(Math.max(20, Math.min(1800, dragStartSub.current.margin_v - deltaY)));
        const newX = Math.round(Math.max(-500, Math.min(500, dragStartSub.current.x + deltaX)));
        dragFinalSub.current = { sub_margin_v: newMargin, sub_x: newX };
        setEditQueue(prev => prev.map((item, i) =>
          i === selEditIdx ? { ...item, state: { ...item.state, sub_margin_v: newMargin, sub_x: newX } } : item
        ));
      }
    };

    const onUp = (e) => {
      const start = drawStartRef.current;
      if (drawMode && start) {
        // Clear refs and state immediately so UI updates
        drawStartRef.current = null;
        setDrawStart(null);
        setDrawCurrent(null);
        if (canvasRef.current) {
          const rect = canvasRef.current.getBoundingClientRect();
          const normX = Math.max(0, Math.min(1, (e.clientX - rect.left) / (rect.width || 1)));
          const normY = Math.max(0, Math.min(1, (e.clientY - rect.top) / (rect.height || 1)));
          const endX = normX * SW;
          const endY = normY * SH;

          const minX = Math.min(start.x, endX);
          const minY = Math.min(start.y, endY);
          const w = Math.abs(endX - start.x);
          const h = Math.abs(endY - start.y);
          if (w > 8 && h > 8) {
            // F1 v2: store as VIDEO-LOCAL fractions so box follows video when video_y changes
            const { fgX: fx, fgY: fy, fgW: fw, fgH: fh, vw: srcW, vh: srcH } = videoFrameRef.current;
            const clMinX = Math.max(fx, minX), clMinY = Math.max(fy, minY);
            const clMaxX = Math.min(fx + fw, minX + w), clMaxY = Math.min(fy + fh, minY + h);
            const clW = clMaxX - clMinX, clH = clMaxY - clMinY;
            if (clW > 4 && clH > 4) {
              const currentBoxes = editState?.blur_boxes || [];
              patchEdit({
                blur_boxes: [...currentBoxes, {
                  x: (clMinX - fx) / fw, y: (clMinY - fy) / fh,
                  w: clW / fw,           h: clH / fh,
                  id: Date.now(), mode: boxMode,
                  video_rel: true, _vw: srcW, _vh: srcH
                }]
              });
            }
          }
        }
        return;
      }
      if (dragActive.current && dragFinalText.current) {
        patchEdit(dragFinalText.current);
        dragFinalText.current = null;
      }
      dragActive.current = false;

      if (subDragActive.current && dragFinalSub.current) {
        patchEdit(dragFinalSub.current);
        dragFinalSub.current = null;
      }
      subDragActive.current = false;
    };

    window.addEventListener('pointermove', onMove);
    window.addEventListener('pointerup',   onUp);
    return () => { window.removeEventListener('pointermove', onMove); window.removeEventListener('pointerup', onUp); };
    // drawStart and drawCurrent intentionally EXCLUDED from deps — we use drawStartRef so the
    // listener is NOT removed+re-added on every mouse move (which caused the rubber band lag).
  }, [drawMode, editState, patchEdit]);

  const handleCanvasPointerDown = (e) => {
    if (!canvasRef.current) return;
    if (drawMode) {
      const rect = canvasRef.current.getBoundingClientRect();
      const normX = Math.max(0, Math.min(1, (e.clientX - rect.left) / (rect.width || 1)));
      const normY = Math.max(0, Math.min(1, (e.clientY - rect.top) / (rect.height || 1)));
      const pt = { x: normX * SW, y: normY * SH };
      drawStartRef.current = pt;  // update ref immediately — closure in useEffect reads this
      setDrawStart(pt);
      setDrawCurrent(pt);
      e.preventDefault();
      return;
    }

    // Hit-test click inside visible foreground video frame
    const rect = canvasRef.current.getBoundingClientRect();
    const clickX = ((e.clientX - rect.left) / (rect.width || 1)) * SW;
    const clickY = ((e.clientY - rect.top) / (rect.height || 1)) * SH;
    const vf = videoFrameRef.current;

    if (vf) {
      const cL = editState?.crop_left ?? 0;
      const cR = editState?.crop_right ?? 0;
      const cT = editState?.crop_top ?? editState?.source_mask_top ?? 0;
      const cB = editState?.crop_bottom ?? ((editState?.source_mask_mode === 'bottom' || editState?.source_mask_mode === 'both') ? (editState?.source_mask_bottom ?? 0) : 0);

      const vx = vf.fgX + cL * vf.fgW;
      const vy = vf.fgY + cT * vf.fgH;
      const vw = Math.max(10, vf.fgW * (1 - cL - cR));
      const vh = Math.max(10, vf.fgH * (1 - cT - cB));

      if (clickX >= vx && clickX <= vx + vw && clickY >= vy && clickY <= vy + vh) {
        startVideoMove(e);
        return;
      }
    }

    // Clicked on blank canvas backdrop: clear active selection
    setSelectedLayer({ type: null, id: null });
    setIsCroppingVideo(false);
    setSelOverlayIdx(-1);
    setSelBlurBoxIdx(-1);
  };

  // ── Keyboard listener for Spacebar ──
  // play/pause in Tab 2 Edit
  useEffect(() => {
    const onKey = (e) => {
      if (tab === 'edit' && e.code === 'Space' && e.target.tagName !== 'INPUT' && e.target.tagName !== 'TEXTAREA') {
        setIsPlaying(p => !p);
        e.preventDefault();
      }
      // F4: Ctrl+Z undo
      if ((e.ctrlKey || e.metaKey) && e.key === 'z' && e.target.tagName !== 'INPUT' && e.target.tagName !== 'TEXTAREA') {
        e.preventDefault();
        applyUndo();
      }
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [tab, applyUndo]);

  // ── Keep a ref to editState so the RAF draw loop and paintFrame always see the latest values ──
  const editStateRef = useRef(editState);

  // ── Standalone Canvas Paint Function (CapCut-style compositor) ──
  // Paints background (blur/image/video) + transformed foreground video (scale, aspect-ratio, mask, flip, color grade)
  const paintFrame = useCallback(() => {
    const v   = videoRef.current;
    const cvs = videoCanvasRef.current;
    if (!v || !cvs) return;

    const ctx = cvs.getContext('2d');
    const { videoWidth: vw, videoHeight: vh } = v;
    ctx.clearRect(0, 0, cvs.width, cvs.height);

    if (vw && vh) {
      const CW = cvs.width;
      const CH = cvs.height;
      const st = editStateRef.current;
      const { CW: dW, CH: dH } = frameDims(st?.frame);

      const effectiveVideoDur = (st?.video_trim_dur > 0 && st.video_trim_dur < (v.duration || duration || 9999))
        ? st.video_trim_dur
        : (v.duration || duration || 9999);

      // If current playback time is past trimmed video length, show black screen (matches FFmpeg tpad)
      if (currentTime > effectiveVideoDur + 0.05) {
        ctx.fillStyle = '#000000';
        ctx.fillRect(0, 0, CW, CH);
        return;
      }

      // 1. Background layer: blur (default) | custom image | custom video
      const rawBgType = st?.bg_type || 'blur';
      const isImgVid = rawBgType === 'image' && st?.bg_image_path && /\.(mp4|mov|webm|mkv|avi|ts|m4v)$/i.test(st.bg_image_path);
      const bgType = isImgVid ? 'video' : rawBgType;
      const bgSrc  = bgType === 'image' ? bgImageRef.current
                   : bgType === 'video' ? bgVideoRef.current
                   : null;
      const bgEl   = (bgSrc && (bgSrc.complete !== false) && (bgSrc.naturalWidth > 0 || bgSrc.videoWidth > 0)) ? bgSrc : null;
      const drawEl = bgEl || v; // fallback to video if custom bg not ready
      const { naturalWidth: bgNW, naturalHeight: bgNH, videoWidth: bgVW, videoHeight: bgVH } = drawEl;
      const bgW0   = bgNW || bgVW || vw;
      const bgH0   = bgNH || bgVH || vh;

      const cropTop  = st?.crop_top ?? st?.source_mask_top ?? 0.0;
      const cropBottom = st?.crop_bottom ?? ((st?.source_mask_mode === 'bottom' || st?.source_mask_mode === 'both')
                       ? (st?.source_mask_bottom ?? 0.0) : 0.0);
      const cropLeft   = st?.crop_left ?? 0.0;
      const cropRight  = st?.crop_right ?? 0.0;

      ctx.save();
      if (!bgEl || bgType === 'blur') {
        // Default: blurred video fill (matches FFmpeg export crop shift when cropTop > 0)
        const srcSY = cropTop > 0 ? vh * cropTop : 0;
        const srcSH = Math.max(1, vh * (1 - cropTop - cropBottom));
        const srcSX = cropLeft > 0 ? vw * cropLeft : 0;
        const srcSW = Math.max(1, vw * (1 - cropLeft - cropRight));

        const coverScale = Math.max(CW / srcSW, CH / srcSH);
        const bgW = srcSW * coverScale * 1.05;
        const bgH = srcSH * coverScale * 1.05;
        const bgX = (CW - bgW) / 2;
        const bgY = (CH - bgH) / 2;

        ctx.filter = 'blur(22px) brightness(0.6) saturate(1.2)';
        ctx.drawImage(v, srcSX, srcSY, srcSW, srcSH, bgX, bgY, bgW, bgH);
        ctx.filter = 'none';
      } else if (bgCacheRef.current && bgType === 'image') {
        // Fast path: draw from pre-scaled offscreen cache (pixel copy)
        ctx.drawImage(bgCacheRef.current, 0, 0, CW, CH);
      } else {
        // Fallback: draw directly from element (custom video or raw image)
        const coverScale = Math.max(CW / bgW0, CH / bgH0);
        const bgW = bgW0 * coverScale * 1.05;
        const bgH = bgH0 * coverScale * 1.05;
        const bgX = (CW - bgW) / 2;
        const bgY = (CH - bgH) / 2;
        ctx.drawImage(drawEl, bgX, bgY, bgW, bgH);
      }
      ctx.restore();

      // 2. Foreground: video with edit transforms (contain scale, offset, masks, flips, color grade)
      const wScale   = st?.video_w_scale ?? 1.0;
      const hScale   = st?.video_h_scale ?? 1.0;
      const videoX   = st?.video_x       ?? 0;
      const videoY   = st?.video_y       ?? 0;
      const flipH    = st?.flip_h ?? false;
      const flipV    = st?.flip_v ?? false;
      const colorGrade = st?.color_grade ?? false;
      const sat      = st?.saturation ?? 1.0;
      const hueShift = st?.hue_shift ?? 0;
      const microRotate = st?.micro_rotate ?? false;
      const smartZoom = st?.smart_zoom ?? false;
      const vignette = st?.vignette ?? false;
      const vignetteStrength = st?.vignette_strength ?? 50;

      const containScale = Math.min(CW / vw, CH / vh);
      const fgW = vw * containScale * wScale;
      const fgH = vh * containScale * hScale;

      const xOffset = (videoX / dW) * CW;
      const yOffset = (videoY / dH) * CH;
      const fgX = (CW - fgW) / 2 + xOffset;
      const fgY = (CH - fgH) / 2 + yOffset;
      // F1: persist video bounds so HTML handles + blur-box coords can be mapped
      videoFrameRef.current = { fgX, fgY, fgW, fgH, vw, vh, cropTop, cropBottom, cropLeft, cropRight };

      // Crop foreground video using 4-edge crop margins relative to foreground video bounds (fgH, fgY)
      const cropTopPx   = cropTop * fgH;
      const cropBotPx   = cropBottom * fgH;
      const cropLeftPx  = cropLeft * fgW;
      const cropRightPx = cropRight * fgW;
      const fgVisibleLeft = fgX + cropLeftPx;
      const fgVisibleTop  = fgY + cropTopPx;
      const fgVisibleW    = Math.max(0, fgW - cropLeftPx - cropRightPx);
      const fgVisibleH    = Math.max(0, fgH - cropTopPx - cropBotPx);

      ctx.save();
      ctx.beginPath();
      ctx.rect(fgVisibleLeft, fgVisibleTop, fgVisibleW, fgVisibleH);
      ctx.clip();

      // Color filters (Color Grade / Saturation / Hue Shift)
      const filters = [];
      if (colorGrade) {
        filters.push('contrast(1.1) brightness(1.05) saturate(1.18)');
      }
      if (Math.abs(sat - 1.0) > 0.01) {
        filters.push(`saturate(${sat})`);
      }
      if (hueShift !== 0) {
        filters.push(`hue-rotate(${hueShift}deg)`);
      }
      if (filters.length > 0) {
        ctx.filter = filters.join(' ');
      }

      // Center for transforms (flip, micro-rotate)
      const cx = fgX + fgW / 2;
      const cy = fgY + fgH / 2;

      // Apply flip & micro-rotate transforms around the foreground video center
      if (flipH || flipV || microRotate) {
        ctx.translate(cx, cy);
        if (flipH || flipV) {
          ctx.scale(flipH ? -1 : 1, flipV ? -1 : 1);
        }
        if (microRotate) {
          // Micro-rotate 1.2 degrees (matches FFmpeg rotate=1.2*PI/180)
          ctx.rotate((1.2 * Math.PI) / 180);
        }
        ctx.translate(-cx, -cy);
      }

      // Smart Zoom: 2% crop before scale (matches FFmpeg crop=0.98*iw:0.98*ih)
      if (smartZoom) {
        const zx = vw * 0.01;
        const zy = vh * 0.01;
        ctx.drawImage(v, zx, zy, vw - 2 * zx, vh - 2 * zy, fgX, fgY, fgW, fgH);
      } else {
        ctx.drawImage(v, fgX, fgY, fgW, fgH);
      }

      // Vignette 3D: Soft Gaussian/radial darkening around corners of foreground video
      if (vignette) {
        ctx.filter = 'none';
        const vs = Math.max(5, Math.min(100, Number(vignetteStrength)));
        const maxR = Math.sqrt((fgW / 2) ** 2 + (fgH / 2) ** 2);
        const innerR = Math.max(0, maxR * (0.45 - (vs / 100) * 0.25));
        const grad = ctx.createRadialGradient(cx, cy, innerR, cx, cy, maxR);
        const edgeAlpha = Math.min(0.95, 0.25 + (vs / 100) * 0.65);
        grad.addColorStop(0, 'rgba(0,0,0,0)');
        grad.addColorStop(0.5, `rgba(0,0,0,${(edgeAlpha * 0.15).toFixed(3)})`);
        grad.addColorStop(0.8, `rgba(0,0,0,${(edgeAlpha * 0.60).toFixed(3)})`);
        grad.addColorStop(1, `rgba(0,0,0,${edgeAlpha.toFixed(3)})`);

        ctx.fillStyle = grad;
        ctx.fillRect(fgX, fgY, fgW, fgH);
      }

      ctx.restore();


      // F1: Render blur boxes ON the canvas — actual blur from source video pixels
      // Coordinates: box.x/y/w/h in design-canvas (dW×dH) space; mapped → canvas px
      const nowT = v.currentTime ?? 0;
      for (const box of (st?.blur_boxes || [])) {
        if (box.tracked) continue;
        const stT = box.start_time ?? 0, endT = box.end_time ?? 0;
        if ((stT > 0 || endT > 0) && !(nowT >= stT && (endT <= 0 || nowT <= endT))) continue;

        // Compute canvas position + source video region (two formats)
        let bx, by, bw, bh, sx, sy, sw, sh;
        if (box.video_rel) {
          bx = fgX + box.x * fgW;  by = fgY + box.y * fgH;
          bw = box.w * fgW;         bh = box.h * fgH;
          sx = box.x * vw;          sy = box.y * vh;
          sw = box.w * vw;          sh = box.h * vh;
        } else {
          bx = (box.x / dW) * CW;  by = (box.y / dH) * CH;
          bw = (box.w / dW) * CW;  bh = (box.h / dH) * CH;
          sx = Math.max(0, ((bx - fgX) / fgW) * vw);
          sy = Math.max(0, ((by - fgY) / fgH) * vh);
          sw = Math.min(vw - sx, (bw / fgW) * vw);
          sh = Math.min(vh - sy, (bh / fgH) * vh);
        }
        if (bw < 1 || bh < 1 || sw <= 0 || sh <= 0) continue;

        ctx.save();
        // Clip to the destination box — prevents visual bleed outside
        ctx.beginPath();
        ctx.rect(Math.floor(bx), Math.floor(by), Math.ceil(bw), Math.ceil(bh));
        ctx.clip();

        // Pixelate blur: scale video down to k×k blocks then back up without smoothing.
        // Reuse a single canvas element (pxCvsRef) to avoid per-frame GC pressure at 60fps.
        const k = 6; // block size in canvas px
        const pxW = Math.max(1, Math.ceil(bw / k));
        const pxH = Math.max(1, Math.ceil(bh / k));
        if (!pxCvsRef.current) pxCvsRef.current = document.createElement('canvas');
        const pxCvs = pxCvsRef.current;
        // Only resize the reused canvas when dimensions change (avoids expensive realloc)
        if (pxCvs.width !== pxW) pxCvs.width = pxW;
        if (pxCvs.height !== pxH) pxCvs.height = pxH;
        // Step 1: sample source video at low resolution
        pxCvs.getContext('2d').drawImage(v, sx, sy, sw, sh, 0, 0, pxW, pxH);
        // Step 2: scale back up with no interpolation → visible pixel blocks
        ctx.imageSmoothingEnabled = false;
        ctx.drawImage(pxCvs, 0, 0, pxW, pxH, bx, by, bw, bh);
        ctx.imageSmoothingEnabled = true;

        // Frosted glass tint
        ctx.fillStyle = 'rgba(180,210,255,0.12)';
        ctx.fillRect(bx, by, bw, bh);

        ctx.restore();

      }

    }
  }, []);

  // ── Immediate re-paint when paused and user tweaks any edit setting ──
  useEffect(() => {
    editStateRef.current = editState;
    if (!isPlaying && videoRef.current && videoRef.current.readyState >= 2) {
      paintFrame();
    }
  }, [editState, isPlaying, paintFrame]);

  // ── Pre-render custom background image into an offscreen canvas ──
  useEffect(() => {
    const imgPath = editState?.bg_image_path;
    if (editState?.bg_type !== 'image' || !imgPath) {
      bgCacheRef.current = null;
      if (!isPlaying && videoRef.current && videoRef.current.readyState >= 2) {
        paintFrame();
      }
      return;
    }
    const img = bgImageRef.current;
    if (!img) return;

    const buildCache = () => {
      if (!img.naturalWidth || !img.naturalHeight) return;
      const CW = SW, CH = SH;
      const off = document.createElement('canvas');
      off.width = CW; off.height = CH;
      const ctx = off.getContext('2d');
      const r  = img.naturalWidth / img.naturalHeight;
      const tr = CW / CH;
      const s  = r > tr ? CH / img.naturalHeight : CW / img.naturalWidth;
      const bw = img.naturalWidth  * s * 1.05;
      const bh = img.naturalHeight * s * 1.05;
      ctx.drawImage(img, (CW - bw) / 2, (CH - bh) / 2, bw, bh);
      bgCacheRef.current = off;
      if (!isPlaying && videoRef.current && videoRef.current.readyState >= 2) {
        paintFrame();
      }
    };

    if (img.complete && img.naturalWidth > 0) {
      buildCache();
    } else {
      img.onload = buildCache;
    }
  }, [editState?.bg_image_path, editState?.bg_type, isPlaying, paintFrame, SW, SH]);

  const currentTimeRef = useRef(currentTime);
  useEffect(() => {
    currentTimeRef.current = currentTime;
  }, [currentTime]);

  // ── Drive the canvas render loop when playing / repaint on pause & seek ──
  useEffect(() => {
    const v   = videoRef.current;
    const cvs = videoCanvasRef.current;
    if (!v || !cvs) return;

    const cancelLoop = () => {
      if (rafRef.current) { cancelAnimationFrame(rafRef.current); rafRef.current = null; }
    };

    if (!isPlaying) {
      v.pause();
      cancelLoop();
      const repaint = () => { if (v.readyState >= 2) paintFrame(); };
      repaint();
      v.addEventListener('seeked', repaint);
      return () => v.removeEventListener('seeked', repaint);
    }

    const st = editStateRef.current;
    const origVidDur = v.duration || duration || 16;
    const effectiveVidDur = (st?.video_trim_dur > 0 && st.video_trim_dur < origVidDur)
      ? st.video_trim_dur
      : origVidDur;
    const caOffset = st?.custom_audio_offset || 0;
    const caTrimStart = st?.custom_audio_trim_start || 0;
    const caTrimDur = (st?.custom_audio_trim_dur > 0)
      ? st.custom_audio_trim_dur
      : Math.max(0, (st?.custom_audio_dur || 0) - caTrimStart);
    const effectiveAudioEnd = st?.custom_audio_path ? (caOffset + caTrimDur) : 0;
    const masterDur = Math.max(effectiveVidDur, effectiveAudioEnd, 1);

    if (currentTimeRef.current < effectiveVidDur) {
      v.currentTime = currentTimeRef.current;
      v.play().catch(() => {});
    } else {
      v.pause();
    }

    let lastTick = performance.now();
    let lastDrawTime = 0;
    const FRAME_MS = 1000 / 30; // ~33ms per frame

    const draw = (timestamp) => {
      const now = performance.now();
      const dt = (now - lastTick) / 1000;
      lastTick = now;

      const currSt = editStateRef.current;
      const curOrigVidDur = v.duration || duration || 16;
      const curEffVidDur = (currSt?.video_trim_dur > 0 && currSt.video_trim_dur < curOrigVidDur)
        ? currSt.video_trim_dur
        : curOrigVidDur;
      const curCaOffset = currSt?.custom_audio_offset || 0;
      const curCaTrimStart = currSt?.custom_audio_trim_start || 0;
      const curCaTrimDur = (currSt?.custom_audio_trim_dur > 0)
        ? currSt.custom_audio_trim_dur
        : Math.max(0, (currSt?.custom_audio_dur || 0) - curCaTrimStart);
      const curEffAudioEnd = currSt?.custom_audio_path ? (curCaOffset + curCaTrimDur) : 0;
      const curMasterDur = Math.max(curEffVidDur, curEffAudioEnd, 1);

      let nextT = currentTimeRef.current;
      if (currentTimeRef.current < curEffVidDur && !v.paused) {
        nextT = v.currentTime;
        if (nextT >= curEffVidDur) {
          v.pause();
          nextT = curEffVidDur;
        }
      } else {
        nextT = currentTimeRef.current + dt;
      }

      if (nextT >= curMasterDur) {
        setIsPlaying(false);
        setCurrentTime(0);
        v.currentTime = 0;
        cancelLoop();
        paintFrame();
        return;
      }

      setCurrentTime(nextT);

      if (timestamp - lastDrawTime >= FRAME_MS) {
        paintFrame();
        lastDrawTime = timestamp;
      }
      rafRef.current = requestAnimationFrame(draw);
    };

    rafRef.current = requestAnimationFrame(draw);
    return cancelLoop;
  }, [isPlaying, paintFrame, duration]);


  // ── Reset when switching clips — clear canvas immediately so no stale frame shows ──
useEffect(() => {
    const v = videoRef.current;
    setVideoLoaded(false);
    setIsPlaying(false);
    setCurrentTime(0);
    // Clear canvas right away so we don't flash the previous video's last frame
    const cvs = videoCanvasRef.current;
    if (cvs) {
      const ctx = cvs.getContext('2d');
      ctx.clearRect(0, 0, cvs.width, cvs.height);
    }
    if (!v) return;
    v.pause();
    v.currentTime = 0;
  }, [currentEditItem?.clip_path, currentEditItem?.path]);

  // Speed ±2% live preview: set HTML5 playbackRate so the preview actually plays faster.
  // Exact match to app.py: atempo=1.0204 (2% speed increase = 1/0.98 ≈ 1.0204).
  useEffect(() => {
    const v = videoRef.current;
    if (!v) return;
    v.playbackRate = editState?.speed_tweak ? 1.0204 : 1.0;
  }, [editState?.speed_tweak]);

  // ── Custom Audio Live Synchronization ──
  useEffect(() => {
    const v = videoRef.current;
    const a = customAudioRef.current;
    if (v) {
      const origVol = editState?.custom_audio_path ? (editState?.orig_volume ?? 0) : 100;
      v.volume = Math.max(0, Math.min(1.0, origVol / 100.0));
    }
    if (!a) return;

    if (!editState?.custom_audio_url || !editState?.custom_audio_path) {
      a.pause();
      return;
    }

    const custVol = (editState?.custom_volume ?? 100) / 100.0;
    a.volume = Math.max(0, Math.min(1.0, custVol));

    const offset = editState?.custom_audio_offset || 0;
    const trimStart = editState?.custom_audio_trim_start || 0;
    const rawDur = editState?.custom_audio_dur || a.duration || 9999;
    const trimDur = (editState?.custom_audio_trim_dur > 0)
      ? editState.custom_audio_trim_dur
      : Math.max(0, rawDur - trimStart);

    const progressInClip = currentTime - offset;

    if (isPlaying) {
      if (progressInClip >= 0 && progressInClip < trimDur) {
        const targetAudioTime = trimStart + progressInClip;
        if (Math.abs(a.currentTime - targetAudioTime) > 0.15) {
          a.currentTime = targetAudioTime;
        }
        if (a.paused) {
          a.play().catch(() => {});
        }
      } else {
        a.pause();
      }
    } else {
      a.pause();
      if (progressInClip >= 0 && progressInClip <= trimDur) {
        a.currentTime = trimStart + progressInClip;
      }
    }
  }, [
    isPlaying, currentTime,
    editState?.custom_audio_url, editState?.custom_audio_path,
    editState?.custom_audio_offset, editState?.custom_audio_trim_start,
    editState?.custom_audio_trim_dur, editState?.custom_volume,
    editState?.orig_volume, editState?.custom_audio_dur
  ]);


  // ── Config save helper ──
const updateCfg = useCallback(async (p) => {
    const next = { ...config, ...p };
    setConfig(next);
  // ── Never send video_files from the frontend ──
  // that list is managed exclusively
  // ── by the backend ──
  // (add/remove endpoints). Sending it here would overwrite the
    // server's in-memory list with a stale/empty frontend copy.
  // ── eslint-disable-next-line no-unused-vars ──
const { video_files, ...safePayload } = next;
    try { await post('/config', safePayload); } catch {}
  }, [config]);

  // ── Actions ──
const addFiles = async () => {
    await post('/dialog/pick_files', {});
    const r = await fetch(`${API}/videos`).then(res => res.json());
    setVideos(r.videos || []);
  };
  const pickFolder = () =>
    post('/dialog/pick_folder', { batch_id: activeBatchId })
      .then(r => r.json())
      .then(d => {
        const folder = d?.folder || d?.path;
        if (folder) {
          setConfig(p => ({ ...p, output_folder: folder }));
          fetchBatches();
        }
      });
  const lastOpenFolderRef = useRef(0);
  const openOutput = (folder = null) => {
    const now = Date.now();
    if (now - lastOpenFolderRef.current < 750) return;
    lastOpenFolderRef.current = now;
    const f = (typeof folder === 'string' && folder.trim()) ? folder.trim() : (config.output_folder || '');
    post('/system/open_output', f ? { folder: f, path: f } : {});
  };
  const openRawCuts = (folder = null) => {
    const now = Date.now();
    if (now - lastOpenFolderRef.current < 750) return;
    lastOpenFolderRef.current = now;
    const f = (typeof folder === 'string' && folder.trim()) ? folder.trim() : (config.output_folder || '');
    post('/system/open_raw_cuts', f ? { folder: f, path: f } : {});
  };
  const clearAll = async () => {
    await post('/videos/clear', {});
    setSelVideo(null);
    setVideos([]);
  };
  const removeVideo = async (p) => {
    await post('/videos/remove', { path: p });
    if (selVideo?.path === p) setSelVideo(null);
    const r = await fetch(`${API}/videos`).then(res => res.json());
    setVideos(r.videos || []);
  };

  const startAnalysis = async () => {
    const unanalyzed = (videos || []).filter(v => v.status !== 'done');
    if (videos.length > 0 && unanalyzed.length === 0) {
      const reRun = await openConfirm({
        title: 'Phân tích lại toàn bộ?',
        message: 'Tất cả video trong danh sách đã được phân tích xong.\n\nBạn có muốn phân tích lại TOÀN BỘ danh sách không?',
        confirmLabel: 'Phân tích lại',
      });
      if (!reRun) return;
      const r = await post('/analyze/start', { mode: analysisMode, force_all: true, clip_duration: clipDuration });
      if (!r.ok) { const d = await r.json(); notify(d.detail || 'Không thể khởi chạy phân tích', 'error'); }
      return;
    }
    const r = await post('/analyze/start', { mode: analysisMode, clip_duration: clipDuration });
    if (!r.ok) { const d = await r.json(); notify(d.detail || 'Không thể khởi chạy phân tích', 'error'); }
  };
  const retryErrors  = () => post('/analyze/start', { mode: analysisMode, retry_errors: true, clip_duration: clipDuration });
  const stopAnalysis = () => post('/analyze/stop', {});
  const stopExport   = () => post('/export/stop', {});
  const stopBulkCut  = async (e) => {
    e?.stopPropagation();
    setBulkCutProg(prev => ({ ...prev, status: 'stopping', current: 'Đang dừng tải/cắt…' }));
    try {
      await post('/candidates/stop_bulk_cut', {});
    } catch {}
  };
  // ── YouTube Direct Visual Analysis & Naming Mode Handlers ──
  const handleUpdatePrefix = (val) => {
    const fallbackPfx = config?.naming_mode === 'dong' ? 'Đ' : 'COP';
    const clean = (val || '')
      .replace(/[<>:"/\\|?*\x00-\x1f\s]/g, '')
      .toLocaleUpperCase('vi-VN')
      .slice(0, 12);
    const sanitized = clean ? sanitizePrefix(clean, fallbackPfx) : '';
    setYtCodePrefix(clean);
    localStorage.setItem('ytCodePrefix', sanitized || fallbackPfx);
    updateCfg({ youtube_code_prefix: sanitized || fallbackPfx });
  };

  const handleSwitchNamingMode = useCallback((nextMode) => {
    const mode = nextMode === 'dong' ? 'dong' : 'default';
    updateCfg({ naming_mode: mode });
  }, [updateCfg]);

  const handleAnalyzeYouTube = async () => {
    const url = ytUrl.trim();
    if (!url) {
      setYtError('Vui lòng dán link YouTube hợp lệ.');
      return;
    }
    setYtError('');
    setYtStatus('analyzing');
    setYtLoadingMsg('Gemini AI đang xem video trực tiếp từ YouTube và phân tích hình ảnh...');
    setYtInfo(null);
    setYtCandidates([]);
    setYtDownloadedSet(new Set());

    try {
      const res = await post('/youtube/analyze', { url, mode: ytMode, prefix: ytCodePrefix || 'COP', clip_duration: clipDuration });
      if (!res.ok) {
        const errData = await res.json().catch(() => ({ detail: 'Phân tích thất bại' }));
        throw new Error(errData.detail || 'Phân tích thất bại');
      }
      const data = await res.json();
      setYtInfo(data.info || null);
      setYtCandidates(data.candidates || []);
      setYtStatus('done');
    } catch (err) {
      setYtStatus('error');
      setYtError(err.message || 'Lỗi kết nối máy chủ');
    }
  };

  const checkYtCookies = useCallback(async () => {
    try {
      const res = await fetch(`${API}/youtube/cookies_status`).then(r => r.json());
      setYtCookiesStatus(res || { has_cookies: false, filename: '', size: 0 });
    } catch {}
  }, []);

  useEffect(() => {
    checkYtCookies();
  }, [checkYtCookies]);

  useEffect(() => {
    if (showYtModal) {
      checkYtCookies();
    }
  }, [showYtModal, checkYtCookies]);

  const [updateStatus, setUpdateStatus] = useState(null);
  const [updating, setUpdating] = useState(false);
  const [showSupportModal, setShowSupportModal] = useState(false);
  const [copiedZaloPhone, setCopiedZaloPhone] = useState(false);

  const checkAppUpdate = useCallback(async () => {
    try {
      const res = await fetch(`${API}/update/status?_t=${Date.now()}`, { cache: 'no-store' }).then(r => r.json());
      setUpdateStatus(res);
    } catch {}
  }, []);

  useEffect(() => {
    checkAppUpdate();
    const timer = setInterval(checkAppUpdate, 180000);
    const onFocus = () => checkAppUpdate();
    window.addEventListener('focus', onFocus);
    return () => {
      clearInterval(timer);
      window.removeEventListener('focus', onFocus);
    };
  }, [checkAppUpdate]);

  const handleApplyUpdateInApp = async (skipConfirm = false) => {
    if (!skipConfirm && !updateStatus?.force_update) {
      const ok = await openConfirm({
        title: `Cập nhật lên v${updateStatus?.remote_version || 'mới'}`,
        message: `Tải và cập nhật lên phiên bản ${updateStatus?.remote_version || 'mới'}?\nSau khi cập nhật xong, hãy khởi động lại ứng dụng để sử dụng.`,
        confirmLabel: 'Cập nhật ngay',
      });
      if (!ok) return;
    }
    setUpdating(true);
    try {
      const res = await post('/update/apply', {});
      if (res.ok) {
        const data = await res.json().catch(() => ({}));
        if (data.mode === 'launcher') {
          notify(`🚀 Trình khởi chạy Launcher đã được kích hoạt để tải bản v${updateStatus?.remote_version || 'mới'} và xóa sạch bản cũ!\nVui lòng nhìn cửa sổ OpenCut Bodycam Studio trên màn hình máy tính để theo dõi tiến trình.`, 'success');
        } else {
          notify('🎉 Cập nhật thành công! Vui lòng đóng và mở lại ứng dụng (hoặc bấm Launcher 1-click) để chạy phiên bản mới nhất.', 'success');
        }
        checkAppUpdate();
      } else {
        notify('Cập nhật chưa thành công. Vui lòng tắt ứng dụng và mở lại bằng file Launcher 1-Click để tự động nâng cấp.', 'warning');
      }
    } catch (e) {
      notify(`Lỗi cập nhật: ${e.message}`, 'error');
    } finally {
      setUpdating(false);
    }
  };

  const handleUploadCookieFile = async (e) => {
    const file = e.target.files?.[0];
    if (!file) return;
    try {
      const text = await file.text();
      if (!text || text.length < 10) {
        notify('File cookie trống hoặc không hợp lệ.', 'warning');
        return;
      }
      const res = await post('/youtube/upload_cookies', { content: text, filename: file.name });
      if (res.ok) {
        await checkYtCookies();
        notify('✅ Nạp cookies.txt thành công! Giờ bạn có thể tải video YouTube mà không sợ bị chặn.', 'success');
      } else {
        const err = await res.json().catch(() => ({ detail: 'Lỗi nạp cookie' }));
        notify(`Lỗi: ${err.detail}`, 'error');
      }
    } catch (err) {
      notify(`Lỗi nạp file cookie: ${err.message}`, 'error');
    } finally {
      if (ytCookieFileInputRef.current) ytCookieFileInputRef.current.value = '';
    }
  };

  const handleSaveCookieText = async () => {
    if (!cookieInputText.trim()) return;
    try {
      const res = await post('/youtube/upload_cookies', { content: cookieInputText.trim() });
      if (res.ok) {
        await checkYtCookies();
        setShowCookiePasteModal(false);
        setCookieInputText('');
        notify('✅ Nạp cookies.txt thành công! Giờ bạn có thể tải video YouTube mà không sợ bị chặn.', 'success');
      } else {
        const err = await res.json().catch(() => ({ detail: 'Lỗi nạp cookie' }));
        notify(`Lỗi: ${err.detail}`, 'error');
      }
    } catch (err) {
      notify(`Lỗi: ${err.message}`, 'error');
    }
  };

  const handleQuickPasteCookiesFromClipboard = async () => {
    try {
      const text = await navigator.clipboard.readText();
      if (!text || text.trim().length < 10) {
        setShowCookiePasteModal(true);
        return;
      }
      const res = await post('/youtube/upload_cookies', { content: text.trim() });
      if (res.ok) {
        await checkYtCookies();
        notify(`✅ Đã nạp Cookie YouTube trực tiếp từ Clipboard thành công! (${text.trim().length} bytes)`, 'success');
      } else {
        const err = await res.json().catch(() => ({ detail: 'Lỗi nạp cookie' }));
        notify(`Lỗi: ${err.detail}`, 'error');
      }
    } catch (err) {
      // Browser blocked clipboard permission -> open manual paste modal
      setShowCookiePasteModal(true);
    }
  };

  const handleDeleteCookies = async () => {
    const ok = await openConfirm({
      title: 'Xóa file cookies.txt',
      message: 'Bạn có chắc muốn xóa cookies.txt đã nạp?',
      confirmLabel: 'Xóa cookies',
      danger: true,
    });
    if (!ok) return;
    try {
      await fetch(`${API}/youtube/cookies`, { method: 'DELETE' });
      await checkYtCookies();
      notify('Đã xóa cookies thành công.', 'success');
    } catch (err) {
      notify(`Lỗi: ${err.message}`, 'error');
    }
  };

  // ── YouTube History & Lookup Handlers ──
  const [ytHistoryMeta, setYtHistoryMeta] = useState({ notFound: [], isBatch: false, queriedCount: 0 });

  const fetchYtHistory = useCallback(async (query = '') => {
    setYtHistoryLoading(true);
    try {
      const raw = (query || '').trim();
      if (raw) {
        const res = await post('/youtube/lookup', { query: raw });
        if (res.ok) {
          const data = await res.json();
          // If backend returned batch metadata (lookup_with_meta), use it directly
          if (typeof data.queried_count === 'number') {
            setYtHistoryList(data.results || []);
            setYtHistoryMeta({
              notFound: data.not_found || [],
              isBatch: Boolean(data.is_batch),
              queriedCount: data.queried_count || 0,
            });
            return;
          }
          // Fallback: if running against an un-restarted backend, run smart multi-token batch matching in JS
          const lines = raw.split(/[\r\n,;\t]+/).map(s => s.trim()).filter(Boolean);
          const codeOrUrlRe = /^(?:https?:\/\/\S+|\p{L}[\p{L}\d]{0,11}\d{4,}(?:_[^\s]+)?|[A-Za-z0-9_\-]{11})$/u;
          const tokens = [];
          for (const ln of lines) {
            const parts = ln.split(/\s+/);
            if (parts.length > 1 && parts.every(p => codeOrUrlRe.test(p))) {
              tokens.push(...parts);
            } else {
              tokens.push(ln);
            }
          }
          if (tokens.length <= 1 && (data.results || []).length > 0) {
            setYtHistoryList(data.results || []);
            setYtHistoryMeta({ notFound: [], isBatch: false, queriedCount: 1 });
            return;
          }
          const allRes = await fetch(`${API}/youtube/history?limit=2000`).then(r => r.json());
          const allRecs = allRes.history || [];
          const seen = new Set();
          const matched = [];
          const notFound = [];

          for (const tok of tokens) {
            const stem = tok.replace(/\.(mp4|mkv|mov|webm|avi)$/i, '').trim().normalize('NFC');
            const dongMatch = stem.match(/^(\p{L}[\p{L}\d]*\d{7,})_([^_\s.]{1,12})(?:_(.*))?$/u);
            const dongCode = dongMatch ? `${dongMatch[1]}_${dongMatch[2]}`.toUpperCase() : '';
            const isStrictDong = Boolean(dongMatch && /^[A-Za-z0-9\-]{1,6}$/.test(dongMatch[2]) && /\d/.test(dongMatch[2]) && (dongMatch[3] !== undefined || !stem.includes(' ')));
            const codeCand = (stem.includes('_') ? stem.split('_')[0] : stem).toUpperCase().replace(/_/g, '');
            const qLow = tok.toLowerCase().normalize('NFC');
            let matchedViaDong = '';
            const hits = allRecs.filter(rec => {
              const dongCodes = Array.isArray(rec.dong_codes) ? rec.dong_codes : [];
              const clipNames = Array.isArray(rec.clip_names) ? rec.clip_names : [];
              if (dongCode) {
                const hitDong = dongCodes.some(c => (c || '').toUpperCase().normalize('NFC') === dongCode) ||
                  clipNames.some(cn => (cn || '').toUpperCase().normalize('NFC').startsWith(`${dongCode}_`));
                if (hitDong) {
                  matchedViaDong = dongCode;
                  return true;
                }
                if (isStrictDong) return false;
              }
              const cClean = (rec.asset_code || '').toUpperCase().normalize('NFC').replace(/_/g, '');
              if (cClean && (cClean === codeCand || (codeCand.length === cClean.length + 2 && codeCand.startsWith(cClean) && /^\d+$/.test(codeCand.slice(cClean.length))))) {
                return true;
              }
              return (
                (rec.asset_code || '').toLowerCase().includes(qLow) ||
                (rec.yt_id || '').toLowerCase().includes(qLow) ||
                (rec.title || '').toLowerCase().includes(qLow) ||
                (rec.url || '').toLowerCase().includes(qLow) ||
                clipNames.some(cn => (cn || '').toLowerCase().includes(qLow))
              );
            });
            if (hits.length === 0) {
              notFound.push(tok);
            } else {
              for (const h of hits) {
                const mc = matchedViaDong || '';
                const key = `${h.yt_id || h.asset_code}_${mc}`;
                if (!seen.has(key)) {
                  seen.add(key);
                  matched.push({
                    ...h,
                    ...(mc ? { matched_code: mc } : {}),
                    ...((tokens.length > 1 || mc) ? { matched_query: tok } : {}),
                  });
                }
              }
            }
          }
          setYtHistoryList(matched);
          setYtHistoryMeta({
            notFound,
            isBatch: tokens.length > 1,
            queriedCount: tokens.length,
          });
        }
      } else {
        const res = await fetch(`${API}/youtube/history?limit=200`).then(r => r.json());
        setYtHistoryList(res.history || []);
        setYtHistoryMeta({ notFound: [], isBatch: false, queriedCount: 0 });
      }
    } catch (e) {
      console.error('Fetch YT history error:', e);
    } finally {
      setYtHistoryLoading(false);
    }
  }, []);

  useEffect(() => {
    if (showYtModal && ytBatchTab === 'history') {
      fetchYtHistory(ytHistorySearch);
    }
  }, [showYtModal, ytBatchTab, fetchYtHistory]);

  useEffect(() => {
    if (ytBatchTab === 'history') {
      const timer = setTimeout(() => {
        fetchYtHistory(ytHistorySearch);
      }, 300);
      return () => clearTimeout(timer);
    }
  }, [ytHistorySearch, ytBatchTab, fetchYtHistory]);

  // Real-time duplicate check when user enters a single YouTube URL
  useEffect(() => {
    const trimmed = (ytUrl || '').trim();
    if (!trimmed || trimmed.length < 8) {
      setYtDupCheck(null);
      return;
    }
    const timer = setTimeout(async () => {
      try {
        const res = await post('/youtube/check_url', { url: trimmed, prefix: ytCodePrefix || 'COP' });
        if (res.ok) {
          const data = await res.json();
          setYtDupCheck(data);
        }
      } catch (err) {}
    }, 350);
    return () => clearTimeout(timer);
  }, [ytUrl, ytCodePrefix]);

  const parseYtUrls = (text) => {
    if (!text) return [];
    const ytRegex = /https?:\/\/(?:www\.)?(?:youtube\.com\/(?:watch\?v=|shorts\/)|youtu\.be\/)[a-zA-Z0-9_\-]+[^\s]*/gi;
    const matches = text.match(ytRegex) || [];
    return [...new Set(matches.map(u => u.replace(/[.,;]+$/, '').trim()))];
  };

  const handleBatchAddYouTube = async (analyzeNow = false) => {
    const urls = parseYtUrls(ytBatchText);
    if (urls.length === 0) {
      notify('Vui lòng dán ít nhất 1 link YouTube hợp lệ.', 'warning');
      return;
    }
    setYtBatchBusy(true);
    try {
      const res = await post('/youtube/batch_add', {
        urls,
        analyze_now: analyzeNow,
        mode: ytMode,
        prefix: ytCodePrefix || 'COP',
      });
      if (res.ok) {
        const data = await res.json();
        notify(`✅ Đã thêm ${data.added_count} video YouTube vào hàng đợi Tab 1!${analyzeNow ? ' Hệ thống đang phân tích…' : ''}`, 'success');
        setShowYtModal(false);
        setYtBatchText('');
        try {
          const vR = await fetch(`${API}/videos`).then(r => r.json());
          setVideos(vR.videos || []);
        } catch {}
      } else {
        const err = await res.json().catch(() => ({ detail: 'Lỗi thêm video YouTube' }));
        notify(`Lỗi: ${err.detail}`, 'error');
      }
    } catch (e) {
      notify(`Lỗi: ${e.message}`, 'error');
    } finally {
      setYtBatchBusy(false);
    }
  };

  const downloadSingleCandidate = async (cand, idx, switchTab = true, abortController = null) => {
    // Khởi tạo tiến trình giả lập mượt mà theo từng giai đoạn
    setYtDownloadingMap(prev => ({
      ...prev,
      [idx]: { percent: 12, statusText: 'Đang kết nối YouTube...' }
    }));

    const progressTimer = setInterval(() => {
      setYtDownloadingMap(prev => {
        const cur = prev[idx];
        if (!cur) return prev;
        let nextP = cur.percent;
        let nextText = cur.statusText;
        if (nextP < 40) {
          nextP += 6;
          nextText = 'Đang tải luồng video...';
        } else if (nextP < 75) {
          nextP += 4;
          nextText = 'Đang tải luồng âm thanh...';
        } else if (nextP < 92) {
          nextP += 2;
          nextText = 'Đang ghép lát cắt MP4...';
        }
        return {
          ...prev,
          [idx]: { percent: Math.min(nextP, 92), statusText: nextText }
        };
      });
    }, 350);

    setYtDownloadErrors(prev => {
      const copy = { ...prev };
      delete copy[idx];
      return copy;
    });

    try {
      const res = await post('/youtube/download_to_studio', {
        url: ytUrl.trim(),
        start_time: cand.start_time,
        end_time: cand.end_time,
        title: cand.title || '',
        suggested_titles: cand.suggested_titles || [],
        target: 'edit',
        prefix: ytCodePrefix || 'COP',
        clip_index: cand.id || (idx + 1),
      }, abortController ? { signal: abortController.signal } : {});
      clearInterval(progressTimer);

      if (!res.ok) {
        const errData = await res.json().catch(() => ({ detail: 'Tải đoạn clip thất bại' }));
        throw new Error(errData.detail || 'Tải đoạn clip thất bại');
      }
      const data = await res.json();

      setYtDownloadingMap(prev => ({
        ...prev,
        [idx]: { percent: 100, statusText: 'Hoàn thành 100%!' }
      }));
      await new Promise(r => setTimeout(r, 350));

      setYtDownloadedSet(prev => new Set([...prev, idx]));
      if (data.entry) {
        setEditQueue(prev => [...prev.filter(e => (e.clip_path || e.path) !== (data.entry.clip_path || data.entry.path)), data.entry]);
        if (switchTab) {
          setSelEditIdx(editQueue.length);
          setTab('edit');
        }
      }
    } catch (err) {
      clearInterval(progressTimer);
      if (err?.name === 'AbortError') {
        return;
      }
      const msg = err.message || '';
      setYtDownloadErrors(prev => ({ ...prev, [idx]: msg }));
      if (msg.includes('Sign in to confirm') || msg.includes('cookies.txt') || msg.toLowerCase().includes('bot') || msg.toLowerCase().includes('xác minh')) {
        setShowCookieGuide(true);
        notify(`⚠️ Video này bị YouTube chặn hoặc yêu cầu đăng nhập (Sign in to confirm you're not a bot).\nVui lòng nạp file cookies.txt theo hướng dẫn để tải không bị chặn!`, 'warning');
      } else if (msg.includes('LỖI MẠNG') || msg.toLowerCase().includes('mất kết nối') || msg.toLowerCase().includes('timed out') || msg.toLowerCase().includes('connection')) {
        notify(`📶 Mất kết nối mạng: ${msg}\nVui lòng kiểm tra WiFi/Internet rồi bấm "Thử lại".`, 'error');
      } else {
        notify(`Lỗi tải đoạn clip: ${msg}`, 'error');
      }
    } finally {
      clearInterval(progressTimer);
      if (abortController) {
        ytDownloadAllAbortRef.current.delete(abortController);
      }
      setYtDownloadingMap(prev => {
        const copy = { ...prev };
        delete copy[idx];
        return copy;
      });
    }
  };

  const handleDownloadYtCandidate = async (cand, idx) => {
    if (ytDownloadingMap[idx]) return;
    if (Object.keys(ytDownloadingMap).length >= 3) {
      notify('Hệ thống đang tải tối đa 3 luồng cùng lúc. Vui lòng chờ đoạn clip hiện tại hoàn thành!', 'warning');
      return;
    }
    await downloadSingleCandidate(cand, idx, true);
  };

  const stopDownloadAllYtCandidates = () => {
    ytDownloadAllCancelRef.current = true;
    for (const ctrl of Array.from(ytDownloadAllAbortRef.current)) {
      try { ctrl.abort(); } catch {}
    }
    ytDownloadAllAbortRef.current.clear();
  };

  const handleDownloadAllYtCandidates = async () => {
    if (ytDownloadAllBusy || ytCandidates.length === 0) return;
    ytDownloadAllCancelRef.current = false;
    setYtDownloadAllBusy(true);

    const CONCURRENCY = 3;
    const pending = ytCandidates
      .map((cand, idx) => ({ cand, idx }))
      .filter(({ idx }) => !ytDownloadedSet.has(idx) && !ytDownloadingMap[idx]);

    if (pending.length === 0) {
      setYtDownloadAllBusy(false);
      return;
    }

    setYtDownloadAllProg({ completed: 0, total: pending.length });
    let queue = [...pending];
    const worker = async () => {
      while (queue.length > 0 && !ytDownloadAllCancelRef.current) {
        const item = queue.shift();
        if (!item) break;
        const ctrl = new AbortController();
        ytDownloadAllAbortRef.current.add(ctrl);
        await downloadSingleCandidate(item.cand, item.idx, false, ctrl);
        if (!ytDownloadAllCancelRef.current) {
          setYtDownloadAllProg(prev => ({ ...prev, completed: prev.completed + 1 }));
        }
      }
    };

    const workerCount = Math.min(CONCURRENCY, pending.length);
    const workers = [];
    for (let w = 0; w < workerCount; w++) {
      workers.push(worker());
    }
    await Promise.all(workers);
    setYtDownloadAllBusy(false);
    setYtDownloadAllProg({ completed: 0, total: 0 });
  };

  const handleRedownloadClip = async (clip, idx) => {
    const cp = clip.clip_path || clip.path;
    if (!cp || redownloadingMap[cp]) return;
    setRedownloadingMap(prev => ({ ...prev, [cp]: true }));
    try {
      const res = await post('/edit_queue/redownload', { clip_path: cp });
      if (res.ok) {
        await fetchQueue();
        notify('✅ Đã tải lại clip thành công!');
      } else {
        const err = await res.json().catch(() => ({ detail: 'Lỗi tải lại clip' }));
        notify(`❌ Lỗi tải lại clip:\n${err.detail}`, 'error');
      }
    } catch (e) {
      notify(`❌ Lỗi kết nối máy chủ: ${e.message}`, 'error');
    } finally {
      setRedownloadingMap(prev => {
        const copy = { ...prev };
        delete copy[cp];
        return copy;
      });
    }
  };

  const redownloadAllFailedClips = async () => {
    if (isRedownloadingAll) return;
    setIsRedownloadingAll(true);
    try {
      const res = await post('/edit_queue/redownload_all_failed', {});
      if (res.ok) {
        const data = await res.json();
        await fetchQueue();
        if (data.fixed_count > 0 && data.failed_count === 0) {
          notify(`✅ Đã tải lại thành công toàn bộ ${data.fixed_count} clip bị lỗi!`, 'success');
        } else if (data.failed_count > 0) {
          notify(`⚠️ Đã tải lại ${data.fixed_count} clip thành công, nhưng còn ${data.failed_count} clip lỗi:\n${(data.errors || []).join('\n')}`, 'warning');
        } else {
          notify(data.message || 'Hoàn tất kiểm tra.', 'info');
        }
      } else {
        const err = await res.json().catch(() => ({ detail: 'Lỗi tải lại hàng loạt' }));
        notify(`❌ Lỗi: ${err.detail}`, 'error');
      }
    } catch (e) {
      notify(`❌ Lỗi kết nối: ${e.message}`, 'error');
    } finally {
      setIsRedownloadingAll(false);
    }
  };

  const renderYouTubeModal = () => (
    <YouTubeModal
      showYtModal={showYtModal} setShowYtModal={setShowYtModal}
      ytCookiesStatus={ytCookiesStatus}
      handleQuickPasteCookiesFromClipboard={handleQuickPasteCookiesFromClipboard}
      setShowCookiePasteModal={setShowCookiePasteModal}
      ytCookieFileInputRef={ytCookieFileInputRef}
      handleDeleteCookies={handleDeleteCookies}
      handleUploadCookieFile={handleUploadCookieFile}
      showCookieGuide={showCookieGuide} setShowCookieGuide={setShowCookieGuide}
      ytBatchTab={ytBatchTab} setYtBatchTab={setYtBatchTab}
      ytHistoryList={ytHistoryList}
      ytCodePrefix={ytCodePrefix} handleUpdatePrefix={handleUpdatePrefix}
      config={config} updateCfg={updateCfg} onSwitchNamingMode={handleSwitchNamingMode}
      parseYtUrls={parseYtUrls}
      ytUrl={ytUrl} setYtUrl={setYtUrl}
      ytDupCheck={ytDupCheck}
      copyAssetCode={copyAssetCode} ytCopiedAssetCode={ytCopiedAssetCode}
      ytMode={ytMode} setYtMode={setYtMode}
      ytStatus={ytStatus} handleAnalyzeYouTube={handleAnalyzeYouTube}
      ytBatchText={ytBatchText} setYtBatchText={setYtBatchText}
      ytBatchBusy={ytBatchBusy} handleBatchAddYouTube={handleBatchAddYouTube}
      ytHistorySearch={ytHistorySearch} setYtHistorySearch={setYtHistorySearch}
      ytHistoryMeta={ytHistoryMeta}
      fetchYtHistory={fetchYtHistory}
      ytHistoryLoading={ytHistoryLoading}
      ytCopiedCode={ytCopiedCode} setYtCopiedCode={setYtCopiedCode}
      ytError={ytError}
      ytInfo={ytInfo} ytCandidates={ytCandidates}
      ytDownloadAllBusy={ytDownloadAllBusy}
      ytDownloadAllProg={ytDownloadAllProg}
      handleDownloadAllYtCandidates={handleDownloadAllYtCandidates}
      stopDownloadAllYtCandidates={stopDownloadAllYtCandidates}
      ytDownloadedSet={ytDownloadedSet} ytDownloadingMap={ytDownloadingMap}
      ytDownloadErrors={ytDownloadErrors}
      handleDownloadYtCandidate={handleDownloadYtCandidate}
      showCookiePasteModal={showCookiePasteModal}
      cookieInputText={cookieInputText} setCookieInputText={setCookieInputText}
      handleSaveCookieText={handleSaveCookieText}
      onNotify={notify}
    />
  );

  // CUT: cuts clip, returns path, does NOT send to edit yet
  const cutClip = async () => {
    if (!selVideo || selCand < 0) return;
    setCutBusy(true);
    try {
      // Dùng clip_duration của candidate nếu Story Mode (AI đã xác định), fallback về clipDuration (Short Mode)
      const cand = selVideo?.candidates?.[selCand];
      const isStory = analysisMode !== 'short' && cand?.clip_duration && cand.clip_duration !== 16;
      const baseDuration = isStory ? cand.clip_duration : (clipDuration || 16);
      const trimDuration = Math.max(1, baseDuration + trimEnd - trimStart);
      const startTime = cand?.start_time || cand?.start_ts || '00:00:00';
      const r = await post('/cut', {
        video_path:         selVideo.path,
        candidate_index:    selCand,
        title:              selTitle,
        start_time:         startTime,
        trim_start_offset:  trimStart,   // seconds to shift start (±30)
        trim_duration:      trimDuration, // resulting clip length
      });
      const d = await r.json();
      if (r.ok) {
        setLastCutPath(d.output);
        notify('✅ Đã cắt clip thành công!');
      } else {
        notify(d.detail || 'Cắt clip thất bại', 'error');
      }
    } catch (e) { notify(String(e), 'error'); }
    finally { setCutBusy(false); }
  };

  const _applyBulkCutResponse = (d, fallbackTotal, isAllVideos) => {
    if (d.entries && Array.isArray(d.entries)) {
      setEditQueue(prev => {
        const newMap = new Map();
        prev.forEach(item => newMap.set(item.clip_path || item.path, item));
        d.entries.forEach(entry => newMap.set(entry.clip_path || entry.path, entry));
        return Array.from(newMap.values());
      });
    }
    const isCancelled = d.status === 'cancelled' || d.cancelled;
    if (isCancelled) {
      if (d.added_count > 0) {
        setTimeout(() => {
          setSelEditIdx(0);
          setTab('edit');
        }, 50);
        notify(`⏹ Đã dừng tải/cắt theo yêu cầu! Đã lưu ${d.added_count}/${d.total || fallbackTotal} cảnh hoàn tất vào Tab 2.`, 'warning');
      } else {
        notify('⏹ Đã dừng tải/cắt theo yêu cầu (chưa có cảnh nào hoàn tất).', 'warning');
      }
      return;
    }
    if (d.added_count > 0) {
      setTimeout(() => {
        setSelEditIdx(0);
        setTab('edit');
      }, 50);
      if (isAllVideos) {
        notify(`⚡ Thành công! Đã cắt & chuyển ${d.added_count} cảnh của ${d.processed_videos || ''} video vào Tab 2!`, 'success');
      } else {
        notify(`⚡ Đã chuyển thành công ${d.added_count} cảnh vào Tab 2 (với Title #1)!`, 'success');
      }
    } else {
      notify(
        isAllVideos
          ? 'Không có cảnh nào được thêm vào Tab 2. Vui lòng kiểm tra lại nhật ký.'
          : 'Không có cảnh nào được thêm vào Tab 2. Vui lòng kiểm tra lại nhật ký hoặc kết nối.',
        'warning'
      );
    }
  };

  // ── SEND ALL CANDIDATES TO TAB 2 (TITLE #1) ──
  const sendAllCandidatesToEdit = async () => {
    if (!selVideo) return;
    const cands = selVideo?.candidates || [];
    if (!cands.length) {
      notify('Video chưa có cảnh (candidates) nào được AI phân tích.', 'warning');
      return;
    }
    setSendAllBusy(true);
    setBulkCutProg({
      status: 'running',
      completed: 0,
      added: 0,
      failed: 0,
      total: cands.length,
      current: 'Đang khởi tạo…',
      scope: 'single_video',
    });
    try {
      const effDuration = Math.max(1, (clipDuration || 16) + trimEnd - trimStart);
      const r = await post('/candidates/send_all_to_edit', {
        video_path: selVideo.path,
        trim_start_offset: trimStart,
        trim_duration: effDuration,
        mode: analysisMode,
      });
      const d = await r.json();
      if (r.ok) {
        _applyBulkCutResponse(d, cands.length, false);
      } else {
        notify(d.detail || 'Không thể chuyển tất cả cảnh vào Tab 2', 'error');
      }
    } catch (e) {
      notify(String(e), 'error');
    } finally {
      setSendAllBusy(false);
      await fetchBulkCutStatus();
    }
  };

  // ── SEND ALL CANDIDATES ACROSS ALL VIDEOS TO TAB 2 (TITLE #1) ──
  const sendAllVideosCandidatesToEdit = async () => {
    if (totalAllCandidates === 0) {
      notify('Chưa có video nào trong danh sách có cảnh (candidates) được AI phân tích.', 'warning');
      return;
    }
    const confirmed = await openConfirm({
      title: 'Cắt & Chuyển hàng loạt',
      message: `Bạn có chắc muốn tự động cắt toàn bộ ${totalAllCandidates} cảnh của TẤT CẢ các video trong danh sách sang Tab 2 (sử dụng Title #1)?`,
      confirmLabel: `Cắt ${totalAllCandidates} cảnh`,
    });
    if (!confirmed) return;

    setSendAllVideosBusy(true);
    setBulkCutProg({
      status: 'running',
      completed: 0,
      added: 0,
      failed: 0,
      total: totalAllCandidates,
      current: 'Đang chuẩn bị danh sách cảnh…',
      scope: 'all_videos',
    });
    try {
      const effDuration = Math.max(1, (clipDuration || 16) + trimEnd - trimStart);
      const r = await post('/candidates/send_all_videos_to_edit', {
        trim_start_offset: trimStart,
        trim_duration: effDuration,
        mode: analysisMode,
      });
      const d = await r.json();
      if (r.ok) {
        _applyBulkCutResponse(d, totalAllCandidates, true);
      } else {
        notify(d.detail || 'Không thể cắt tất cả cảnh của các video', 'error');
      }
    } catch (e) {
      notify(String(e), 'error');
    } finally {
      setSendAllVideosBusy(false);
      await fetchBulkCutStatus();
    }
  };

  // ── SEND TO EDIT: push cut clip + selected title into edit queue (Tab 2)
  const sendToEdit = async () => {
    if (!lastCutPath) { notify('Hãy cắt cảnh trước khi gửi sang Tab 2.', 'warning'); return; }
    if (!selTitle.trim()) { notify('Vui lòng chọn một tiêu đề ở trên trước.', 'warning'); return; }
    const cand = selVideo?.candidates?.[selCand];
    const suggested = cand?.suggested_titles || [];
    const r = await post('/edit_queue/add', {
      clip_path: lastCutPath,
      title: selTitle.trim(),
      suggested_titles: suggested,
      state: DEF,
    });
    if (r.ok) {
      const d = await r.json();
      const entry = d.entry || {
        clip_path: lastCutPath, path: lastCutPath,
        name: lastCutPath.split(/[\\/]/).pop(),
        title: selTitle.trim(),
        suggested_titles: suggested,
        state: { ...DEF },
      };
      let nextIdx = 0;
      setEditQueue(prev => {
        const without = prev.filter(c => (c.clip_path || c.path) !== entry.clip_path);
        nextIdx = without.length;
        return [...without, entry];
      });
      setTimeout(() => {
        setSelEditIdx(nextIdx);
        setTab('edit');
      }, 50);
    } else {
      const d = await r.json().catch(() => ({}));
      notify(`Gửi sang Tab 2 thất bại: ${d.detail || r.status}`, 'error');
    }
  };

  // ── Export clips from Edit Queue (supports Resume Export via onlyUnexported) ──
  const startExport = useCallback(async ({ onlyUnexported = false } = {}) => {
    if (!editQueue.length) { notify('Không có clip nào trong Hàng đợi để xuất.', 'warning'); return; }
    const dongStart = Math.max(1, parseInt(config?.dong_start_index ?? 1, 10) || 1);
    const indexedClips = editQueue
      .map((c, origIdx) => ({ c, origIdx }))
      .filter(({ c }) => !onlyUnexported || !c?.exported);
    const targetClips = indexedClips.map(({ c }) => c);
    if (onlyUnexported && targetClips.length === 0) {
      notify('Tất cả video trong cụm hiện tại đã được xuất rồi.', 'info');
      return;
    }
    try {
      // Generate canvas PNG overlays and timed custom text PNGs for target clips concurrently
      const [overlays, timedOverlays] = await Promise.all([
        Promise.all(targetClips.map(c => buildTitleOverlayBlob(c).catch(() => null))),
        Promise.all(targetClips.map(c => buildTimedCustomTextBlobs(c).catch(() => []))),
      ]);

      const r = await post('/export/queue', {
        items: indexedClips.map(({ c, origIdx }, i) => ({
          clip_path:           c.clip_path || c.path,
          title:               c.title || '',
          state:               { ...DEF, ...(c.state || {}) },
          title_overlay_b64:   overlays[i] || null,
          timed_text_overlays: timedOverlays[i] || [],
          seq_index:           dongStart + origIdx,
        })),
        threads:    config.export_threads || 2,
        crf:        config.export_crf || 20,
        preset:     config.export_preset || 'fast',
        encoder:    config.export_encoder || 'libx264',
        resolution: config.export_resolution || '1080x1920',
        fps:        config.export_fps || null,
        skip_exported: Boolean(onlyUnexported),
        naming_cfg: {
          naming_mode: config.naming_mode || 'default',
          dong_prefix: config.dong_prefix ?? 'Đ',
          youtube_code_prefix: ytCodePrefix || 'COP',
          dong_day: config.dong_day || '',
          dong_month: config.dong_month || '',
          dong_start_index: Math.max(1, parseInt(config.dong_start_index ?? 1, 10) || 1),
          dong_sub_code: config.dong_sub_code ?? '01',
        },
      });
      const d = await r.json();
      if (r.ok) {
        if (d.status === 'nothing_to_export') {
          notify('Tất cả video trong cụm hiện tại đã được xuất rồi.', 'info');
        } else {
          notify(`🚀 Đã bắt đầu xuất ${d.total ?? targetClips.length} clip! Theo dõi tiến trình ở thanh trên.`, 'success');
        }
      } else {
        notify(`Xuất thất bại: ${d.detail || 'Lỗi'}`, 'error');
      }
    } catch (e) {
      notify(`Lỗi xuất: ${String(e)}`, 'error');
    }
  }, [editQueue, config, ytCodePrefix, notify]);

  const startExportAllBatches = useCallback(async ({ onlyUnexported = false } = {}) => {
    const totalClips = batches.reduce((acc, b) => acc + (b.count || 0), 0);
    if (totalClips === 0) { notify('Không có clip nào trong tất cả các cụm để xuất.', 'warning'); return; }
    const totalExported = batches.reduce((acc, b) => acc + (b.exported_count || 0), 0);
    const remainingClips = Math.max(0, totalClips - totalExported);
    if (onlyUnexported && remainingClips === 0) {
      notify('Tất cả video ở tất cả các cụm đều đã được xuất.', 'info');
      return;
    }
    const targetCount = onlyUnexported ? remainingClips : totalClips;
    const ok = await openConfirm(
      onlyUnexported
        ? {
            title: 'Xuất tiếp các cụm còn lại',
            message: `Chỉ xuất ${remainingClips} clip chưa xuất qua các cụm (bỏ qua ${totalExported} clip đã xuất)?`,
            confirmLabel: `Xuất tiếp (${remainingClips})`,
          }
        : {
            title: `Xuất tất cả ${batches.length} cụm`,
      message: `Bạn có muốn xuất tất cả ${batches.length} cụm với tổng cộng ${totalClips} clip không?\nMỗi cụm sẽ tự động xuất vào thư mục riêng tương ứng.`,
      confirmLabel: 'Bắt đầu xuất tất cả',
    });
    if (!ok) return;

    try {
      const r = await post('/export/all_batches', {
        threads:       config.export_threads || 2,
        crf:           config.export_crf || 20,
        preset:        config.export_preset || 'fast',
        encoder:       config.export_encoder || 'libx264',
        resolution:    config.export_resolution || '1080x1920',
        fps:           config.export_fps || null,
        skip_exported: Boolean(onlyUnexported),
        naming_cfg: {
          naming_mode: config.naming_mode || 'default',
          dong_prefix: config.dong_prefix ?? 'Đ',
          youtube_code_prefix: ytCodePrefix || 'COP',
          dong_day: config.dong_day || '',
          dong_month: config.dong_month || '',
          dong_start_index: Math.max(1, parseInt(config.dong_start_index ?? 1, 10) || 1),
          dong_sub_code: config.dong_sub_code ?? '01',
        },
      });
      const d = await r.json();
      if (r.ok) {
        if (d.status === 'nothing_to_export') {
          notify('Tất cả video ở tất cả các cụm đều đã được xuất.', 'info');
        } else {
          notify(`🚀 Đã bắt đầu xuất ${targetCount} clip qua ${batches.length} cụm! Theo dõi tiến độ ở thanh trên.`, 'success');
        }
      } else {
        notify(`Lỗi xuất: ${d.detail || 'Lỗi'}`, 'error');
      }
    } catch (e) {
      notify(`Lỗi xuất: ${String(e)}`, 'error');
    }
  }, [batches, config, ytCodePrefix, notify, openConfirm]);

  const resetExportedStatus = useCallback(async (batchId = null, clipPaths = null) => {
    try {
      const r = await post('/edit_queue/reset_exported', {
        batch_id: batchId,
        clip_paths: clipPaths,
      });
      const d = await r.json().catch(() => ({}));
      if (r.ok) {
        await Promise.all([fetchQueue(), fetchBatches()]);
        notify(`↺ Đã đặt lại trạng thái Đã xuất (${d.reset_count || 0} clip).`, 'info');
      } else {
        notify(`Không thể đặt lại: ${d.detail || r.status}`, 'error');
      }
    } catch (e) {
      notify(`Lỗi đặt lại trạng thái: ${String(e)}`, 'error');
    }
  }, [fetchQueue, fetchBatches, notify]);

  const reanalyzeVideo = async (path, e) => {
    e?.stopPropagation();
    try {
      const r = await post('/videos/reanalyze', { path });
      const d = await r.json();
      if (r.ok) {
        await fetchVideos();
      } else {
        notify(d.detail || 'Lỗi phân tích lại video', 'error');
      }
    } catch (err) {
      notify(`Lỗi: ${err}`, 'error');
    }
  };


  // ── Drag ──
  const handleDropTab1 = async (e) => {
    e.preventDefault();
    e.stopPropagation();
    const files = Array.from(e.dataTransfer?.files || []);
    if (!files.length) return;
    const videoFiles = files.filter(f => /\.(mp4|mkv|mov|avi|ts)$/i.test(f.name));
    if (!videoFiles.length) { notify('Vui lòng kéo thả file video hợp lệ (.mp4, .mkv, .mov, .avi, .ts).', 'warning'); return; }

    const formData = new FormData();
    videoFiles.forEach(f => formData.append('files', f));
    try {
      const r = await fetch(`${API}/videos/upload_files`, { method: 'POST', body: formData });
      if (r.ok) {
        const vR = await fetch(`${API}/videos`).then(res => res.json());
        setVideos(vR.videos || []);
      }
    } catch (err) { notify(`Lỗi tải video lên: ${err}`, 'error'); }
  };

  const handleDropTab2 = async (e) => {
    e.preventDefault();
    e.stopPropagation();
    const files = Array.from(e.dataTransfer?.files || []);
    if (!files.length) return;
    const videoFiles = files.filter(f => /\.(mp4|mkv|mov|avi|ts)$/i.test(f.name));
    if (!videoFiles.length) { notify('Vui lòng kéo thả file video hợp lệ (.mp4, .mkv, .mov, .avi, .ts).', 'warning'); return; }

    // Like CapCut: files found on disk (dragged from Explorer) are used in place; only the rest are uploaded.
    let rest = videoFiles;
    try {
      const res = await post('/edit_queue/drop_direct', { files: videoFiles.map(f => ({ name: f.name, size: f.size })) });
      const data = res.ok ? await res.json() : {};
      if (Array.isArray(data.unresolved)) {
        const missing = new Set(data.unresolved);
        rest = videoFiles.filter(f => missing.has(f.name));
      }
      if (data.count) notify(`⚡ Đã thêm ${data.count} video (dùng file gốc — đừng xóa/di chuyển file gốc)`, 'success');
    } catch { /* older backend or network error: upload everything */ }
    if (!rest.length) return;

    const formData = new FormData();
    rest.forEach(f => formData.append('files', f));
    try {
      if (config.direct_import_gen_title !== false) {
        notify(`✨ Đang thêm trực tiếp: Gemini AI đang tạo tiêu đề cho ${rest.length} video… Clip sẽ xuất hiện trong Hàng đợi sau giây lát.`, 'info');
      } else {
        notify(`✨ Đang thêm trực tiếp ${rest.length} video vào Hàng đợi (để trống tiêu đề)…`, 'info');
      }
      await fetch(`${API}/edit_queue/upload_direct`, { method: 'POST', body: formData });
    } catch (err) { notify(`Lỗi import: ${err}`, 'error'); }
  };

  // ── Sync current ──
  // item's edit state to ALL clips in the queue (bulk sync).
  // ── Timed subtitle boxes ──
  // (created by auto-detect, have start_time or end_time)
  // ── are clip-specific ──
  // they must NOT be propagated to other clips.
  const syncAllState = () => {
    if (selEditIdx < 0) return;
    const srcState = currentEditItem?.state || {};

  // ── Strip boxes that were generated by auto-detect ──
  // (they carry timestamps
  // ── tied to the source ──
  // clip's content → useless / wrong on other clips).
    const isTimedSubBox = b =>
      (b.start_time !== undefined && b.start_time > 0) ||
      (b.end_time   !== undefined && b.end_time   > 0);

    const syncableBoxes = (srcState.blur_boxes || []).filter(b => !isTimedSubBox(b));
    // CRITICAL: Explicitly exclude clip-specific text metadata (title, title_lines) from syncableState!
    const { title: _srcTitle, title_lines: _srcLines, ...cleanSyncableState } = srcState;
    const syncableState = { ...cleanSyncableState, blur_boxes: syncableBoxes };

    setEditQueue(prev => prev.map((item, i) => {
      if (i === selEditIdx) return item; // leave source untouched
      // F3: when a selection is active, only sync to selected items
      if (selEditIdxs.size > 1 && !selEditIdxs.has(i)) return item;
      const targetTimedBoxes = (item.state?.blur_boxes || []).filter(isTimedSubBox);
      const targetTitle = item.title || item.state?.title || '';
      const newState = {
        ...DEF,
        ...syncableState,
        title: targetTitle,
        title_lines: null, // Clear foreign cached lines so this clip computes its OWN lines!
        blur_boxes: [...syncableBoxes, ...targetTimedBoxes],
      };

      // CRITICAL FIX: persist synced state to server so that Bulk Subtitle "Apply & Dismiss"
      // (which fetches server state) doesn't revert these settings back to pre-sync values.
      // Strip `title` and `title_lines` from patch so each clip retains its own title text.
      const { title: _ignored, title_lines: _ignoredL, ...patchWithoutTitle } = newState;
      post('/edit_queue/update', { index: i, patch: { ...patchWithoutTitle, title_lines: null } });

      return { ...item, state: newState };
    }));
  };

  const removeEditClip = async (idx) => {
    const clip = editQueue[idx];
    if (!clip) return;
    pushUndo({ type: 'removeEditClip', idx, item: clip }); // F4: allow Ctrl+Z undo
    await post('/edit_queue/remove', { path: clip.clip_path || clip.path });
    const eq = await fetch(`${API}/edit_queue`).then(r => r.json());
    const clips = eq.clips || [];
    setEditQueue(clips);
    if (selEditIdx >= clips.length) setSelEditIdx(clips.length - 1);
  };

  // ── Derived ──
const errLogs    = logs.filter(l => l.level === 'error').length;
  const isExporting = exportProg.status === 'exporting';
  const cand       = selVideo?.candidates?.[selCand];
  const titles5    = (cand?.suggested_titles?.length > 0)
    ? cand.suggested_titles
    : (cand?.title ? [cand.title] : []);

  // ── Keyboard shortcuts (Tab 1 only) ───────────────────────────────────────
  // Space: play/pause preview  |  ↑↓: navigate candidates
  // E: cut selected clip       |  Enter: jump to next video in list
  useEffect(() => {
    if (tab !== 'analyze') return;
    const onKey = (e) => {
      // Never intercept when the user is typing in an input / select
      const tag = document.activeElement?.tagName?.toLowerCase();
      if (tag === 'input' || tag === 'textarea' || tag === 'select') return;

      const cands = selVideo?.candidates || [];

      if (e.code === 'Space') {
        e.preventDefault();
        const v = videoRef.current;
        if (!v) return;
        v.paused ? v.play() : v.pause();

      } else if (e.code === 'ArrowUp') {
        e.preventDefault();
        setSelCand(c => Math.max(0, c - 1));
        setSelTitle('');

      } else if (e.code === 'ArrowDown') {
        e.preventDefault();
        setSelCand(c => Math.min(cands.length - 1, c + 1));
        setSelTitle('');

      } else if (e.code === 'KeyE') {
        e.preventDefault();
        if (selVideo && !cutBusy) cutClip();

      } else if (e.code === 'Enter') {
        e.preventDefault();
        if (!selVideo) return;
        const idx = videos.findIndex(v => v.path === selVideo.path);
        if (next) { setSelVideo(next); setSelCand(0); setSelTitle(''); setLastCutPath(''); }
      }
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [tab, selVideo, selCand, cutBusy, videos, cutClip]);

  const handleOpenYtBatchModal = useCallback(() => {
    setShowYtModal(true);
    setYtBatchTab('batch');
  }, []);
  const handleOpenSupportModal = useCallback(() => setShowSupportModal(true), []);
  const handleCloseSupportModal = useCallback(() => setShowSupportModal(false), []);
  const handleCopyZaloPhone = useCallback(() => {
    navigator.clipboard.writeText('0372859185');
    setCopiedZaloPhone(true);
    notify('✅ Đã sao chép SĐT Zalo 0372859185!');
    setTimeout(() => setCopiedZaloPhone(false), 2000);
  }, [notify]);
  const handlePickEditFiles = useCallback(() => post('/dialog/pick_edit_files'), []);
  const handleClearQueue = useCallback(() => {
    post('/edit_queue/clear', {}).then(() => {
      setEditQueue([]);
      setSelEditIdx(-1);
      setSelEditIdxs(new Set());
    });
  }, []);
  const handleResetTitlePrompt = useCallback(() => {
    setTitlePrompt('');
    post('/config', { title_prompt: null });
    setConfig((p) => ({ ...p, title_prompt: null }));
  }, []);

  // ── TAB 2: Edit & Export (AnalyzeTab extracted to features/analyze/AnalyzeTab.jsx) ──
  const EditTab = () => {
    const st = editState;

    // ── 3. Right Column: Property Inspector extracted to features/edit/InspectorSidebar.jsx ──
      // ── 2. Center Column: Live PIL preview & Viewport Stage ──
      const renderCenterCanvas = () => (
        <div className="flex-1 flex flex-col items-center justify-start bg-[#090b10] gap-2.5 p-3 overflow-y-auto min-h-0">
          {selEditIdx < 0
            ? <div className="text-center text-slate-500 m-auto"><Film className="w-12 h-12 mx-auto mb-2 opacity-40 text-slate-500" /><p className="text-xs text-slate-400">← Chọn clip từ Hàng đợi bên trái để mở khung biên tập</p></div>
            : <>
              <p className="text-xs text-slate-200 truncate max-w-sm font-medium shrink-0 tracking-tight">{currentEditItem?.title}</p>

              {/* 📱 Facebook Reels Mobile UI Mockup Toggle Bar — the Reels UI only exists for 9:16 */}
              {FW === 1080 && FH === 1920 && (
              <div className="w-full max-w-[324px] flex items-center justify-between gap-2 bg-[#12151f] border border-[#252b3d] rounded-xl px-2.5 py-1.5 shrink-0">
                <button
                  type="button"
                  onClick={() => setFbMockupEnabled(v => !v)}
                  className={`px-2.5 py-1 rounded-lg text-[11px] font-semibold flex items-center gap-1.5 transition-colors cursor-pointer ${
                    fbMockupEnabled
                      ? 'bg-indigo-600 text-white'
                      : 'bg-[#181c29] hover:bg-[#22283a] text-slate-200 border border-[#252b3d]'
                  }`}
                  title="Bật/tắt khung giao diện Facebook Reels trên điện thoại để căn chữ chỉ thẳng vào nút Comment (không dính vào video xuất ra)"
                >
                  <span>📱 Khung Facebook: {fbMockupEnabled ? 'BẬT' : 'TẮT'}</span>
                </button>

                {fbMockupEnabled && (
                  <div className="flex items-center gap-2 flex-1 justify-end">
                    <div className="flex rounded-lg overflow-hidden border border-[#252b3d] text-[11px]">
                      <button
                        type="button"
                        onClick={() => setFbMockupMode('vector')}
                        className={`px-2 py-0.5 font-semibold cursor-pointer ${
                          fbMockupMode === 'vector' ? 'bg-indigo-600 text-white' : 'bg-[#181c29] text-slate-300'
                        }`}
                        title="Khung UI Facebook sắc nét trong suốt"
                      >
                        UI Chuẩn
                      </button>
                      <button
                        type="button"
                        onClick={() => setFbMockupMode('image')}
                        className={`px-2 py-0.5 font-semibold cursor-pointer ${
                          fbMockupMode === 'image' ? 'bg-indigo-600 text-white' : 'bg-[#181c29] text-slate-300'
                        }`}
                        title="Đè ảnh chụp màn hình mẫu gốc của bạn"
                      >
                        Ảnh mẫu
                      </button>
                    </div>
                    <input
                      type="range"
                      min={20}
                      max={100}
                      value={fbMockupOpacity}
                      onChange={e => setFbMockupOpacity(Number(e.target.value))}
                      className="w-14"
                      title={`Độ mờ khung UI: ${fbMockupOpacity}%`}
                    />
                  </div>
                )}
              </div>
              )}

              {/* Preview canvas — pointerdown starts drag or blur drawing */}
              {/* Outer wrapper: overflow-hidden, shrink-0 ensures canvas is never squished by flexbox */}
              <div ref={canvasRef}
                className={`relative shadow-[0_0_40px_rgba(0,0,0,0.85)] border border-[#252b3d] select-none overflow-hidden rounded-2xl shrink-0 ${
                  drawMode ? 'cursor-crosshair ring-2 ring-indigo-500/50' : 'cursor-ns-resize'
                }`}
                style={{ width: SW, height: SH }}
                onPointerDown={handleCanvasPointerDown}>

                {/* Background clip layer — z-0 (outer div provides the overflow-hidden) */}
                <div className="absolute inset-0 pointer-events-none z-0">
                  {previewUrl ? (
                    <img src={previewUrl} alt="Edit Preview" draggable={false}
                      className="absolute inset-0 w-full h-full object-cover"
                      style={{ userSelect: 'none', WebkitUserSelect: 'none', transition: 'opacity 0.12s ease' }} />
                  ) : !isPlaying && (
                  <div className="absolute inset-0 bg-[#090b10] flex items-center justify-center">
                    {previewErr
                      ? <div className="p-3 text-center"><AlertCircle className="w-6 h-6 text-red-400 mx-auto mb-1" /><p className="text-xs text-red-300">{previewErr}</p></div>
                      : <RefreshCw className="w-5 h-5 text-slate-600 animate-spin" />}
                  </div>
                )}

                </div>{/* ── end inner clip ── */}
                {/* ???? Layer 1: Transparent canvas ?? video frames rendered by RAF loop ???? */}
                {/* Canvas is transparent (clearRect each frame) so the blur-bg img shows through
                    the letterbox areas (where there is no video content). This is the only way to
                    composite video over the blur background without black bars from a <video> element. */}
                <canvas
                  ref={videoCanvasRef}
                  width={SW}
                  height={SH}
                  className="absolute inset-0 w-full h-full"
                  style={{ opacity: (isPlaying || videoLoaded) ? 1 : 0, pointerEvents: 'none', zIndex: 1 }}
                />

                {/* 🎞 Film Grain CSS overlay — approximates FFmpeg noise=alls=X filter.
                    SVG feTurbulence noise scaled by grain_strength for pixel-accurate feel. */}
                {editState?.add_grain && (
                  <div
                    className="absolute inset-0 pointer-events-none z-10"
                    style={{
                      backgroundImage: `url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='300' height='300'%3E%3Cfilter id='g'%3E%3CfeTurbulence type='fractalNoise' baseFrequency='0.8' numOctaves='4' stitchTiles='stitch'/%3E%3CfeColorMatrix type='saturate' values='0'/%3E%3C/filter%3E%3Crect width='300' height='300' filter='url(%23g)'/%3E%3C/svg%3E")`,
                      mixBlendMode: 'overlay',
                      opacity: Math.min(0.55, (editState.grain_strength || 3) * 0.055),
                    }}
                  />
                )}

                {/* ???? Layer 1b: Hidden <video> ?? provides decoded frames + audio for the canvas RAF loop ???? */}
                {/* Never unmounted so seek position is preserved across play/pause */}
                <video
                  ref={videoRef}
                  src={`${API}/stream?path=${encodeURIComponent(currentEditItem?.clip_path || currentEditItem?.path || '')}`}
                  playsInline
                  preload="auto"
                  onTimeUpdate={(e) => {
                    const st = editStateRef.current;
                    const vidDur = (st?.video_trim_dur > 0 && st.video_trim_dur < (duration || 9999))
                      ? st.video_trim_dur
                      : (duration || 9999);
                    if (e.target.currentTime <= vidDur) {
                      setCurrentTime(e.target.currentTime);
                    }
                  }}
                  onLoadedData={() => {
                    setVideoLoaded(true);
                    if (!isPlaying) paintFrame();
                  }}
                  onLoadedMetadata={(e) => {
                    setDuration(e.target.duration);
                    e.target.pause();
                    if (!isPlaying) paintFrame();
                  }}
                  onCanPlay={() => {
                    setVideoLoaded(true);
                    if (!isPlaying) paintFrame();
                  }}
                  onSeeked={() => {
                    if (!isPlaying) paintFrame();
                  }}
                  className="absolute inset-0 w-full h-full pointer-events-none"
                  style={{ opacity: 0.001, zIndex: 0 }}
                />

                {/* Hidden <audio> — provides decoded custom audio for synchronized preview */}
                <audio
                  ref={customAudioRef}
                  src={toAssetUrl(editState?.custom_audio_url || '')}
                  preload="auto"
                  style={{ position: 'absolute', width: 1, height: 1, opacity: 0, pointerEvents: 'none' }}
                />

                {/* Hidden bg image / video — loaded so bgImageRef or bgVideoRef is drawable in canvas paintFrame */}
                {editState?.bg_type === 'image' && editState?.bg_image_path && !/\.(mp4|mov|webm|mkv|avi|ts|m4v)$/i.test(editState.bg_image_path) && (
                  <img
                    ref={bgImageRef}
                    src={`${API}/stream?path=${encodeURIComponent(editState.bg_image_path)}`}
                    alt=""
                    style={{ position: 'absolute', width: 1, height: 1, opacity: 0, pointerEvents: 'none' }}
                  />
                )}

                {((editState?.bg_type === 'video' && editState?.bg_video_path) || (editState?.bg_type === 'image' && editState?.bg_image_path && /\.(mp4|mov|webm|mkv|avi|ts|m4v)$/i.test(editState.bg_image_path))) && (
                  <video
                    ref={bgVideoRef}
                    src={`${API}/stream?path=${encodeURIComponent(editState?.bg_type === 'video' ? editState.bg_video_path : editState.bg_image_path)}`}
                    muted
                    loop
                    playsInline
                    onLoadedMetadata={(e) => {
                      // Autoplay silently so background loops continuously in preview
                      e.target.play().catch(() => {});
                    }}
                    style={{ position: 'absolute', width: 1, height: 1, opacity: 0, pointerEvents: 'none' }}
                  />
                )}

                {/* Pre-buffer pool: disabled heavy auto-prefetching to prevent network starvation */}
                {editQueue
                  .filter((_, i) => i !== selEditIdx && Math.abs(i - selEditIdx) <= 1)
                  .map(item => {
                    const key = item.clip_path || item.path || '';
                    if (!key) return null;
                    return (
                      <video
                        key={`prefetch-${key}`}
                        src={`${API}/stream?path=${encodeURIComponent(key)}`}
                        preload="none"
                        muted
                        playsInline
                        style={{ position: 'absolute', width: 0, height: 0, opacity: 0, pointerEvents: 'none' }}
                      />
                    );
                  })}

                {/* 🎬 Main Video Layer: Selection Bounding Box & 8-Handle Freeform Crop Tool */}
                {selectedLayer?.type === 'video' && (() => {
                  const vf = videoFrameRef.current || { fgX: 0, fgY: 0, fgW: 324, fgH: 182, cropTop: 0, cropBottom: 0, cropLeft: 0, cropRight: 0 };
                  const cT = editState?.crop_top ?? editState?.source_mask_top ?? 0;
                  const cB = editState?.crop_bottom ?? ((editState?.source_mask_mode === 'bottom' || editState?.source_mask_mode === 'both') ? (editState?.source_mask_bottom ?? 0) : 0);
                  const cL = editState?.crop_left ?? 0;
                  const cR = editState?.crop_right ?? 0;

                  // Uncropped frame geometry
                  const rawX = vf.fgX;
                  const rawY = vf.fgY;
                  const rawW = vf.fgW;
                  const rawH = vf.fgH;

                  // Cropped visible geometry on canvas
                  const cropX = rawX + cL * rawW;
                  const cropY = rawY + cT * rawH;
                  const cropW = Math.max(10, rawW * (1 - cL - cR));
                  const cropH = Math.max(10, rawH * (1 - cT - cB));

                  return (
                    <>
                      {/* If Cropping Mode is Active: Show full uncropped outline + dark backdrop outside crop */}
                      {isCroppingVideo ? (
                        <div className="absolute inset-0 pointer-events-none z-25">
                          {/* Dimmed backdrop outside active crop */}
                          <div className="absolute left-0 right-0 top-0 bg-black/60 pointer-events-none" style={{ height: `${Math.max(0, cropY)}px` }} />
                          <div className="absolute left-0 right-0 bottom-0 bg-black/60 pointer-events-none" style={{ height: `${Math.max(0, SH - (cropY + cropH))}px` }} />
                          <div className="absolute bg-black/60 pointer-events-none" style={{ top: `${cropY}px`, height: `${cropH}px`, left: 0, width: `${Math.max(0, cropX)}px` }} />
                          <div className="absolute bg-black/60 pointer-events-none" style={{ top: `${cropY}px`, height: `${cropH}px`, right: 0, width: `${Math.max(0, SW - (cropX + cropW))}px` }} />

                          {/* Uncropped full footage outline (reference dashed frame) */}
                          <div
                            className="absolute border border-dashed border-gray-400/40 pointer-events-none"
                            style={{ left: `${rawX}px`, top: `${rawY}px`, width: `${rawW}px`, height: `${rawH}px` }}>
                            <span className="text-[6.5px] bg-black/70 text-gray-400 px-1 rounded absolute -top-3 left-0">Khung gốc</span>
                          </div>

                          {/* Active 8-Handle Crop Box with Rule of Thirds Grid */}
                          <div
                            className="absolute border-2 border-white shadow-2xl pointer-events-auto select-none"
                            style={{ left: `${cropX}px`, top: `${cropY}px`, width: `${cropW}px`, height: `${cropH}px` }}>
                            {/* Rule of Thirds Grid Lines */}
                            <div className="absolute inset-0 pointer-events-none grid grid-cols-3 grid-rows-3">
                              <div className="border-r border-b border-white/30" />
                              <div className="border-r border-b border-white/30" />
                              <div className="border-b border-white/30" />
                              <div className="border-r border-b border-white/30" />
                              <div className="border-r border-b border-white/30" />
                              <div className="border-b border-white/30" />
                              <div className="border-r border-b border-white/30" />
                              <div className="border-r border-b border-white/30" />
                              <div />
                            </div>

                            {/* Top Toolbar in Crop Mode */}
                            <div className="absolute -top-7 inset-x-0 flex items-center justify-between px-0.5 pointer-events-auto">
                              <span className="text-[7.5px] bg-amber-600 text-white font-bold px-1.5 py-0.5 rounded shadow flex items-center gap-1">
                                ✂️ Cắt Video
                              </span>
                              <button
                                onClick={(e) => {
                                  e.stopPropagation();
                                  setIsCroppingVideo(false);
                                }}
                                className="text-[7.5px] bg-emerald-600 hover:bg-emerald-500 text-white font-bold px-2 py-0.5 rounded shadow transition cursor-pointer">
                                ✓ Xong
                              </button>
                            </div>

                            {/* 4 Corner Crop Handles */}
                            <div className="absolute -top-1.5 -left-1.5 w-3.5 h-3.5 bg-white border-2 border-amber-600 rounded-sm shadow cursor-nwse-resize hover:scale-125 transition-transform z-40"
                              onPointerDown={(e) => startVideoCrop(e, 'tl')} />
                            <div className="absolute -top-1.5 -right-1.5 w-3.5 h-3.5 bg-white border-2 border-amber-600 rounded-sm shadow cursor-nesw-resize hover:scale-125 transition-transform z-40"
                              onPointerDown={(e) => startVideoCrop(e, 'tr')} />
                            <div className="absolute -bottom-1.5 -left-1.5 w-3.5 h-3.5 bg-white border-2 border-amber-600 rounded-sm shadow cursor-nesw-resize hover:scale-125 transition-transform z-40"
                              onPointerDown={(e) => startVideoCrop(e, 'bl')} />
                            <div className="absolute -bottom-1.5 -right-1.5 w-3.5 h-3.5 bg-white border-2 border-amber-600 rounded-sm shadow cursor-nwse-resize hover:scale-125 transition-transform z-40"
                              onPointerDown={(e) => startVideoCrop(e, 'br')} />

                            {/* 4 Edge Crop Handles */}
                            <div className="absolute -top-1 left-1/2 -translate-x-1/2 w-6 h-2 bg-white border border-amber-600 rounded-full shadow cursor-ns-resize hover:scale-110 transition-transform z-40"
                              onPointerDown={(e) => startVideoCrop(e, 't')} />
                            <div className="absolute -bottom-1 left-1/2 -translate-x-1/2 w-6 h-2 bg-white border border-amber-600 rounded-full shadow cursor-ns-resize hover:scale-110 transition-transform z-40"
                              onPointerDown={(e) => startVideoCrop(e, 'b')} />
                            <div className="absolute top-1/2 -translate-y-1/2 -left-1 h-6 w-2 bg-white border border-amber-600 rounded-full shadow cursor-ew-resize hover:scale-110 transition-transform z-40"
                              onPointerDown={(e) => startVideoCrop(e, 'l')} />
                            <div className="absolute top-1/2 -translate-y-1/2 -right-1 h-6 w-2 bg-white border border-amber-600 rounded-full shadow cursor-ew-resize hover:scale-110 transition-transform z-40"
                              onPointerDown={(e) => startVideoCrop(e, 'r')} />
                          </div>
                        </div>
                      ) : (
                        /* Normal Video Selection Mode: Bounding Box + 4-Corner Scale + Drag Move */
                        <div
                          onPointerDown={startVideoMove}
                          className="absolute border-2 border-indigo-400/90 ring-1 ring-indigo-400/50 rounded-sm shadow-xl pointer-events-auto select-none cursor-move z-25 group"
                          style={{ left: `${cropX}px`, top: `${cropY}px`, width: `${cropW}px`, height: `${cropH}px` }}>

                          {/* Floating Top Mini Toolbar */}
                          <div className="absolute -top-7 inset-x-0 flex items-center justify-between px-0.5 pointer-events-auto">
                            <span className="text-[7.5px] bg-indigo-600 text-white font-bold px-1.5 py-0.5 rounded shadow flex items-center gap-1">
                              🎬 Video Chính
                            </span>
                            <div className="flex items-center gap-1">
                              <button
                                onClick={(e) => {
                                  e.stopPropagation();
                                  setIsCroppingVideo(true);
                                }}
                                className="text-[7.5px] bg-amber-600 hover:bg-amber-500 text-white font-bold px-1.5 py-0.5 rounded shadow transition cursor-pointer flex items-center gap-0.5">
                                <Crop className="w-2 h-2" /> Crop
                              </button>
                              <button
                                onClick={(e) => {
                                  e.stopPropagation();
                                  patchEdit({ video_x: 0, video_y: 0, video_w_scale: 1.0, video_h_scale: 1.0 });
                                }}
                                className="text-[7.5px] bg-gray-800 hover:bg-gray-700 text-gray-300 px-1 py-0.5 rounded shadow transition cursor-pointer">
                                ↺ Giữa
                              </button>
                            </div>
                          </div>

                          {/* 4 Corner Scale Handles */}
                          <div className="absolute -top-1.5 -left-1.5 w-3 h-3 bg-white border-2 border-indigo-600 rounded-sm shadow cursor-nwse-resize hover:scale-125 transition-transform z-40"
                            onPointerDown={(e) => startVideoScale(e, 'tl')} />
                          <div className="absolute -top-1.5 -right-1.5 w-3 h-3 bg-white border-2 border-indigo-600 rounded-sm shadow cursor-nesw-resize hover:scale-125 transition-transform z-40"
                            onPointerDown={(e) => startVideoScale(e, 'tr')} />
                          <div className="absolute -bottom-1.5 -left-1.5 w-3 h-3 bg-white border-2 border-indigo-600 rounded-sm shadow cursor-nesw-resize hover:scale-125 transition-transform z-40"
                            onPointerDown={(e) => startVideoScale(e, 'bl')} />
                          <div className="absolute -bottom-1.5 -right-1.5 w-3 h-3 bg-white border-2 border-indigo-600 rounded-sm shadow cursor-nwse-resize hover:scale-125 transition-transform z-40"
                            onPointerDown={(e) => startVideoScale(e, 'br')} />
                        </div>
                      )}
                    </>
                  );
                })()}

                {/* ???? CapCut-Style Interactive Text Box (Dashed Border + 4 Corner Handles + Rotate Handle + Double Click Edit) ???? */}
                {currentEditItem?.title && (() => {
                  const yPct = Math.max(0, Math.min(100, ((editState?.text_y ?? 60) / FH) * 100));
                  const textX = (editState?.text_x || 0) * (324 / 1080);
                  const wrapPct = Math.max(0.3, Math.min(1.0, editState?.title_wrap_pct ?? 1.0));
                  const fullContainerW = SW - 16; // ── 308px ────────────────────────────────────────────────────────
  // (mx-2 = 8px margin each side on 324px canvas)
                  const boxW = fullContainerW * wrapPct;
                  const scale = 324 / 1080;
                  const fontSize = Math.round((editState?.font_size || 52) * scale);
                  const boxHex = editState?.box_bg_color_hex || '#222222';
                  const boxAlpha = Math.round(((editState?.box_opacity ?? 90) / 100) * 255).toString(16).padStart(2, '0');
                  const fontFamily = (
                    { impact:          'Impact, "Arial Narrow", sans-serif',
                      arialbd:         '"Arial Black", Arial, sans-serif',
                      arial:           'Arial, sans-serif',
                      bebas:           '"Bebas Neue", Impact, sans-serif',
                      anton:           '"Anton", Impact, sans-serif',
                      ariblk:          '"Arial Black", Impact, sans-serif',
                      gothicb:         '"Century Gothic", Futura, sans-serif',
                      verdanab:        'Verdana, Geneva, sans-serif',
                      calibrib:        'Calibri, "Gill Sans", sans-serif',
                      comicbd:         '"Comic Sans MS", Chalkboard, sans-serif',
                      trebucbd:        '"Trebuchet MS", Tahoma, sans-serif',
  // ── Bundled fonts ──
  // loaded via @font-face or matched by name in browser
                      montserrat:      'Montserrat, "Trebuchet MS", sans-serif',
                      luckiestguy:     '"Luckiest Guy", Impact, cursive',
                      nunito:          'Nunito, "Century Gothic", sans-serif',
                      permanentmarker: '"Permanent Marker", "Comic Sans MS", cursive',
                    }[editState?.font_name]
                  ) || `"${editState?.font_name}", Impact, sans-serif`;
                  const rotation = editState?.text_rotation || 0;

                  const isTitleSelected = selectedLayer?.type === 'title';
                  return (
                    <div className={`absolute pointer-events-auto select-none z-30 transition-shadow ${
                      isTitleSelected ? 'ring-2 ring-cyan-400/80' : 'hover:ring-1 hover:ring-cyan-400/40'
                    }`}
                      style={{
                        top: `${yPct}%`,
                        left: '50%',
                        width: `${boxW}px`,
                        transform: `translate(calc(-50% + ${textX}px), -50%) rotate(${rotation}deg)`,
                        transformOrigin: 'center center'
                      }}
                      onPointerDown={(e) => {
                        selectAndFocusLayer('title');
                        if (e.target.dataset.handle) return;
                        dragRect.current      = canvasRef.current.getBoundingClientRect();
                        dragStartPos.current  = { x: e.clientX, y: e.clientY };
                        dragStartText.current = { x: editState?.text_x ?? 0, y: editState?.text_y ?? 60 };
                        dragActive.current    = true;
                        e.stopPropagation();
                        e.preventDefault();
                      }}
                      onDoubleClick={(e) => {
                        e.stopPropagation();
                        setIsEditingTitleInline(true);
                      }}>

                      {/* Title Background Box ?? Frame or CapCut per-line tight mode */}
                      {(() => {
                        const boxMode     = editState?.box_mode || 'frame';
                        const boxOpacity  = editState?.box_opacity ?? 90;
                        const boxRad      = editState?.box_radius ?? 40;
                        const boxRadPx    = Math.round(boxRad * scale);
                        const rawTitleText = currentEditItem?.title || '';
                        const titleText   = editState?.title_uppercase ? rawTitleText.toUpperCase() : rawTitleText;
                        const strokeEnabled = editState?.stroke_enabled !== false;
                        const strokeWidth = editState?.stroke_width ?? 0;
                        const strokeColor = editState?.stroke_color_hex || '#000000';
                        // Outer-only stroke via 8-direction text-shadow — matches PIL morphological dilation.
                        // Unlike -webkit-text-stroke (which strokes both inside/outside, thinning letters),
                        // this approach only adds shadow outside the letter boundary, identical to export.
                        const strokePx = strokeEnabled && strokeWidth > 0
                          ? Math.max(1, Math.round(strokeWidth * scale))
                          : 0;
                        const strokeShadow = strokePx > 0
                          ? [
                              [-strokePx, -strokePx], [strokePx, -strokePx],
                              [-strokePx,  strokePx], [strokePx,  strokePx],
                              [0,         -strokePx], [0,          strokePx],
                              [-strokePx,  0],        [strokePx,   0],
                            ].map(([dx, dy]) => `${dx}px ${dy}px 0 ${strokeColor}`).join(', ')
                          : 'none';
                        const textStyle   = {
                          fontFamily, fontSize: `${fontSize}px`,
                          color: editState?.text_color_hex || '#ffffff',
                          textShadow: strokeShadow,
                          textAlign: editState?.text_align || 'left',
                          fontWeight: editState?.font_bold ? 'bold' : 'normal',
                          fontStyle: editState?.font_italic ? 'italic' : 'normal',
                          lineHeight: editState?.line_height || 1.2,
                          letterSpacing: `${(editState?.letter_spacing ?? 0) * scale}px`,
                        };

                        const handles = isTitleSelected ? (
                          <>
                            {/* ── Rotate handle ── */}
                            <div className="absolute -top-7 left-1/2 -translate-x-1/2 flex flex-col items-center pointer-events-auto"
                              data-handle="rotate"
                              onPointerDown={(e) => {
                                e.stopPropagation();
                                const startX = e.clientX;
                                const startRot = rotation;
                                const onRotateMove = (re) => {
                                  const deltaX = re.clientX - startX;
                                  const newRot = Math.max(-45, Math.min(45, Math.round(startRot + deltaX * 0.5)));
                                  patchEdit({ text_rotation: newRot });
                                };
                                const onRotateUp = () => {
                                  window.removeEventListener('pointermove', onRotateMove);
                                  window.removeEventListener('pointerup', onRotateUp);
                                };
                                window.addEventListener('pointermove', onRotateMove);
                                window.addEventListener('pointerup', onRotateUp);
                              }}>
                              <div className="w-5 h-5 rounded-full bg-indigo-600 border border-indigo-300 text-white flex items-center justify-center shadow-lg hover:scale-125 transition-transform cursor-grab active:cursor-grabbing"
                                title="Drag left/right to rotate text box">
                                <RotateCw className="w-2.5 h-2.5" />
                              </div>
                              <div className="w-0.5 h-2 bg-cyan-400/80" />
                            </div>
                            {/* ── 4 corner resize handles ── */}
                            <div className="absolute -top-1.5 -left-1.5 w-3.5 h-3.5 rounded-sm bg-white border-2 border-cyan-500 shadow cursor-nwse-resize hover:scale-125 transition-transform z-40" data-handle="resize-tl" onPointerDown={(e) => startTitleCornerResize(e, 'tl')} />
                            <div className="absolute -top-1.5 -right-1.5 w-3.5 h-3.5 rounded-sm bg-white border-2 border-cyan-500 shadow cursor-nesw-resize hover:scale-125 transition-transform z-40" data-handle="resize-tr" onPointerDown={(e) => startTitleCornerResize(e, 'tr')} />
                            <div className="absolute -bottom-1.5 -left-1.5 w-3.5 h-3.5 rounded-sm bg-white border-2 border-cyan-500 shadow cursor-nesw-resize hover:scale-125 transition-transform z-40" data-handle="resize-bl" onPointerDown={(e) => startTitleCornerResize(e, 'bl')} />
                            <div className="absolute -bottom-1.5 -right-1.5 w-3.5 h-3.5 rounded-sm bg-white border-2 border-cyan-500 shadow cursor-nwse-resize hover:scale-125 transition-transform z-40" data-handle="resize-br" onPointerDown={(e) => startTitleCornerResize(e, 'br')} />
                          </>
                        ) : null;

                        const textContent = isEditingTitleInline ? (
                          <textarea autoFocus value={titleText}
                            onChange={(e) => {
                              const newTitle = e.target.value;
                              updateClipTitle(selEditIdx, newTitle);
                            }}
                            onBlur={(e) => {
                              updateClipTitle(selEditIdx, e.target.value, true);
                              setIsEditingTitleInline(false);
                            }}
                            onKeyDown={(e) => {
                              if (e.key === 'Enter' && !e.shiftKey) {
                                e.preventDefault();
                                updateClipTitle(selEditIdx, e.target.value, true);
                                setIsEditingTitleInline(false);
                              }
                            }}
                            className="w-full bg-black/90 text-white rounded p-1 outline-none resize-none"
                            style={{ fontFamily, fontSize: `${fontSize}px`, textAlign: editState?.text_align || 'left', lineHeight: editState?.line_height || 1.2, letterSpacing: `${(editState?.letter_spacing ?? 0) * scale}px` }}
                          />
                        ) : null;

                        // Mode-specific padding matching app.py _make_title_image exactly at 1080px → scaled to preview
                        // Frame:  pad_x=40,              pad_y=26.67 (full box)
                        // CapCut: l_pad_x=fontSize*0.35, l_pad_y=lineH*0.16 (per-line bubble)
                        // Badges: l_pad_x=fontSize*0.35, l_pad_y=lineH*0.08 (per-line separate)
                        let padH, padV;
                        if (boxMode === 'frame') {
                          padH = Math.round(40 * scale);            // ≈ 12px
                          padV = Math.round(26.67 * scale);         // ≈ 8px
                        } else if (boxMode === 'capcut') {
                          padH = Math.max(3, Math.round(fontSize * 0.35));  // ≈ 5px, matches PIL l_pad_x
                          padV = Math.max(1, Math.round(fontSize * 0.16));  // ≈ 2px, matches PIL l_pad_y
                        } else {
                          // badges
                          padH = Math.max(3, Math.round(fontSize * 0.35));  // ≈ 5px
                          padV = Math.max(1, Math.round(fontSize * 0.08));  // ≈ 1px
                        }
                        const effRadPx = Math.round(boxRad * scale); // matches PIL: radius applied as-is
                        const frameAlign = editState?.text_align || 'center';


                        const wrapPct = Math.max(0.3, Math.min(1.0, editState?.title_wrap_pct ?? 1.0));
                        const fullContainerW = FW - 2 * 26.67;
                        const boxW1080 = fullContainerW * wrapPct;
                        const fontSize1080 = editState?.font_size || 52;
                        const isBubbleMode = (boxMode === 'capcut' || boxMode === 'badges');
                        const lPadX1080 = Math.max(6.0, Math.round(fontSize1080 * 0.35));
                        const padX1080 = isBubbleMode ? (20.0 + lPadX1080) : 40.0;
                        const maxTextW1080 = Math.max(50.0, boxW1080 - 2 * padX1080);
                        const fontSpec1080 = `${editState?.font_italic ? 'italic' : 'normal'} ${editState?.font_bold ? 'bold' : 'normal'} ${fontSize1080}px ${fontFamily}`;
                        const letterSp1080 = editState?.letter_spacing ?? 0;

                        const cleanPreviewTitle = titleText.replace(/\s+/g, ' ').trim().toLowerCase();
                        const hasValidPreviewLines = Array.isArray(editState?.title_lines) && editState.title_lines.length > 0 &&
                          editState.title_lines.join(' ').replace(/\s+/g, ' ').trim().toLowerCase() === cleanPreviewTitle;

                        const lines = hasValidPreviewLines
                          ? editState.title_lines
                          : wrapTitleText(titleText, fontSpec1080, maxTextW1080, letterSp1080);

                        if (boxMode === 'capcut' && boxOpacity > 0) {
  // ── Authentic CapCut Continuous Bubble ──
  // (Hút chân không liền khối):
  // ── Uses CSS box-decoration-break clone ──
  // ── Wraps with exact lines matching canvas and PIL export 1:1 ──
                          return (
                            <div className="relative border-2 border-dashed border-cyan-400/80 hover:border-yellow-300 cursor-move transition-colors p-1"
                              style={{
                                width: `${boxW}px`,
                                textAlign: frameAlign,
                              }}>
                              {handles}
                              {textContent || (
                                <div style={{
                                  textAlign: frameAlign,
                                  lineHeight: editState?.line_height || 1.35,
                                  padding: `${padV}px ${padH}px`,
                                }}>
                                  <span style={{
                                    ...textStyle,
                                    display: 'inline',
                                    backgroundColor: `${boxHex}${boxAlpha}`,
                                    borderRadius: `${effRadPx}px`,
                                    boxDecorationBreak: 'clone',
                                    WebkitBoxDecorationBreak: 'clone',
                                    padding: `${padV}px ${padH}px`,
                                    boxShadow: `${padH}px 0 0 ${boxHex}${boxAlpha}, -${padH}px 0 0 ${boxHex}${boxAlpha}`,
                                    lineHeight: editState?.line_height || 1.35,
                                    wordBreak: 'break-word',
                                    whiteSpace: 'pre-line',
                                  }}>
                                    {lines.join('\n')}
                                  </span>
                                </div>
                              )}
                            </div>
                          );
                        }

                        if (boxMode === 'badges' && boxOpacity > 0) {
  // ── Separate Badges mode ──
  // (từng thanh rời có khe hở):
                          return (
                            <div className="relative border-2 border-dashed border-cyan-400/80 hover:border-yellow-300 cursor-move transition-colors p-1"
                              style={{ width: `${boxW}px` }}>
                              {handles}
                              {textContent || (
                                <div className="flex flex-col select-none" style={{
                                  alignItems: frameAlign === 'right' ? 'flex-end' : frameAlign === 'center' ? 'center' : 'flex-start',
                                }}>
                                  {lines.map((line, i) => (
                                    <div key={i} style={{
                                      display: 'flex',
                                      justifyContent: frameAlign === 'right' ? 'flex-end' : frameAlign === 'center' ? 'center' : 'flex-start',
                                      marginBottom: i < lines.length - 1 ? `${Math.max(2, Math.round(fontSize * 0.15))}px` : 0,
                                      maxWidth: '100%',
                                    }}>
                                      <span style={{
                                        ...textStyle,
                                        display: 'inline-block',
                                        backgroundColor: `${boxHex}${boxAlpha}`,
                                        borderRadius: `${effRadPx}px`,
                                        padding: `${padV}px ${padH}px`,
                                        lineHeight: 1.15,
                                        wordBreak: 'break-word',
                                        whiteSpace: 'pre-wrap',
                                      }}>{line || '\u00A0'}</span>
                                    </div>
                                  ))}
                                </div>
                              )}
                            </div>
                          );
                        }

                        // ⬜ Frame mode (full-width rectangular box)
                        return (
                          <div className="relative border-2 border-dashed border-cyan-400/80 hover:border-yellow-300 cursor-move transition-colors"
                            style={{
                              width: `${boxW}px`,
                              backgroundColor: boxOpacity > 0 ? `${boxHex}${boxAlpha}` : 'transparent',
                              borderRadius: `${boxRadPx}px`,
                              padding: `${padV}px ${padH}px`,
                            }}>
                            {handles}
                            {textContent || (
                              <p style={{
                                ...textStyle,
                                textAlign: frameAlign,
                                wordBreak: 'break-word',
                                whiteSpace: 'pre-line',
                                lineHeight: editState?.line_height || 1.25,
                              }}>
                                {lines.join('\n')}
                              </p>
                            )}
                          </div>
                        );
                      })()}
                    </div>
                  );
                })()}

                {/* ???? Subtitle Overlay ?? live WYSIWYG preview matching sub_style, font, colors ???? */}
                {editState?.subtitles && (() => {
                  const subStyle = editState?.sub_style || 'Normal';
                  const marginPx = editState?.sub_margin_v || 200;
                  const subXPx   = editState?.sub_x || 0;
                  const bottomPct = Math.max(2, Math.min(80, (marginPx / FH) * 100));
                  const subX = Math.round(subXPx * (324 / 1080));
                  const fontSize = Math.max(9, Math.round((editState?.sub_font_size || 36) * (324 / 1080)));
                  const highlightColor = editState?.sub_highlight_color || '#FFD700';
                  const dimColor = editState?.sub_dim_color || '#FFFFFF';
                  const subUppercase = editState?.sub_uppercase || false;
                  const subFontMap = {
                    arialbd:         '"Arial Bold", Arial, sans-serif',
                    impact:          'Impact, sans-serif',
                    bebas:           '"Bebas Neue", Impact, sans-serif',
                    anton:           '"Anton", Impact, sans-serif',
                    ariblk:          '"Arial Black", Arial, sans-serif',
                    gothicb:         '"Century Gothic", Arial, sans-serif',
                    verdanab:        '"Verdana", Arial, sans-serif',
                    arial:           'Arial, sans-serif',
  // ── Bundled fonts ──
  // loaded via @font-face from /api/font/file
                    montserrat:      'Montserrat, "Trebuchet MS", sans-serif',
                    luckiestguy:     '"Luckiest Guy", Impact, cursive',
                    nunito:          '"Nunito Light", "Century Gothic", sans-serif',
                    permanentmarker: '"Permanent Marker", "Comic Sans MS", cursive',
                  };
                  const subFF = subFontMap[editState?.sub_font_name || 'arialbd'] || 'Arial Bold';

                  let previewWords = ['Police', 'Officer', 'Exposes'];
                  if (editState?.words_data && editState.words_data.length >= 2) {
                    previewWords = editState.words_data.slice(0, 4).map(w => w.word);
                  } else if (editState?.srt_content) {
                    const lines = editState.srt_content.split(/\r?\n/).map(l => l.trim()).filter(l => l && !/^\d+$/.test(l) && !/-->/.test(l));
                    if (lines.length > 0) {
                      const parsed = lines[0].split(/\s+/).filter(Boolean);
                      if (parsed.length > 0) previewWords = parsed.slice(0, 4);
                    }
                  }
                  if (subUppercase) {
                    previewWords = previewWords.map(w => w.toUpperCase());
                  }
                  const sampleText = previewWords.join(' ');

  // ── Approximate ASS Outline ──
  // 3 Shadow=1 via CSS multi-shadow at preview scale
                  const bgBoxEnabled  = editState?.sub_bg_box || false;
                  const bgBoxColor    = editState?.sub_bg_box_color || '#000000';
                  const bgBoxOpacity  = (editState?.sub_bg_box_opacity ?? 80) / 100;
  // ── hex ──
                  const hexToRgba = (hex, alpha) => {
                    const h = hex.replace('#', '');
                    const r = parseInt(h.slice(0, 2), 16);
                    const g = parseInt(h.slice(2, 4), 16);
                    const b = parseInt(h.slice(4, 6), 16);
                    return `rgba(${r},${g},${b},${alpha})`;
                  };

  // ── When bg box is ──
  // active: no text-shadow outline; use colored background
                  const outlineShadow = bgBoxEnabled ? 'none' : [
                    '-1px -1px 0 #000', '1px -1px 0 #000',
                    '-1px  1px 0 #000', '1px  1px 0 #000',
                    ' 0px -1px 0 #000', '0px  1px 0 #000',
                    '-1px  0px 0 #000', '1px  0px 0 #000',
                    '2px 2px 4px rgba(0,0,0,0.75)',
                  ].join(', ');

  // ── CapCut box style shared props ──
const boxStyle = bgBoxEnabled ? {
                    display: 'inline-block',
                    backgroundColor: hexToRgba(bgBoxColor, bgBoxOpacity),
                    borderRadius: `${Math.round(fontSize * 0.25)}px`,
                    padding: `${Math.round(fontSize * 0.12)}px ${Math.round(fontSize * 0.28)}px`,
                    lineHeight: 1.25,
                  } : {};

                  const isSubSelected = selectedLayer?.type === 'subtitle';

                  return (
                    <div
                      onPointerDown={(e) => {
                        selectAndFocusLayer('subtitle');
                        if (e.target.dataset.handle) return;
                        if (!canvasRef.current) return;
                        dragRect.current      = canvasRef.current.getBoundingClientRect();
                        dragStartPos.current  = { x: e.clientX, y: e.clientY };
                        dragStartSub.current  = { margin_v: editState?.sub_margin_v ?? 200, x: editState?.sub_x ?? 0 };
                        subDragActive.current = true;
                        e.stopPropagation();
                        e.preventDefault();
                      }}
                      className={`absolute select-none z-30 transition-shadow pointer-events-auto cursor-grab active:cursor-grabbing text-center ${
                        isSubSelected
                          ? 'ring-2 ring-emerald-400/90 bg-emerald-950/25 rounded-md px-2.5 py-1.5 shadow-xl'
                          : 'hover:ring-1 hover:ring-emerald-400/50 rounded-md px-2 py-1'
                      }`}
                      style={{
                        bottom: `${bottomPct}%`,
                        left: '50%',
                        transform: `translateX(calc(-50% + ${subX}px))`,
                        maxWidth: '92%',
                        width: 'max-content',
                      }}>

                      {/* Subtitle Handles and Mini Toolbar when selected */}
                      {isSubSelected && (
                        <>
                          <div className="absolute -top-7 left-1/2 -translate-x-1/2 flex items-center gap-1.5 bg-[#0e1017]/95 border border-emerald-500/50 text-emerald-300 text-[11px] font-semibold px-2.5 py-0.5 rounded-full shadow-lg whitespace-nowrap z-50 pointer-events-auto tabular-nums">
                            <span className="flex items-center gap-1">💬 Phụ đề</span>
                            <span className="text-slate-500">•</span>
                            <span>Cỡ: {editState?.sub_font_size || 36}px</span>
                            <span className="text-slate-500">•</span>
                            <span>Y: {editState?.sub_margin_v || 200}px</span>
                            {(editState?.sub_x || 0) !== 0 && (
                              <>
                                <span className="text-gray-500">•</span>
                                <button
                                  type="button"
                                  onPointerDown={(e) => {
                                    e.stopPropagation();
                                    patchEdit({ sub_x: 0 });
                                  }}
                                  className="text-amber-300 hover:text-amber-200 underline cursor-pointer"
                                  title="Căn lại giữa ngang">
                                  ↺ Giữa
                                </button>
                              </>
                            )}
                          </div>

                          {/* 4 Corner Resize Handles for sub_font_size */}
                          <div
                            className="absolute -top-1.5 -left-1.5 w-3.5 h-3.5 rounded-sm bg-white border-2 border-emerald-500 shadow cursor-nwse-resize hover:scale-125 transition-transform z-40"
                            data-handle="resize-tl"
                            onPointerDown={(e) => startSubtitleCornerResize(e, 'tl')}
                            title="Kéo góc để chỉnh cỡ chữ phụ đề"
                          />
                          <div
                            className="absolute -top-1.5 -right-1.5 w-3.5 h-3.5 rounded-sm bg-white border-2 border-emerald-500 shadow cursor-nesw-resize hover:scale-125 transition-transform z-40"
                            data-handle="resize-tr"
                            onPointerDown={(e) => startSubtitleCornerResize(e, 'tr')}
                            title="Kéo góc để chỉnh cỡ chữ phụ đề"
                          />
                          <div
                            className="absolute -bottom-1.5 -left-1.5 w-3.5 h-3.5 rounded-sm bg-white border-2 border-emerald-500 shadow cursor-nesw-resize hover:scale-125 transition-transform z-40"
                            data-handle="resize-bl"
                            onPointerDown={(e) => startSubtitleCornerResize(e, 'bl')}
                            title="Kéo góc để chỉnh cỡ chữ phụ đề"
                          />
                          <div
                            className="absolute -bottom-1.5 -right-1.5 w-3.5 h-3.5 rounded-sm bg-white border-2 border-emerald-500 shadow cursor-nwse-resize hover:scale-125 transition-transform z-40"
                            data-handle="resize-br"
                            onPointerDown={(e) => startSubtitleCornerResize(e, 'br')}
                            title="Kéo góc để chỉnh cỡ chữ phụ đề"
                          />
                        </>
                      )}
                      {subStyle === 'Word Pop' || subStyle === 'Highlight Line' || subStyle === 'Viral Bounce' ? (
                        <p style={{
                          fontSize: `${fontSize}px`,
                          fontWeight: editState?.sub_bold !== false ? 'bold' : 'normal',
                          fontStyle: editState?.sub_italic ? 'italic' : 'normal',
                          fontFamily: subFF,
                          letterSpacing: '0.02em',
                          lineHeight: bgBoxEnabled ? 1.6 : 1.2,
                          textShadow: outlineShadow,
                          transform: subStyle === 'Viral Bounce' ? 'scale(1.04)' : 'none',
                        }}>
                          {bgBoxEnabled ? (
                            <>
                              {previewWords.map((pw, pwi) => {
                                const isHl = subStyle === 'Word Pop' || subStyle === 'Viral Bounce' || pwi === 0;
                                const clr = isHl ? highlightColor : dimColor;
                                return (
                                  <span
                                    key={pwi}
                                    style={{
                                      ...boxStyle,
                                      color: clr,
                                      marginRight: pwi < previewWords.length - 1 ? `${Math.round(fontSize * 0.12)}px` : 0
                                    }}>
                                    {pw}
                                  </span>
                                );
                              })}
                            </>
                          ) : (
                            <>
                              {previewWords.map((pw, pwi) => {
                                const isHl = subStyle === 'Word Pop' || subStyle === 'Viral Bounce' || pwi === 0;
                                const clr = isHl ? highlightColor : dimColor;
                                return (
                                  <React.Fragment key={pwi}>
                                    <span style={{ color: clr }}>{pw}</span>
                                    {pwi < previewWords.length - 1 && ' '}
                                  </React.Fragment>
                                );
                              })}
                            </>
                          )}
                        </p>
                      ) : (
  // ── Normal mode ──
bgBoxEnabled ? (
  // ── CapCut ──
  // box: wrapping container with bg, then text
                          <div style={{
                            display: 'inline-block',
                            textAlign: 'center',
                          }}>
                            <p style={{
                              ...boxStyle,
                              fontSize: `${fontSize}px`,
                              fontFamily: subFF,
                              fontWeight: editState?.sub_bold !== false ? 'bold' : 'normal',
                              fontStyle: editState?.sub_italic ? 'italic' : 'normal',
                              color: dimColor,
                              lineHeight: 1.25,
                              textShadow: 'none',
                              whiteSpace: 'normal',
                              wordBreak: 'break-word',
                            }}>
                              {sampleText}
                            </p>
                          </div>
                        ) : (
                          <p style={{
                            fontSize: `${fontSize}px`,
                            fontFamily: subFF,
                            fontWeight: editState?.sub_bold !== false ? 'bold' : 'normal',
                            fontStyle: editState?.sub_italic ? 'italic' : 'normal',
                            color: dimColor,
                            lineHeight: 1.2,
                            textShadow: outlineShadow,
                          }}>
                            {sampleText}
                          </p>
                        )
                      )}
                    </div>
                  );
                })()}



                {/* Blur Mask indicator lines — top/bottom crop guide on foreground video */}
                {(editState?.source_mask_top > 0 || editState?.source_mask_bottom > 0) && (() => {
                  const { fgX = 0, fgY = 0, fgW = 324, fgH = 182 } = videoFrameRef.current || {};
                  const topVal = editState?.source_mask_top || 0;
                  const botVal = (editState?.source_mask_mode === 'bottom' || editState?.source_mask_mode === 'both')
                                 ? (editState?.source_mask_bottom || 0) : 0;
                  const lineTopY = fgY + topVal * fgH;
                  const lineBotY = fgY + fgH - botVal * fgH;

                  return (
                    <>
                      {topVal > 0 && (
                        <div className="absolute border-b border-dashed border-cyan-400/80 pointer-events-none flex justify-end px-1 z-20"
                          style={{ left: `${fgX}px`, top: `${lineTopY}px`, width: `${fgW}px` }}>
                          <span className="text-[11px] bg-cyan-950/90 text-cyan-200 px-1.5 py-0.5 rounded -mt-3 font-semibold shadow tabular-nums">
                            Top {(topVal * 100).toFixed(0)}%
                          </span>
                        </div>
                      )}
                      {botVal > 0 && (
                        <div className="absolute border-t border-dashed border-cyan-400/80 pointer-events-none flex justify-end px-1 z-20"
                          style={{ left: `${fgX}px`, top: `${lineBotY}px`, width: `${fgW}px` }}>
                          <span className="text-[11px] bg-cyan-950/90 text-cyan-200 px-1.5 py-0.5 rounded -mb-3 font-semibold shadow tabular-nums">
                            Bottom {(botVal * 100).toFixed(0)}%
                          </span>
                        </div>
                      )}
                    </>
                  );
                })()}

                {/* Multitrack Overlay Layers (Interactive Drag, Resize, Rotate & BiRefNet Cutout Preview) */}
                {(editState?.overlays || []).map((ovl, idx) => {
                  if (ovl.enabled === false) return null;
                  const left = (ovl.x / FW) * 100;
                  const top = (ovl.y / FH) * 100;
                  const width = (ovl.w / FW) * 100;
                  const height = (ovl.h / FH) * 100;
                  const opacity = (ovl.opacity ?? 100) / 100;
                  const rotation = ovl.rotation ?? 0;
                  const isSelected = selOverlayIdx === idx;
                  const isImg = ovl.type !== 'video';
                  const assetUrl = toAssetUrl(ovl.remove_bg && ovl.remove_bg_url ? ovl.remove_bg_url : ovl.url);

                  const stTime = ovl.start_time ?? 0;
                  const endTime = ovl.end_time ?? 0;
                  const hasTime = stTime > 0 || endTime > 0;
                  const isVisible = !hasTime || (currentTime >= stTime && (endTime > 0 ? currentTime <= endTime : true));

                  if (!isVisible && !isSelected) return null;

                  return (
                    <div
                      key={ovl.id || idx}
                      onPointerDown={(e) => {
                        selectAndFocusLayer('overlay', idx);
                        if (e.target.dataset.handle) return;
                        startOverlayMove(e, idx);
                      }}
                      className={`absolute select-none pointer-events-auto cursor-move transition-shadow ${
                        isSelected
                          ? !isVisible
                            ? 'ring-2 ring-dashed ring-amber-400 border border-dashed border-amber-300 z-35'
                            : 'ring-2 ring-pink-500 border border-pink-400 z-35 shadow-2xl'
                          : 'hover:ring-1 hover:ring-pink-400/60 z-25'
                      }`}
                      style={{
                        left: `${left}%`,
                        top: `${top}%`,
                        width: `${width}%`,
                        height: `${height}%`,
                        opacity: !isVisible && isSelected ? Math.min(opacity, 0.35) : opacity,
                        transform: `rotate(${rotation}deg)`,
                        transformOrigin: 'center center',
                      }}>
                      {/* Inactive timeline indicator badge when selected */}
                      {!isVisible && isSelected && (
                        <div className="absolute -top-5 inset-x-0 flex justify-center pointer-events-none z-50">
                          <span className="bg-amber-950/95 text-amber-200 border border-amber-500/60 text-[11px] font-semibold px-1.5 py-0.5 rounded shadow whitespace-nowrap tabular-nums">
                            ⏱ Ẩn tại {currentTime.toFixed(1)}s ({stTime.toFixed(0)}s–{endTime > 0 ? endTime.toFixed(0) + 's' : 'Hết'})
                          </span>
                        </div>
                      )}
                      {/* Asset Media Element */}
                      {isImg ? (
                        <img
                          src={assetUrl}
                          alt=""
                          draggable={false}
                          className="w-full h-full object-contain pointer-events-none"
                          style={{ filter: isSelected ? 'drop-shadow(0 0 4px rgba(236,72,153,0.5))' : 'none' }}
                        />
                      ) : (
                        <video
                          src={assetUrl}
                          muted
                          playsInline
                          autoPlay
                          loop
                          className="w-full h-full object-contain pointer-events-none"
                        />
                      )}

                      {/* Selection Handles (Top Rotate Handle + 4 Corner Resize Handles) */}
                      {isSelected && (
                        <>
                          <div
                            className="absolute -top-6 left-1/2 -translate-x-1/2 flex flex-col items-center pointer-events-auto z-40 cursor-grab active:cursor-grabbing"
                            data-handle="rotate"
                            onPointerDown={(e) => startOverlayRotate(e, idx)}>
                            <div className="w-4 h-4 rounded-full bg-pink-600 border border-pink-200 text-white flex items-center justify-center shadow-lg hover:scale-125 transition-transform"
                              title="Kéo sang trái/phải để xoay layer">
                              <RotateCw className="w-2.5 h-2.5" />
                            </div>
                            <div className="w-0.5 h-1.5 bg-pink-400/80" />
                          </div>

                          <div
                            className="absolute -top-1.5 -left-1.5 w-3 h-3 rounded-full bg-white border-2 border-pink-500 shadow cursor-nwse-resize hover:scale-125 transition-transform z-40"
                            data-handle="resize-tl"
                            onPointerDown={(e) => startOverlayResize(e, idx, 'tl')}
                          />
                          <div
                            className="absolute -top-1.5 -right-1.5 w-3 h-3 rounded-full bg-white border-2 border-pink-500 shadow cursor-nesw-resize hover:scale-125 transition-transform z-40"
                            data-handle="resize-tr"
                            onPointerDown={(e) => startOverlayResize(e, idx, 'tr')}
                          />
                          <div
                            className="absolute -bottom-1.5 -left-1.5 w-3 h-3 rounded-full bg-white border-2 border-pink-500 shadow cursor-nesw-resize hover:scale-125 transition-transform z-40"
                            data-handle="resize-bl"
                            onPointerDown={(e) => startOverlayResize(e, idx, 'bl')}
                          />
                          <div
                            className="absolute -bottom-1.5 -right-1.5 w-3 h-3 rounded-full bg-white border-2 border-pink-500 shadow cursor-nwse-resize hover:scale-125 transition-transform z-40"
                            data-handle="resize-br"
                            onPointerDown={(e) => startOverlayResize(e, idx, 'br')}
                          />
                        </>
                      )}
                    </div>
                  );
                })}

                {/* Active Blur Box Draw Rectangle */}
                {drawMode && drawStart && drawCurrent && (() => {
                  const minX = Math.min(drawStart.x, drawCurrent.x);
                  const minY = Math.min(drawStart.y, drawCurrent.y);
                  const w = Math.abs(drawCurrent.x - drawStart.x);
                  const h = Math.abs(drawCurrent.y - drawStart.y);
                  return (
                    <div className="absolute border-2 border-dashed border-yellow-300 bg-yellow-400/20 z-40 pointer-events-none"
                      style={{ left: `${minX}px`, top: `${minY}px`, width: `${w}px`, height: `${h}px` }}>
                      <span className="text-[11px] bg-yellow-400 text-slate-950 font-bold px-1.5 py-0.5 rounded shadow">Vẽ vùng làm mờ</span>
                    </div>
                  );
                })()}

                {/* Existing Blur Boxes overlays */}
                {(editState?.blur_boxes || []).map((b, idx) => {
                  const { fgX, fgY, fgW, fgH } = videoFrameRef.current;
                  const boxStyle = b.video_rel
                    ? { left: `${fgX + b.x * fgW}px`, top: `${fgY + b.y * fgH}px`, width: `${b.w * fgW}px`, height: `${b.h * fgH}px` }
                    : { left: `${(b.x / FW) * 100}%`, top: `${(b.y / FH) * 100}%`, width: `${(b.w / FW) * 100}%`, height: `${(b.h / FH) * 100}%` };
                  const isSelected = selBlurBoxIdx === idx;
                  const modeIcon = b.mode === 'delogo' ? '🔍' : b.mode === 'inpaint' ? '🧹' : '🫧';

                  const stTime = b.start_time ?? 0;
                  const endTime = b.end_time ?? 0;
                  const hasTime = stTime > 0 || endTime > 0;
                  const isActive = !hasTime || (currentTime >= stTime && (endTime > 0 ? currentTime <= endTime : true));

                  return (
                    <div key={b.id || idx}
                      onPointerDown={(e) => {
                        selectAndFocusLayer('blur_box', idx);
                        startBlurBoxMove(e, idx);
                      }}
                      className={`blur-box-item absolute border-2 rounded-sm select-none pointer-events-auto flex items-start justify-between p-0.5 cursor-move transition-[border-color,opacity] ${
                        isSelected
                          ? 'border-yellow-400/90 bg-transparent z-30 shadow-lg ring-1 ring-yellow-400/40 opacity-100'
                          : isActive
                            ? 'border-cyan-400/70 bg-transparent z-20 hover:border-cyan-300 opacity-80'
                            : 'border-gray-500/30 bg-transparent z-10 opacity-20 hover:opacity-60'
                      }`}
                      style={boxStyle}>

                      <span className="text-[11px] font-bold bg-black/80 text-cyan-300 px-1 py-0.5 rounded leading-none flex items-center gap-0.5 tabular-nums">
                        {modeIcon} #{idx + 1}
                        {hasTime && <span className={isActive ? "text-amber-300 font-bold" : "text-slate-400"}>⏱{stTime.toFixed(1)}s–{endTime.toFixed(1)}s</span>}
                      </span>

                      <button onClick={(e) => {
                        e.stopPropagation();
                        patchEdit({ blur_boxes: (editState?.blur_boxes || []).filter((_, i) => i !== idx) });
                        if (selBlurBoxIdx === idx) setSelBlurBoxIdx(-1);
                      }} className="text-[11px] font-bold text-white bg-red-600/90 hover:bg-red-600 rounded-full w-4 h-4 flex items-center justify-center leading-none">×</button>

                      {isSelected && (
                        <>
                          <div className="absolute -top-1.5 -left-1.5 w-3 h-3 rounded-full bg-yellow-300 border-2 border-black shadow cursor-nwse-resize hover:scale-125 transition-transform z-40"
                            data-handle="resize-tl"
                            onPointerDown={(e) => startBlurBoxResize(e, idx, 'tl')} />
                          <div className="absolute -top-1.5 -right-1.5 w-3 h-3 rounded-full bg-yellow-300 border-2 border-black shadow cursor-nesw-resize hover:scale-125 transition-transform z-40"
                            data-handle="resize-tr"
                            onPointerDown={(e) => startBlurBoxResize(e, idx, 'tr')} />
                          <div className="absolute -bottom-1.5 -left-1.5 w-3 h-3 rounded-full bg-yellow-300 border-2 border-black shadow cursor-nesw-resize hover:scale-125 transition-transform z-40"
                            data-handle="resize-bl"
                            onPointerDown={(e) => startBlurBoxResize(e, idx, 'bl')} />
                          <div className="absolute -bottom-1.5 -right-1.5 w-3 h-3 rounded-full bg-yellow-300 border-2 border-black shadow cursor-nwse-resize hover:scale-125 transition-transform z-40"
                            data-handle="resize-br"
                            onPointerDown={(e) => startBlurBoxResize(e, idx, 'br')} />
                        </>
                      )}
                    </div>
                  );
                })}

                <CustomTextStageLayer
                  customTexts={editState?.custom_texts || []}
                  selectedLayer={selectedLayer}
                  selCustomTextIdx={selCustomTextIdx}
                  currentTime={currentTime}
                  canvasRef={canvasRef}
                  onSelectLayer={selectAndFocusLayer}
                  onUpdateCustomTexts={updateCustomTexts}
                  frame={editState.frame}
                />

                <FacebookReelsMockup
                  enabled={fbMockupEnabled && FW === 1080 && FH === 1920}
                  mode={fbMockupMode}
                  opacity={fbMockupOpacity}
                />

                <div className="absolute bottom-2 inset-x-0 text-center pointer-events-none z-10">
                  <span className="bg-black/70 px-2.5 py-0.5 rounded-full text-[11px] text-slate-300">
                    {drawMode ? '✏️ Kéo thả trên khung để vẽ vùng làm mờ' : '↕ Kéo thả để di chuyển tiêu đề'}
                  </span>
                </div>

                {/* F6: Frame border */}
                <div className="absolute inset-0 rounded-2xl border border-[#252b3d] pointer-events-none z-50" />
              </div>

              {/* CapCut-Style Media Control Bar & Multitrack Timeline */}
              {(() => {
                const origVidDur = duration || 16;
                const effectiveVideoDur = (editState?.video_trim_dur > 0 && editState.video_trim_dur < origVidDur)
                  ? editState.video_trim_dur
                  : origVidDur;
                const caOffset = editState?.custom_audio_offset || 0;
                const caTrimStart = editState?.custom_audio_trim_start || 0;
                const caRawDur = editState?.custom_audio_dur || 0;
                const caTrimDur = (editState?.custom_audio_trim_dur > 0)
                  ? editState.custom_audio_trim_dur
                  : Math.max(0, caRawDur - caTrimStart);
                const effectiveAudioEnd = editState?.custom_audio_path ? (caOffset + caTrimDur) : 0;

                const timelineScaleDur = Math.max(origVidDur, effectiveAudioEnd, 1);
                const masterTimelineDur = Math.max(effectiveVideoDur, effectiveAudioEnd, 1);
                const isAudioExtending = effectiveAudioEnd > effectiveVideoDur;

                return (
                  <>
                    <div className="w-full max-w-[324px] bg-[#12151f] border border-[#252b3d] rounded-xl p-2 flex items-center gap-2 shrink-0">
                      <button
                        type="button"
                        onClick={() => setIsPlaying(!isPlaying)}
                        className={`p-1.5 rounded-lg transition-colors flex items-center justify-center shrink-0 ${
                          isPlaying ? 'bg-amber-500 hover:bg-amber-400 text-slate-950' : 'bg-indigo-600 hover:bg-indigo-500 text-white'
                        }`}
                        title={isPlaying ? 'Tạm dừng (Space)' : 'Phát (Space)'}
                      >
                        {isPlaying ? <Square className="w-3.5 h-3.5 fill-current" /> : <Film className="w-3.5 h-3.5 fill-current" />}
                      </button>

                      <input
                        type="range"
                        min={0}
                        max={masterTimelineDur}
                        step={0.05}
                        value={Math.min(currentTime, masterTimelineDur)}
                        onChange={(e) => {
                          const t = parseFloat(e.target.value);
                          setCurrentTime(t);
                          if (videoRef.current) {
                            videoRef.current.currentTime = Math.min(t, effectiveVideoDur);
                          }
                        }}
                        className="flex-1"
                      />

                      <span className="text-[11px] font-mono text-indigo-300 shrink-0 min-w-[78px] text-right tabular-nums">
                        {currentTime.toFixed(1)}s / {masterTimelineDur.toFixed(1)}s
                      </span>
                    </div>

                    {/* CapCut-Style Multitrack Timeline Tracks */}
                    {Boolean(currentEditItem) && (
                      <div className="w-full max-w-[324px] bg-[#12151f] border border-[#252b3d] rounded-xl p-2.5 space-y-2 shrink-0 select-none">
                        <div className="flex items-center justify-between px-0.5 pb-1.5 border-b border-[#252b3d]">
                          <div className="flex items-center gap-1.5">
                            <Layers className="w-3.5 h-3.5 text-pink-400" />
                            <span className="text-[11px] font-bold text-slate-200 tracking-wide uppercase">Timeline CapCut</span>
                          </div>
                          <div className="flex items-center gap-1 text-[11px] font-mono tabular-nums">
                            {isAudioExtending ? (
                              <span className="text-emerald-300 font-semibold bg-emerald-500/15 border border-emerald-500/35 px-1.5 py-0.5 rounded" title="Audio dài hơn video, phần cuối tự động bù màn đen">
                                {masterTimelineDur.toFixed(1)}s (+{(effectiveAudioEnd - effectiveVideoDur).toFixed(1)}s đen)
                              </span>
                            ) : (
                              <span className="text-slate-300">
                                Tổng: <strong className="text-indigo-300">{masterTimelineDur.toFixed(1)}s</strong>
                              </span>
                            )}
                          </div>
                        </div>

                        <div className="space-y-1.5 relative">
                          <div
                            className="absolute top-0 bottom-0 w-0.5 bg-cyan-400 pointer-events-none z-30"
                            style={{ left: `${Math.max(0, Math.min(100, (currentTime / timelineScaleDur) * 100))}%` }}>
                            <div className="w-2 h-2 bg-cyan-400 rotate-45 -ml-[3px] -mt-1 rounded-[1px]" />
                          </div>

                          {/* Track 1: Video chính */}
                          <div
                            onClick={() => selectAndFocusLayer('video')}
                            className={`group rounded-lg bg-[#181c29] p-1.5 space-y-1 cursor-pointer transition-colors ${
                              selectedLayer?.type === 'video'
                                ? 'border-2 border-indigo-500'
                                : 'border border-[#252b3d] hover:border-indigo-500/50'
                            }`}
                          >
                            <div className="flex items-center justify-between text-[11px] px-0.5 text-slate-300">
                              <span className="flex items-center gap-1 font-semibold text-indigo-300 tabular-nums">
                                <Film className="w-3 h-3 text-indigo-400" />
                                <span>Video chính</span>
                                {editState?.video_trim_dur > 0 && (
                                  <span className="text-amber-300 font-normal">({effectiveVideoDur.toFixed(1)}s)</span>
                                )}
                              </span>
                              {editState?.video_trim_dur > 0 && (
                                <button
                                  type="button"
                                  onClick={() => patchEdit({ video_trim_dur: 0 })}
                                  className="text-amber-300 hover:text-amber-200 underline text-[11px]"
                                  title="Khôi phục độ dài video gốc"
                                >
                                  ↺ Khôi phục
                                </button>
                              )}
                            </div>

                            <div
                              className="relative h-7 bg-[#090b10] rounded-md border border-[#252b3d] overflow-hidden cursor-pointer"
                              onClick={(e) => {
                                const rect = e.currentTarget.getBoundingClientRect();
                                const clickX = e.clientX - rect.left;
                                const newT = Math.max(0, Math.min(masterTimelineDur, (clickX / rect.width) * timelineScaleDur));
                                setCurrentTime(newT);
                                if (videoRef.current) videoRef.current.currentTime = Math.min(newT, effectiveVideoDur);
                              }}
                            >
                              <div
                                className="absolute top-0 bottom-0 left-0 rounded-l flex items-center bg-indigo-600/85 border border-indigo-400/60"
                                style={{ width: `${Math.max(2, (effectiveVideoDur / timelineScaleDur) * 100)}%` }}
                              >
                                <span className="truncate px-2 text-[11px] font-semibold text-white flex items-center gap-1 select-none pointer-events-none flex-1 tabular-nums">
                                  🎬 {effectiveVideoDur.toFixed(1)}s
                                </span>

                                <div
                                  onPointerDown={(e) => {
                                    e.stopPropagation();
                                    e.preventDefault();
                                    const trackContainer = e.currentTarget.parentElement?.parentElement;
                                    const rect = trackContainer ? trackContainer.getBoundingClientRect() : { left: 0, width: 280 };
                                    const scaleDur = timelineScaleDur;

                                    const onMove = (me) => {
                                      const mouseX = me.clientX - rect.left;
                                      const targetSec = (mouseX / rect.width) * scaleDur;
                                      let newDur = Math.max(0.5, Math.min(origVidDur, targetSec));
                                      if (newDur >= origVidDur - 0.2) {
                                        newDur = 0;
                                      } else {
                                        newDur = parseFloat(newDur.toFixed(2));
                                      }
                                      patchEdit({ video_trim_dur: newDur });
                                    };
                                    const onUp = () => {
                                      window.removeEventListener('pointermove', onMove);
                                      window.removeEventListener('pointerup', onUp);
                                    };
                                    window.addEventListener('pointermove', onMove);
                                    window.addEventListener('pointerup', onUp);
                                  }}
                                  className="w-3 h-full bg-white/25 hover:bg-white/50 active:bg-white rounded-r flex items-center justify-center cursor-ew-resize select-none shrink-0 transition-colors"
                                  title="Kéo sang trái để thu gọn video, kéo sang phải để kéo dài"
                                >
                                  <div className="w-0.5 h-3 bg-white/90 rounded-full" />
                                </div>
                              </div>

                              {isAudioExtending && (
                                <div
                                  className="absolute top-0 bottom-0 bg-black/90 border-l border-dashed border-slate-600 flex items-center justify-center text-[11px] text-slate-300 font-mono select-none pointer-events-none overflow-hidden tabular-nums"
                                  style={{
                                    left: `${(effectiveVideoDur / timelineScaleDur) * 100}%`,
                                    width: `${((effectiveAudioEnd - effectiveVideoDur) / timelineScaleDur) * 100}%`,
                                  }}
                                >
                                  +{(effectiveAudioEnd - effectiveVideoDur).toFixed(1)}s đen
                                </div>
                              )}
                            </div>
                          </div>

                          {/* Track 2: Âm thanh lồng ghép */}
                          {editState?.custom_audio_path ? (
                            <div className="group rounded-lg bg-[#181c29] border border-emerald-500/35 p-1.5 space-y-1">
                              <div className="flex items-center justify-between text-[11px] px-0.5 text-slate-300">
                                <span className="flex items-center gap-1 font-semibold text-emerald-300 truncate tabular-nums">
                                  <Volume2 className="w-3 h-3 text-emerald-400 shrink-0" />
                                  <span className="truncate">{editState.custom_audio_name || 'Audio ngoài'}</span>
                                  <span className="text-emerald-400 font-normal shrink-0">({caTrimDur.toFixed(1)}s{caOffset > 0 ? ` @ +${caOffset.toFixed(1)}s` : ''})</span>
                                </span>
                                <div className="flex items-center gap-2 shrink-0">
                                  {(caTrimStart > 0 || (editState?.custom_audio_trim_dur > 0 && editState.custom_audio_trim_dur < caRawDur) || caOffset !== 0) && (
                                    <button
                                      type="button"
                                      onClick={() => patchEdit({ custom_audio_trim_start: 0, custom_audio_trim_dur: caRawDur, custom_audio_offset: 0 })}
                                      className="text-amber-300 hover:text-amber-200 underline text-[11px]"
                                      title="Khôi phục âm thanh gốc"
                                    >
                                      ↺
                                    </button>
                                  )}
                                  <button type="button" onClick={() => audioFileInputRef.current?.click()} className="text-slate-300 hover:text-white text-[11px]">Đổi</button>
                                  <button type="button" onClick={() => patchEdit({ custom_audio_path: '', custom_audio_name: '', custom_audio_url: '', custom_audio_dur: 0, orig_volume: 100 })} className="text-red-400 hover:text-red-300 text-[11px]">Xóa</button>
                                </div>
                              </div>

                              <div
                                className="relative h-7 bg-[#090b10] rounded-md border border-emerald-500/30 overflow-hidden cursor-pointer"
                                onClick={(e) => {
                                  const rect = e.currentTarget.getBoundingClientRect();
                                  const clickX = e.clientX - rect.left;
                                  const newT = Math.max(0, Math.min(masterTimelineDur, (clickX / rect.width) * timelineScaleDur));
                                  setCurrentTime(newT);
                                  if (videoRef.current) videoRef.current.currentTime = Math.min(newT, effectiveVideoDur);
                                }}
                              >
                                <div
                                  className="absolute top-0 bottom-0 rounded flex items-center bg-emerald-600/85 border border-emerald-400/60"
                                  style={{
                                    left: `${(Math.max(0, caOffset) / timelineScaleDur) * 100}%`,
                                    width: `${Math.max(2, (caTrimDur / timelineScaleDur) * 100)}%`,
                                  }}
                                >
                                  <div
                                    onPointerDown={(e) => {
                                      e.stopPropagation();
                                      e.preventDefault();
                                      const startX = e.clientX;
                                      const fullDur = caRawDur || 30;
                                      const initialTrimStart = editState?.custom_audio_trim_start || 0;
                                      const initialTrimDur = (editState?.custom_audio_trim_dur > 0)
                                        ? editState.custom_audio_trim_dur
                                        : (fullDur - initialTrimStart);
                                      const initialOffset = editState?.custom_audio_offset || 0;
                                      const trackContainer = e.currentTarget.parentElement?.parentElement;
                                      const trackWidth = trackContainer ? trackContainer.getBoundingClientRect().width : 280;
                                      const scaleDur = timelineScaleDur;

                                      const onMove = (me) => {
                                        const deltaPx = me.clientX - startX;
                                        const deltaSec = (deltaPx / trackWidth) * scaleDur;
                                        let newTrimStart = Math.max(0, Math.min(fullDur - 0.5, initialTrimStart + deltaSec));
                                        let actualDelta = newTrimStart - initialTrimStart;
                                        let newTrimDur = Math.max(0.5, initialTrimDur - actualDelta);
                                        let newOffset = initialOffset + actualDelta;

                                        patchEdit({
                                          custom_audio_trim_start: parseFloat(newTrimStart.toFixed(2)),
                                          custom_audio_trim_dur: parseFloat(newTrimDur.toFixed(2)),
                                          custom_audio_offset: parseFloat(newOffset.toFixed(2)),
                                        });
                                      };
                                      const onUp = () => {
                                        window.removeEventListener('pointermove', onMove);
                                        window.removeEventListener('pointerup', onUp);
                                      };
                                      window.addEventListener('pointermove', onMove);
                                      window.addEventListener('pointerup', onUp);
                                    }}
                                    className="w-3 h-full bg-white/25 hover:bg-white/50 active:bg-white rounded-l flex items-center justify-center cursor-ew-resize select-none shrink-0 transition-colors"
                                    title="Kéo sang phải để cắt bỏ đoạn đầu của audio"
                                  >
                                    <div className="w-0.5 h-3 bg-white/90 rounded-full" />
                                  </div>

                                  <div
                                    onPointerDown={(e) => {
                                      e.stopPropagation();
                                      e.preventDefault();
                                      const startX = e.clientX;
                                      const initialOffset = editState?.custom_audio_offset || 0;
                                      const trackContainer = e.currentTarget.parentElement?.parentElement;
                                      const trackWidth = trackContainer ? trackContainer.getBoundingClientRect().width : 280;
                                      const scaleDur = timelineScaleDur;

                                      const onMove = (me) => {
                                        const deltaPx = me.clientX - startX;
                                        const deltaSec = (deltaPx / trackWidth) * scaleDur;
                                        let newOffset = Math.max(-10, Math.min(scaleDur + 10, initialOffset + deltaSec));
                                        patchEdit({
                                          custom_audio_offset: parseFloat(newOffset.toFixed(2)),
                                        });
                                      };
                                      const onUp = () => {
                                        window.removeEventListener('pointermove', onMove);
                                        window.removeEventListener('pointerup', onUp);
                                      };
                                      window.addEventListener('pointermove', onMove);
                                      window.addEventListener('pointerup', onUp);
                                    }}
                                    className="flex-1 h-full px-1.5 flex items-center justify-between text-[11px] font-semibold text-white cursor-grab active:cursor-grabbing select-none overflow-hidden"
                                    title="Giữ chuột kéo trượt trái / phải để dịch chuyển vị trí phát audio"
                                  >
                                    <span className="truncate flex items-center gap-1">
                                      🎵 {editState.custom_audio_name || 'Audio'}
                                    </span>
                                    <span className="shrink-0 opacity-90 font-mono text-[11px] tabular-nums">
                                      {caOffset > 0 ? `+${caOffset.toFixed(1)}s` : `${caOffset.toFixed(1)}s`}
                                    </span>
                                  </div>

                                  <div
                                    onPointerDown={(e) => {
                                      e.stopPropagation();
                                      e.preventDefault();
                                      const startX = e.clientX;
                                      const fullDur = caRawDur || 30;
                                      const currentTrimStart = editState?.custom_audio_trim_start || 0;
                                      const initialTrimDur = (editState?.custom_audio_trim_dur > 0)
                                        ? editState.custom_audio_trim_dur
                                        : (fullDur - currentTrimStart);
                                      const maxAllowedDur = fullDur - currentTrimStart;
                                      const trackContainer = e.currentTarget.parentElement?.parentElement;
                                      const trackWidth = trackContainer ? trackContainer.getBoundingClientRect().width : 280;
                                      const scaleDur = timelineScaleDur;

                                      const onMove = (me) => {
                                        const deltaPx = me.clientX - startX;
                                        const deltaSec = (deltaPx / trackWidth) * scaleDur;
                                        let newTrimDur = Math.max(0.5, Math.min(maxAllowedDur, initialTrimDur + deltaSec));
                                        patchEdit({
                                          custom_audio_trim_dur: parseFloat(newTrimDur.toFixed(2)),
                                        });
                                      };
                                      const onUp = () => {
                                        window.removeEventListener('pointermove', onMove);
                                        window.removeEventListener('pointerup', onUp);
                                      };
                                      window.addEventListener('pointermove', onMove);
                                      window.addEventListener('pointerup', onUp);
                                    }}
                                    className="w-3 h-full bg-white/25 hover:bg-white/50 active:bg-white rounded-r flex items-center justify-center cursor-ew-resize select-none shrink-0 transition-colors"
                                    title="Kéo sang trái để thu gọn đuôi audio"
                                  >
                                    <div className="w-0.5 h-3 bg-white/90 rounded-full" />
                                  </div>
                                </div>
                              </div>
                            </div>
                          ) : (
                            <button
                              type="button"
                              onClick={() => audioFileInputRef.current?.click()}
                              className="w-full py-2 px-2.5 rounded-lg border border-dashed border-emerald-500/40 bg-emerald-500/10 hover:bg-emerald-500/20 hover:border-emerald-400 transition-colors flex items-center justify-center gap-1.5 text-[11px] text-emerald-300 font-medium"
                            >
                              <Plus className="w-3.5 h-3.5" />
                              <span>Thêm Track Âm thanh ngoài</span>
                            </button>
                          )}

                          {/* Track 3+: Overlays */}
                          {editState?.overlays?.length > 0 && (
                            <div className="space-y-1.5 pt-1.5 border-t border-[#252b3d]">
                              {editState.overlays.map((ovl, idx) => {
                                const st = Math.max(0, Math.min(timelineScaleDur, ovl.start_time || 0));
                                const et = (ovl.end_time && ovl.end_time > 0) ? Math.min(timelineScaleDur, ovl.end_time) : timelineScaleDur;
                                const leftPct = (st / timelineScaleDur) * 100;
                                const widthPct = Math.max(4, ((et - st) / timelineScaleDur) * 100);
                                const isSel = selOverlayIdx === idx;
                                const isVisible = (st <= 0 && (!ovl.end_time || ovl.end_time <= 0)) || (currentTime >= st && (ovl.end_time > 0 ? currentTime <= ovl.end_time : true));

                                return (
                                  <div
                                    key={ovl.id || idx}
                                    onClick={() => selectAndFocusLayer('overlay', idx)}
                                    className={`group flex items-center gap-1.5 p-1 rounded-lg border transition-colors cursor-pointer ${
                                      isSel
                                        ? 'bg-pink-500/15 border-pink-500/70'
                                        : 'bg-[#181c29] border-[#252b3d] hover:border-slate-500'
                                    }`}
                                  >
                                    <div className="w-5 h-5 rounded bg-black flex items-center justify-center overflow-hidden shrink-0 border border-[#252b3d]">
                                      {ovl.type !== 'video' ? (
                                        <img src={toAssetUrl(ovl.remove_bg && ovl.remove_bg_url ? ovl.remove_bg_url : ovl.url)} alt="" className="w-full h-full object-contain" />
                                      ) : (
                                        <Film className="w-3 h-3 text-pink-400" />
                                      )}
                                    </div>
                                    <div className="flex-1 relative h-5 bg-[#090b10] rounded overflow-hidden border border-[#252b3d]">
                                      <div
                                        className={`absolute top-0 bottom-0 rounded-sm transition-colors flex items-center justify-between px-1.5 text-[11px] font-semibold text-white tabular-nums ${
                                          isSel
                                            ? 'bg-pink-600'
                                            : isVisible
                                              ? 'bg-pink-600/70'
                                              : 'bg-slate-700/60'
                                        }`}
                                        style={{ left: `${leftPct}%`, width: `${widthPct}%` }}
                                      >
                                        <span className="truncate">{ovl.name || `Layer #${idx + 1}`}</span>
                                        <span className="shrink-0 opacity-90">{st.toFixed(0)}s–{et.toFixed(0)}s</span>
                                      </div>
                                    </div>
                                    <span
                                      className={`w-2 h-2 rounded-full shrink-0 ${isVisible ? 'bg-emerald-400' : 'bg-slate-600'}`}
                                      title={isVisible ? 'Đang hiển thị' : 'Đang ẩn tại thời điểm này'}
                                    />
                                  </div>
                                );
                              })}
                            </div>
                          )}
                        </div>
                      </div>
                    )}
                  </>
                );
              })()}
            </>}
        </div>
      );

      // ── 1. Left Column: Media Queue & Batch Manager ──
      return (
        <div className="flex flex-1 min-h-0 overflow-hidden">
          <QueueSidebar
            batches={batches}
            activeBatchId={activeBatchId}
            batchNameInput={batchNameInput}
            setBatchNameInput={setBatchNameInput}
            isEditingBatchName={isEditingBatchName}
            setIsEditingBatchName={setIsEditingBatchName}
            editQueue={editQueue}
            selEditIdx={selEditIdx}
            setSelEditIdx={setSelEditIdx}
            selEditIdxs={selEditIdxs}
            setSelEditIdxs={setSelEditIdxs}
            lastSelEditIdxRef={lastSelEditIdxRef}
            editState={editState}
            config={config}
            updateCfg={updateCfg}
            titlePrompt={titlePrompt}
            setTitlePrompt={setTitlePrompt}
            savedPresets={savedPresets}
            showQueuePromptDrawer={showQueuePromptDrawer}
            setShowQueuePromptDrawer={setShowQueuePromptDrawer}
            redownloadingMap={redownloadingMap}
            isRedownloadingAll={isRedownloadingAll}
            regenningIdx={regenningIdx}
            isExporting={isExporting}
            exportProg={exportProg}
            handleDropTab2={handleDropTab2}
            createNewBatch={createNewBatch}
            switchBatch={switchBatch}
            deleteBatch={deleteBatch}
            saveBatchName={saveBatchName}
            openOutput={openOutput}
            pickBatchOutputFolder={pickBatchOutputFolder}
            onPickEditFiles={handlePickEditFiles}
            onClearQueue={handleClearQueue}
            applyTitlePrompt={applyTitlePrompt}
            onResetTitlePrompt={handleResetTitlePrompt}
            loadPromptPreset={loadPromptPreset}
            retryAllFailedTitles={retryAllFailedTitles}
            redownloadAllFailedClips={redownloadAllFailedClips}
            handleRedownloadClip={handleRedownloadClip}
            regenTitle={regenTitle}
            removeEditClip={removeEditClip}
            startExport={startExport}
            startExportAllBatches={startExportAllBatches}
            resetExportedStatus={resetExportedStatus}
            onOpenSupportModal={handleOpenSupportModal}
          />
          {renderCenterCanvas()}
          <InspectorSidebar
            inspectorTab={inspectorTab}
            setInspectorTab={setInspectorTab}
            selEditIdx={selEditIdx}
            selEditIdxs={selEditIdxs}
            currentEditItem={currentEditItem}
            editState={editState}
            editQueue={editQueue}
            setEditQueue={setEditQueue}
            config={config}
            updateCfg={updateCfg}
            selectedLayer={selectedLayer}
            selectAndFocusLayer={selectAndFocusLayer}
            syncAllState={syncAllState}
            regenTitle={regenTitle}
            regenningIdx={regenningIdx}
            updateClipTitle={updateClipTitle}
            patchEdit={patchEdit}
            selCustomTextIdx={selCustomTextIdx}
            setSelCustomTextIdx={setSelCustomTextIdx}
            updateCustomTexts={updateCustomTexts}
            setFbMockupEnabled={setFbMockupEnabled}
            inspectorTime={inspectorTime}
            currentTimeRef={currentTimeRef}
            setCurrentTime={setCurrentTime}
            duration={duration}
            videoRef={videoRef}
            handleTranscribeSub={handleTranscribeSub}
            transcribingSub={transcribingSub}
            isCroppingVideo={isCroppingVideo}
            setIsCroppingVideo={setIsCroppingVideo}
            overlayFileInputRef={overlayFileInputRef}
            handleOverlayUpload={handleOverlayUpload}
            selOverlayIdx={selOverlayIdx}
            setSelOverlayIdx={setSelOverlayIdx}
            isRemovingBg={isRemovingBg}
            handleRemoveBg={handleRemoveBg}
            boxMode={boxMode}
            setBoxMode={setBoxMode}
            drawMode={drawMode}
            setDrawMode={setDrawMode}
            detectingLogo={detectingLogo}
            setDetectingLogo={setDetectingLogo}
            detectingSubTracks={detectingSubTracks}
            setDetectingSubTracks={setDetectingSubTracks}
            ocrInfo={ocrInfo}
            setOcrInfo={setOcrInfo}
            bulkSubJob={bulkSubJob}
            setBulkSubJob={setBulkSubJob}
            bulkSubPollRef={bulkSubPollRef}
            selBlurBoxIdx={selBlurBoxIdx}
            setSelBlurBoxIdx={setSelBlurBoxIdx}
            inpaintJob={inpaintJob}
            setInpaintJob={setInpaintJob}
            audioFileInputRef={audioFileInputRef}
            handleAudioUpload={handleAudioUpload}
            editPresetName={editPresetName}
            setEditPresetName={setEditPresetName}
            saveEditPreset={saveEditPreset}
            editPresets={editPresets}
            loadEditPreset={loadEditPreset}
            delEditPreset={delEditPreset}
            openOutput={openOutput}
            pickFolder={pickFolder}
            encoders={encoders}
            ytCodePrefix={ytCodePrefix}
            handleUpdatePrefix={handleUpdatePrefix}
            onSwitchNamingMode={handleSwitchNamingMode}
            titlePrompt={titlePrompt}
            setTitlePrompt={setTitlePrompt}
            defaultPromptHint={DEFAULT_PROMPT_HINT}
            applyTitlePrompt={applyTitlePrompt}
            onResetTitlePrompt={handleResetTitlePrompt}
            savePresetName={savePresetName}
            setSavePresetName={setSavePresetName}
            savePromptPreset={savePromptPreset}
            savedPresets={savedPresets}
            loadPromptPreset={loadPromptPreset}
            deletePromptPreset={deletePromptPreset}
            openConfirm={openConfirm}
            notify={notify}
          />
        </div>
      );
    };

  // ── Main render ──
return (
    <div className="flex flex-col h-screen w-screen bg-[#090b10] text-slate-100 overflow-hidden"
      style={{ fontFamily: 'Inter, system-ui, sans-serif' }}>

      {/* ── Header ── */}
      <header className="shrink-0 h-[52px] border-b border-[#252b3d] bg-[#0e1017] px-4 flex items-center justify-between gap-3">
        <div className="flex items-center gap-2.5 min-w-0">
          <div className="w-8 h-8 rounded-lg bg-indigo-500/15 border border-indigo-500/30 flex items-center justify-center shrink-0">
            <Film className="w-4 h-4 text-indigo-400" />
          </div>
          <div className="flex items-baseline gap-2 min-w-0">
            <span className="text-sm font-bold text-slate-100 tracking-tight truncate">OpenCut Bodycam Studio</span>
            <span className="text-[11px] text-slate-400 font-mono tabular-nums shrink-0">v{updateStatus?.local_version || '2.14.1'}</span>
          </div>
          <button
            type="button"
            onClick={() => setShowSupportModal(true)}
            className="hidden xl:flex items-center gap-1.5 px-2.5 py-1 rounded-full bg-sky-500/10 hover:bg-sky-500/20 border border-sky-500/30 text-sky-300 text-[11px] font-medium transition-colors cursor-pointer shrink-0"
            title="Bản quyền Nguyễn Phú Hưng — Bấm để xem mã QR & Liên hệ hỗ trợ Zalo 0372859185"
          >
            <span className="w-1.5 h-1.5 rounded-full bg-sky-400" />
            <span>© Nguyễn Phú Hưng</span>
            <span className="text-slate-500">•</span>
            <span className="text-sky-200 font-semibold tabular-nums">Zalo: 0372859185</span>
          </button>
          {updateStatus?.has_update && (
            <button
              type="button"
              onClick={() => handleApplyUpdateInApp(false)}
              disabled={updating}
              className="px-2.5 py-1 rounded-full bg-amber-500/15 border border-amber-500/35 text-amber-300 text-[11px] font-semibold flex items-center gap-1 hover:border-amber-400 transition-colors shrink-0"
              title={updateStatus.changelog || 'Bấm để cập nhật bản mới ngay'}
            >
              <span>Có bản v{updateStatus.remote_version}</span>
              {updating ? <RefreshCw className="w-3 h-3 animate-spin" /> : <span className="underline">Cập nhật</span>}
            </button>
          )}
        </div>

        {/* ── Tabs ── */}
        <div className="flex bg-[#12151f] border border-[#252b3d] rounded-xl p-1 gap-1 shrink-0">
          <button
            type="button"
            data-testid="tab-analyze"
            onClick={() => setTab('analyze')}
            className={`px-3.5 py-1.5 rounded-lg text-xs font-semibold transition-colors whitespace-nowrap ${
              tab === 'analyze'
                ? 'bg-indigo-600 text-white shadow-sm shadow-indigo-950/50'
                : 'text-slate-400 hover:text-slate-200 hover:bg-[#181c29]'
            }`}
          >
            Phân tích &amp; Chọn cảnh
          </button>
          <button
            type="button"
            data-testid="tab-edit"
            onClick={() => setTab('edit')}
            className={`px-3.5 py-1.5 rounded-lg text-xs font-semibold transition-colors flex items-center gap-2 whitespace-nowrap ${
              tab === 'edit'
                ? 'bg-indigo-600 text-white shadow-sm shadow-indigo-950/50'
                : 'text-slate-400 hover:text-slate-200 hover:bg-[#181c29]'
            }`}
          >
            <span>Chỉnh sửa &amp; Xuất</span>
            {editQueue.length > 0 && (
              <span className={`min-w-[20px] h-5 px-1.5 rounded-full text-[11px] flex items-center justify-center font-bold tabular-nums ${
                tab === 'edit' ? 'bg-white/20 text-white' : 'bg-emerald-500/20 text-emerald-300 border border-emerald-500/35'
              }`}>
                {editQueue.length}
              </span>
            )}
          </button>
        </div>

        {/* ── Right Toolbar: YouTube & Actions ── */}
        <div className="flex items-center gap-2 shrink-0">
          <button
            type="button"
            onClick={() => { setShowYtModal(true); setYtBatchTab('single'); }}
            className="studio-btn-ghost px-2.5 py-1.5 rounded-lg text-xs font-medium flex items-center gap-1.5"
            title="Nhập link YouTube và để Gemini soi hình ảnh tìm highlight"
          >
            <Youtube className="w-3.5 h-3.5 text-red-400" />
            <span>YouTube AI</span>
          </button>

          <button
            type="button"
            onClick={() => { setShowYtModal(true); setYtBatchTab('history'); }}
            className="studio-btn-ghost px-2.5 py-1.5 rounded-lg text-xs font-medium flex items-center gap-1.5"
            title="Tra cứu mã video (COP0710_01) để lấy lại link YouTube gốc khi clip nổ"
          >
            <Search className="w-3.5 h-3.5 text-indigo-400" />
            <span className="hidden lg:inline">Tra cứu mã</span>
          </button>

          {ytCookiesStatus.has_cookies ? (
            <div className="hidden md:flex items-center gap-1.5 px-2.5 py-1.5 bg-[#12151f] border border-[#252b3d] rounded-lg text-xs text-slate-300">
              <span className="w-2 h-2 rounded-full bg-emerald-400 shrink-0" />
              <span>Cookie</span>
              <button
                type="button"
                onClick={handleQuickPasteCookiesFromClipboard}
                className="text-[11px] text-indigo-400 hover:text-indigo-300 underline ml-0.5 font-medium"
                title="Dán đè Cookie mới trực tiếp từ Clipboard"
              >
                Dán mới
              </button>
            </div>
          ) : (
            <button
              type="button"
              onClick={handleQuickPasteCookiesFromClipboard}
              className="studio-btn-ghost px-2.5 py-1.5 border-amber-500/40 text-amber-300 hover:text-amber-200 rounded-lg text-xs font-medium flex items-center gap-1"
              title="Dán nhanh Cookie từ Clipboard (1-Click) để chống bot YouTube"
            >
              <span>Dán Cookie</span>
            </button>
          )}

          {tab === 'analyze' && (
            isAnalyzing ? (
              <button
                type="button"
                onClick={stopAnalysis}
                className="studio-btn-danger px-3 py-1.5 rounded-lg text-xs flex items-center gap-1.5"
              >
                <Square className="w-3 h-3" />
                <span>Dừng phân tích</span>
              </button>
            ) : (
              <>
                <div className="flex items-center gap-0.5 bg-[#12151f] border border-[#252b3d] rounded-lg p-0.5">
                  <button
                    type="button"
                    onClick={() => { setAnalysisMode('short'); localStorage.setItem('analysisMode', 'short'); }}
                    className={`px-2.5 py-1 rounded-md text-[11px] font-semibold transition-colors ${
                      analysisMode === 'short'
                        ? 'bg-indigo-600 text-white'
                        : 'text-slate-400 hover:text-slate-200'
                    }`}
                    title="Tìm khoảnh khắc ngắn ~16s"
                  >
                    Ngắn
                  </button>
                  <button
                    type="button"
                    onClick={() => { setAnalysisMode('story'); localStorage.setItem('analysisMode', 'story'); }}
                    className={`px-2.5 py-1 rounded-md text-[11px] font-semibold transition-colors ${
                      analysisMode === 'story'
                        ? 'bg-emerald-600 text-white'
                        : 'text-slate-400 hover:text-slate-200'
                    }`}
                    title="Tìm cảnh trọn vẹn 1m30s–2m (90–120s)"
                  >
                    Câu chuyện
                  </button>
                  <button
                    type="button"
                    onClick={() => { setAnalysisMode('long'); localStorage.setItem('analysisMode', 'long'); }}
                    className={`px-2.5 py-1 rounded-md text-[11px] font-semibold transition-colors ${
                      analysisMode === 'long'
                        ? 'bg-amber-600 text-white'
                        : 'text-slate-400 hover:text-slate-200'
                    }`}
                    title="Tìm cảnh trọn vẹn 3–5 phút (180–300s)"
                  >
                    Dài 3–5p
                  </button>
                </div>
                <SendTitleToggle config={config} updateCfg={updateCfg} />
                <button
                  type="button"
                  onClick={startAnalysis}
                  disabled={videos.length === 0}
                  className="studio-btn-primary px-3.5 py-1.5 rounded-lg text-xs flex items-center gap-1.5 whitespace-nowrap"
                >
                  <Sparkles className="w-3.5 h-3.5" />
                  <span>{analysisMode === 'story' ? 'Phân tích câu chuyện' : analysisMode === 'long' ? 'Phân tích 3–5 phút' : 'Phân tích tất cả'}</span>
                </button>
              </>
            )
          )}

          {videos.some(v => v.status === 'error') && (
            <button
              type="button"
              onClick={retryErrors}
              className="px-3 py-1.5 rounded-lg bg-amber-600/20 hover:bg-amber-600/35 border border-amber-500/40 text-amber-200 text-xs font-semibold flex items-center gap-1.5 transition-colors"
            >
              <RefreshCw className="w-3.5 h-3.5" />
              <span>Thử lại lỗi</span>
            </button>
          )}

          <button
            type="button"
            onClick={() => {
              const bFolder = tab === 'edit' ? (batches.find(b => b.id === activeBatchId)?.output_folder || null) : null;
              openOutput(bFolder);
            }}
            className="studio-btn-ghost p-2 rounded-lg"
            title="Mở thư mục xuất"
          >
            <FolderOpen className="w-4 h-4 text-amber-400" />
          </button>

          {tab === 'analyze' && (
            <button
              type="button"
              data-testid="btn-toggle-log"
              onClick={() => setShowLog(p => !p)}
              className={`relative p-2 rounded-lg border transition-colors ${
                showLog
                  ? 'bg-indigo-600/20 border-indigo-500/40 text-indigo-300'
                  : 'bg-[#181c29] border-[#252b3d] text-slate-400 hover:text-white'
              }`}
              title="Nhật ký hoạt động"
            >
              <Terminal className="w-4 h-4" />
              {errLogs > 0 && (
                <span className="absolute -top-1 -right-1 min-w-[16px] h-4 px-1 rounded-full bg-red-600 text-[11px] leading-none text-white flex items-center justify-center font-bold tabular-nums">
                  {errLogs > 9 ? '9+' : errLogs}
                </span>
              )}
            </button>
          )}
        </div>
      </header>

      {/* ── Bulk cut/download progress + cancel banner ── */}
      {isBulkCutting && (
        <div className="shrink-0 bg-[#12151f] border-b border-emerald-500/30 px-4 py-2 flex flex-col gap-1.5">
          <div className="flex items-center gap-2.5 text-xs text-slate-200">
            <RefreshCw className="w-3.5 h-3.5 animate-spin shrink-0 text-emerald-400" />
            <span className="flex-1 truncate">
              {bulkCutProg.current || 'Đang cắt và chuyển các cảnh sang Tab 2…'}
            </span>
            <span className="text-emerald-300 font-semibold shrink-0 tabular-nums">
              {bulkDone}/{bulkTotal} ({bulkPct}%)
            </span>
            <button
              type="button"
              onClick={stopBulkCut}
              disabled={isBulkStopping}
              title="Dừng tải/cắt các cảnh còn lại"
              className="studio-btn-danger flex items-center gap-1.5 px-3 py-1 rounded-lg text-xs shrink-0"
            >
              <Square className="w-3 h-3" />
              <span>{isBulkStopping ? 'Đang dừng…' : 'Dừng tải'}</span>
            </button>
          </div>
          <div className="w-full h-1.5 bg-[#181c29] rounded-full overflow-hidden">
            <div
              className="h-full bg-emerald-500 rounded-full transition-[width] duration-300"
              style={{ width: `${bulkPct}%` }}
            />
          </div>
        </div>
      )}

      {/* ── Export progress + cancel button ── */}
      {isExporting && (
        <div className="shrink-0 bg-[#12151f] border-b border-indigo-500/30 px-4 py-2 flex flex-col gap-1.5">
          <div className="flex items-center gap-2.5 text-xs text-slate-200">
            <RefreshCw className="w-3.5 h-3.5 animate-spin shrink-0 text-indigo-400" />
            <span className="flex-1 truncate">
              {exportProg.clip_name
                ? `Đang xuất: ${exportProg.clip_name}`
                : (exportProg.current || 'Đang xử lý video…')}
            </span>
            <span className="text-slate-300 font-semibold shrink-0 tabular-nums">
              {exportProg.completed}/{exportProg.total}
            </span>
            <button
              type="button"
              onClick={stopExport}
              title="Dừng xuất video"
              className="studio-btn-danger flex items-center gap-1.5 px-3 py-1 rounded-lg text-xs shrink-0"
            >
              <Square className="w-3 h-3" />
              <span>Dừng xuất</span>
            </button>
          </div>
          <div className="w-full h-1.5 bg-[#181c29] rounded-full overflow-hidden">
            <div
              className="h-full bg-indigo-500 rounded-full transition-[width] duration-300"
              style={{ width: `${Math.round((exportProg.clip_pct ?? 0) * 100)}%` }}
            />
          </div>
          <div className="text-[11px] text-slate-400 text-right tabular-nums">
            {exportProg.clip_pct > 0
              ? `${Math.round((exportProg.clip_pct ?? 0) * 100)}% clip hiện tại`
              : exportProg.current || ''}
          </div>
        </div>
      )}

      {/* ── Failed exports panel ── */}
      {exportProg.status === 'done' && (exportProg.failed_items || []).length > 0 && (
        <div className="shrink-0 bg-red-950/35 border-b border-red-500/30 px-4 py-2">
          <div className="flex items-center justify-between mb-1.5">
            <span className="text-xs font-semibold text-red-300 flex items-center gap-1.5 tabular-nums">
              <span className="text-red-400">⚠</span>
              {exportProg.failed_items.length} clip xuất bị lỗi
            </span>
            <button
              type="button"
              onClick={async () => {
                try {
                  const r = await fetch(`${API}/export/retry_failed`, {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({ items: [], threads: 2, crf: 20, preset: 'fast', encoder: 'libx264', resolution: '1080x1920' }),
                  });
                  if (!r.ok) { const e = await r.json(); notify(e.detail || 'Thử lại xuất thất bại', 'error'); }
                  else notify('🔄 Đang thử lại các clip xuất bị lỗi…', 'info');
                } catch(e) { notify('Lỗi kết nối: ' + e.message, 'error'); }
              }}
              className="flex items-center gap-1.5 px-3 py-1 rounded-lg bg-amber-600/80 hover:bg-amber-500 text-white text-xs font-semibold transition-colors"
            >
              <RefreshCw className="w-3 h-3" />
              <span>Thử lại clip lỗi</span>
            </button>
          </div>
          <div className="space-y-1 max-h-24 overflow-y-auto pr-1">
            {(exportProg.failed_items || []).map((f, i) => (
              <div key={i} className="flex items-start gap-2 bg-[#181c29] border border-red-500/25 rounded-lg px-2.5 py-1.5">
                <span className="text-red-400 text-xs mt-0.5 shrink-0">✕</span>
                <div className="min-w-0">
                  <p className="text-xs text-red-200 font-mono truncate">{f.clip_path?.split(/[\/\\]/).pop()}</p>
                  <p className="text-[11px] text-red-300/80 truncate" title={f.error}>{f.error}</p>
                </div>
              </div>
            ))}
          </div>
        </div>
      )}

      {tab === 'analyze' ? (
        <AnalyzeTab
          config={config}
          updateCfg={updateCfg}
          setConfig={setConfig}
          showKeys={showKeys}
          setShowKeys={setShowKeys}
          videos={videos}
          selVideo={selVideo}
          setSelVideo={setSelVideo}
          selCand={selCand}
          setSelCand={setSelCand}
          selTitle={selTitle}
          setSelTitle={setSelTitle}
          lastCutPath={lastCutPath}
          setLastCutPath={setLastCutPath}
          trimStart={trimStart}
          setTrimStart={setTrimStart}
          trimEnd={trimEnd}
          setTrimEnd={setTrimEnd}
          analysisMode={analysisMode}
          clipDuration={clipDuration}
          setClipDuration={setClipDuration}
          minScoreFilter={minScoreFilter}
          setMinScoreFilter={setMinScoreFilter}
          cutBusy={cutBusy}
          isBulkCutting={isBulkCutting}
          isBulkStopping={isBulkStopping}
          bulkDone={bulkDone}
          bulkTotal={bulkTotal}
          bulkPct={bulkPct}
          bulkCutProg={bulkCutProg}
          totalAllCandidates={totalAllCandidates}
          cand={cand}
          titles5={titles5}
          logs={logs}
          setLogs={setLogs}
          showLog={showLog}
          errLogs={errLogs}
          openPrompt={openPrompt}
          notify={notify}
          onOpenYtBatchModal={handleOpenYtBatchModal}
          addFiles={addFiles}
          clearAll={clearAll}
          removeVideo={removeVideo}
          reanalyzeVideo={reanalyzeVideo}
          handleDropTab1={handleDropTab1}
          openRawCuts={openRawCuts}
          openOutput={openOutput}
          pickFolder={pickFolder}
          onOpenSupportModal={handleOpenSupportModal}
          stopBulkCut={stopBulkCut}
          cutClip={cutClip}
          sendToEdit={sendToEdit}
          sendAllCandidatesToEdit={sendAllCandidatesToEdit}
          sendAllVideosCandidatesToEdit={sendAllVideosCandidatesToEdit}
          retryErrors={retryErrors}
        />
      ) : EditTab()}

      {/* ── YouTube Direct Visual Analysis & Segment Download Modal ── */}
      {renderYouTubeModal()}

      <SupportModal
        open={showSupportModal}
        onClose={handleCloseSupportModal}
        localVersion={updateStatus?.local_version}
        copiedZaloPhone={copiedZaloPhone}
        onCopyZaloPhone={handleCopyZaloPhone}
      />

      <ForceUpdateModal
        updateStatus={updateStatus}
        updating={updating}
        onApplyUpdate={handleApplyUpdateInApp}
      />

      <ToastContainer toasts={toasts} onDismiss={dismissToast} />
      <StudioDialog dialog={dialogState} onConfirm={handleDialogConfirm} onCancel={handleDialogCancel} />
    </div>
  );
}
