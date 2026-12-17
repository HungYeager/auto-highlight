import React, { useState, useRef } from 'react';

export const Slider = ({ label, value, min, max, step = 1, onChange, unit = '' }) => {
  const isFloat = step < 1;
  const fmt = v => isFloat ? parseFloat(v).toFixed(2) : String(Math.round(v));

  const [editing, setEditing] = useState(false);
  const [draft,   setDraft]   = useState('');
  const inputRef = useRef(null);

  const startEdit = () => {
    setDraft(fmt(value));
    setEditing(true);
    setTimeout(() => inputRef.current?.select(), 0);
  };

  const commit = () => {
    const parsed = isFloat ? parseFloat(draft) : parseInt(draft, 10);
    if (!isNaN(parsed)) {
      const clamped = Math.min(max, Math.max(min, parsed));
      onChange(isFloat ? parseFloat(clamped.toFixed(10)) : clamped);
    }
    setEditing(false);
  };

  const onKeyDown = e => {
    if (e.key === 'Enter')  { e.preventDefault(); commit(); }
    if (e.key === 'Escape') { e.preventDefault(); setEditing(false); }
  };

  return (
    <div>
      <div className="flex justify-between items-center mb-1">
        <span className="text-xs text-slate-300">{label}</span>
        {editing ? (
          <input
            ref={inputRef}
            type="number"
            min={min} max={max} step={step}
            value={draft}
            onChange={e => setDraft(e.target.value)}
            onBlur={commit}
            onKeyDown={onKeyDown}
            className="w-16 text-right text-xs font-mono tabular-nums bg-[#181c29] border border-indigo-500 rounded-md px-1.5 py-0.5 text-indigo-200 outline-none [appearance:textfield] [&::-webkit-outer-spin-button]:appearance-none [&::-webkit-inner-spin-button]:appearance-none"
          />
        ) : (
          <span
            onClick={startEdit}
            title="Click để nhập số trực tiếp"
            className="text-xs text-indigo-300 font-mono tabular-nums cursor-text hover:bg-indigo-900/50 hover:text-indigo-200 rounded-md px-1.5 py-0.5 transition-colors select-none"
          >
            {fmt(value)}{unit}
          </span>
        )}
      </div>
      <input type="range" min={min} max={max} step={step} value={value}
        onChange={e => onChange(isFloat ? parseFloat(e.target.value) : parseInt(e.target.value))}
        className="w-full h-1.5 accent-indigo-500" />
    </div>
  );
};
export default Slider;
