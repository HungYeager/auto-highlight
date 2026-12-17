import React from 'react';
import { RefreshCw } from 'lucide-react';

function ForceUpdateModal({ updateStatus, updating, onApplyUpdate }) {
  if (!(updateStatus?.has_update && updateStatus?.force_update !== false)) {
    return null;
  }

  return (
    <div className="fixed inset-0 z-[9999] bg-black/90 backdrop-blur-md flex items-center justify-center p-4">
      <div className="w-full max-w-lg bg-[#12151f] border border-amber-500/45 rounded-2xl shadow-2xl p-6 text-slate-100 space-y-4">
        <div className="flex items-center gap-3">
          <div className="w-11 h-11 rounded-xl bg-amber-500/15 border border-amber-500/35 flex items-center justify-center text-xl shrink-0">
            🚀
          </div>
          <div>
            <h2 className="text-base font-bold text-white">Bắt buộc cập nhật phiên bản mới v{updateStatus.remote_version}</h2>
            <p className="text-xs text-amber-300 font-mono mt-0.5 tabular-nums">
              Phiên bản hiện tại: v{updateStatus.local_version} ➔ Bản mới bắt buộc: v{updateStatus.remote_version}
            </p>
          </div>
        </div>

        <div className="bg-[#181c29] border border-[#252b3d] rounded-xl p-3.5 text-xs text-slate-300 space-y-1.5 max-h-56 overflow-y-auto whitespace-pre-line leading-relaxed">
          <p className="text-[11px] font-bold text-indigo-400 uppercase tracking-wider mb-1">Nội dung nâng cấp:</p>
          {updateStatus.changelog || 'Nâng cấp hiệu năng, sửa lỗi và đồng bộ tính năng mới nhất.'}
        </div>

        <p className="text-xs text-slate-400 leading-relaxed">
          Phiên bản cũ <span className="text-slate-200 font-semibold">v{updateStatus.local_version}</span> đã ngừng hoạt động để đảm bảo đồng bộ toàn hệ thống. Hệ thống sẽ tự động tải bản mới và xóa sạch bản cũ trên máy.
        </p>

        <button
          type="button"
          onClick={() => onApplyUpdate(true)}
          disabled={updating}
          className="w-full py-3 rounded-xl bg-amber-500 hover:bg-amber-400 disabled:opacity-50 text-slate-950 font-bold text-xs uppercase tracking-wider flex items-center justify-center gap-2 transition-colors"
        >
          {updating ? (
            <>
              <RefreshCw className="w-4 h-4 animate-spin" />
              <span>Đang kích hoạt trình nâng cấp &amp; xóa bản cũ…</span>
            </>
          ) : (
            <span>Cập nhật ngay lên v{updateStatus.remote_version}</span>
          )}
        </button>
      </div>
    </div>
  );
}

export default React.memo(ForceUpdateModal);

