import React from 'react';

export const Toggle = ({ label, value, onChange, icon }) => (
  <label className="flex items-center justify-between cursor-pointer py-1 select-none">
    <span className="flex items-center gap-1.5 text-xs text-slate-300">{icon}{label}</span>
    <div onClick={() => onChange(!value)}
      className={`w-9 h-5 rounded-full relative cursor-pointer transition-colors duration-150 shrink-0 ${value ? 'bg-indigo-600' : 'bg-[#252b3d]'}`}>
      <div className={`absolute top-[3px] w-3.5 h-3.5 rounded-full bg-white shadow transition-transform duration-150 ${value ? 'translate-x-[18px]' : 'translate-x-[3px]'}`} />
    </div>
  </label>
);

export const ColorPicker = ({ label, value, onChange, presets = [] }) => (
  <div className="flex items-center gap-2 py-0.5">
    <span className="text-xs text-slate-300 flex-1">{label}</span>
    <input type="color" value={value} onChange={e => onChange(e.target.value)}
      className="w-7 h-7 rounded-lg cursor-pointer border border-[#343d56] bg-transparent p-0.5" />
    {presets.map(c => (
      <button key={c} type="button" onClick={() => onChange(c)} style={{ backgroundColor: c }}
        className={`w-5 h-5 rounded-full border-2 transition-transform hover:scale-110 ${value === c ? 'border-white scale-110' : 'border-white/20'}`} />
    ))}
  </div>
);

export default Toggle;
