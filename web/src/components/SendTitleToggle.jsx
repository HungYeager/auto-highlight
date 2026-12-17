import React from 'react';

/** Global switch: carry the AI title into the Edit tab, or send clips with a blank title (suggestions kept). */
export default function SendTitleToggle({ config, updateCfg }) {
  const on = config?.send_title_to_edit !== false;
  return (
    <button
      type="button"
      data-testid="send-title-toggle"
      aria-pressed={on}
      onClick={() => updateCfg({ send_title_to_edit: !on })}
      title={on
        ? 'Đang BẬT: clip sang tab Chỉnh sửa kèm tiêu đề AI. Bấm để tắt.'
        : 'Đang TẮT: clip sang tab Chỉnh sửa để trống tiêu đề (vẫn giữ gợi ý AI). Bấm để bật.'}
      className={`px-2.5 py-1 rounded-lg text-[11px] font-semibold border whitespace-nowrap transition-colors ${
        on
          ? 'bg-sky-600/20 border-sky-500/50 text-sky-200 hover:bg-sky-600/30'
          : 'bg-[#12151f] border-[#252b3d] text-slate-400 hover:text-slate-200'
      }`}
    >
      📝 Kèm tiêu đề: {on ? 'Bật' : 'Tắt'}
    </button>
  );
}
