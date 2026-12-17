import React, { useState, useEffect } from 'react';
import { ChevronDown } from 'lucide-react';

export const Section = ({ title, icon, children, defaultOpen = false, id, active = false }) => {
  const [open, setOpen] = useState(defaultOpen);
  useEffect(() => {
    if (active) setOpen(true);
  }, [active]);

  return (
    <div id={id} className={`border rounded-xl overflow-hidden transition-[border-color,box-shadow] duration-150 scroll-mt-2 ${active ? 'border-indigo-500/70 ring-1 ring-indigo-500/35 shadow-lg' : 'border-[#252b3d]'}`}>
      <button type="button" onClick={() => setOpen(p => !p)}
        className={`w-full flex items-center justify-between px-3.5 py-2.5 transition-colors duration-150 ${active ? 'bg-indigo-950/45 hover:bg-indigo-900/45 text-white' : 'bg-[#181c29] hover:bg-[#1f2435] text-slate-100'}`}>
        <span className="flex items-center gap-2 text-[13px] font-semibold">{icon}{title}</span>
        <ChevronDown className={`w-4 h-4 text-slate-400 transition-transform duration-150 ${open ? '' : '-rotate-90'}`} />
      </button>
      {open && <div className="px-3.5 py-3 bg-[#12151f] space-y-3 border-t border-[#252b3d]">{children}</div>}
    </div>
  );
};
export default Section;
