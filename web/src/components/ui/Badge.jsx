import React from 'react';
import { CheckCircle2, RefreshCw, Sparkles, AlertCircle } from 'lucide-react';

export const Badge = ({ status }) => ({
  done:      <span className="text-[11px] font-medium text-emerald-300 bg-emerald-500/10 border border-emerald-500/25 px-2 py-0.5 rounded-full inline-flex items-center gap-1 whitespace-nowrap"><CheckCircle2 className="w-3 h-3 shrink-0"/>Hoàn tất</span>,
  uploading: <span className="text-[11px] font-medium text-amber-300 bg-amber-500/10 border border-amber-500/25 px-2 py-0.5 rounded-full inline-flex items-center gap-1 whitespace-nowrap animate-pulse"><RefreshCw className="w-3 h-3 shrink-0 animate-spin"/>Đang tải</span>,
  analyzing: <span className="text-[11px] font-medium text-indigo-300 bg-indigo-500/15 border border-indigo-500/30 px-2 py-0.5 rounded-full inline-flex items-center gap-1 whitespace-nowrap animate-pulse"><Sparkles className="w-3 h-3 shrink-0"/>Đang phân tích</span>,
  error:     <span className="text-[11px] font-medium text-red-300 bg-red-500/10 border border-red-500/30 px-2 py-0.5 rounded-full inline-flex items-center gap-1 whitespace-nowrap"><AlertCircle className="w-3 h-3 shrink-0"/>Lỗi</span>,
  queued:    <span className="text-[11px] font-medium text-slate-400 bg-[#181c29] border border-[#252b3d] px-2 py-0.5 rounded-full inline-flex items-center whitespace-nowrap">Chờ xử lý</span>,
}[status] || <span className="text-[11px] font-medium text-slate-400 bg-[#181c29] border border-[#252b3d] px-2 py-0.5 rounded-full whitespace-nowrap">{status}</span>);

export default Badge;
