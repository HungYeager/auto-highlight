import React from 'react';
import { Copy, ExternalLink, X } from 'lucide-react';

function SupportModal({
  open,
  onClose,
  localVersion,
  copiedZaloPhone,
  onCopyZaloPhone,
}) {
  if (!open) return null;

  return (
    <div
      className="fixed inset-0 z-[9990] bg-black/80 backdrop-blur-sm flex items-center justify-center p-4"
      onClick={onClose}
    >
      <div
        className="w-full max-w-sm bg-[#12151f] border border-[#252b3d] rounded-2xl shadow-2xl p-5 text-slate-100 space-y-4 relative"
        onClick={(e) => e.stopPropagation()}
      >
        <button
          type="button"
          onClick={onClose}
          className="absolute top-3.5 right-3.5 text-slate-400 hover:text-white bg-[#181c29] hover:bg-[#22283a] border border-[#252b3d] rounded-lg p-1.5 transition-colors"
          title="Đóng"
        >
          <X className="w-4 h-4" />
        </button>

        <div className="text-center space-y-1">
          <span className="inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full bg-indigo-500/15 border border-indigo-500/30 text-indigo-300 text-[11px] font-semibold uppercase tracking-wider">
            OpenCut Bodycam Studio v{localVersion || '2.14.0'}
          </span>
          <h3 className="text-base font-bold text-white pt-1">
            Bản quyền của Nguyễn Phú Hưng
          </h3>
          <p className="text-xs text-slate-400">
            Liên hệ hỗ trợ kỹ thuật &amp; cấp quyền sử dụng qua Zalo
          </p>
        </div>

        <div className="bg-white rounded-2xl p-3.5 mx-auto w-56 shadow-xl flex flex-col items-center">
          <img
            src="/zalo_qr_support.png"
            alt="Mã QR Zalo Nguyễn Phú Hưng - 0372859185"
            className="w-full h-auto rounded-lg object-contain studio-img-frame"
          />
          <span className="text-[11px] font-semibold text-slate-700 mt-1.5">
            Quét mã QR bằng ứng dụng Zalo
          </span>
        </div>

        <div className="bg-[#181c29] border border-[#252b3d] rounded-xl p-3 space-y-2.5">
          <div className="flex items-center justify-between">
            <span className="text-xs text-slate-400">Hỗ trợ qua Zalo:</span>
            <span className="text-sm font-mono font-bold text-sky-400 tracking-wide tabular-nums">
              0372859185
            </span>
          </div>
          <div className="flex gap-2">
            <button
              type="button"
              onClick={onCopyZaloPhone}
              className="studio-btn-secondary flex-1 py-2 rounded-lg text-xs flex items-center justify-center gap-1.5"
            >
              <Copy className="w-3.5 h-3.5 text-sky-400" />
              <span>{copiedZaloPhone ? 'Đã sao chép!' : 'Sao chép SĐT'}</span>
            </button>
            <a
              href="https://zalo.me/0372859185"
              target="_blank"
              rel="noopener noreferrer"
              className="flex-1 py-2 rounded-lg bg-sky-600 hover:bg-sky-500 text-white text-xs font-bold flex items-center justify-center gap-1.5 transition-colors"
            >
              <ExternalLink className="w-3.5 h-3.5" />
              <span>Mở chat Zalo</span>
            </a>
          </div>
        </div>
      </div>
    </div>
  );
}

export default React.memo(SupportModal);

