// Export frames → design canvas (CW×CH, the pixel space every edit coordinate is stored in)
// and the on-screen stage (SW×SH), which is always 0.3× the design canvas. Mirrors app.py FRAMES.
export const FRAMES = { '9:16': [1080, 1920], '16:9': [1920, 1080], '1:1': [1080, 1080], '4:5': [1080, 1350] };
export const STAGE_SCALE = 0.3;

export const frameDims = (frame) => {
  const [CW, CH] = FRAMES[frame] || FRAMES['9:16'];
  return { CW, CH, SW: Math.round(CW * STAGE_SCALE), SH: Math.round(CH * STAGE_SCALE) };
};

// Patch that switches a clip to `frame`, scaling stored positions so nothing falls off the new canvas.
export const remapStateToFrame = (st = {}, frame) => {
  const a = frameDims(st.frame), b = frameDims(frame);
  const kx = b.CW / a.CW, ky = b.CH / a.CH;
  const X = v => Math.round((Number(v) || 0) * kx);
  const Y = v => Math.round((Number(v) || 0) * ky);
  const patch = { frame };
  if (st.text_x != null) patch.text_x = X(st.text_x);
  if (st.text_y != null) patch.text_y = Y(st.text_y);
  if (st.sub_x != null) patch.sub_x = X(st.sub_x);
  if (st.sub_margin_v != null) patch.sub_margin_v = Y(st.sub_margin_v);
  if (st.video_x != null) patch.video_x = X(st.video_x);
  if (st.video_y != null) patch.video_y = Y(st.video_y);
  if (Array.isArray(st.custom_texts)) patch.custom_texts = st.custom_texts.map(t => ({ ...t, x: X(t.x), y: Y(t.y) }));
  if (Array.isArray(st.overlays)) patch.overlays = st.overlays.map(o => ({ ...o, x: X(o.x), y: Y(o.y) }));
  if (Array.isArray(st.blur_boxes)) {
    // video_rel boxes are fractions of the video itself, so they need no remap.
    patch.blur_boxes = st.blur_boxes.map(bx => (bx.video_rel ? bx : { ...bx, x: X(bx.x), y: Y(bx.y), w: X(bx.w), h: Y(bx.h) }));
  }
  return patch;
};
