/**
 * Shared filename formatting utilities matching backend `format_export_filename`.
 */

/**
 * Normalize code prefix preserving Vietnamese diacritics (e.g. 'Đ')
 * and stripping accidentally pasted 4+ digit date/code tails (e.g. H1411001 -> H).
 */
export function sanitizePrefix(raw, fallback = 'COP') {
  let clean = String(raw || '')
    .replace(/[<>:"/\\|?*\x00-\x1f\s]/g, '')
    .toLocaleUpperCase('vi-VN')
    .slice(0, 12);
  const mTail = clean.match(/^([^\W\d_]+)\d{4,}$/u);
  if (mTail && mTail[1]) {
    clean = mTail[1];
  }
  return clean || fallback;
}

/**
 * Strip accidental DDMM or 4+ trailing digits appended to a letter prefix in Đông mode.
 */
export function dedupeDongPrefix(prefix, dd, mm) {
  let clean = sanitizePrefix(prefix, 'Đ');
  const ddmmyy = `${dd}${mm}`;
  if (clean.length > 4 && clean.endsWith(ddmmyy)) {
    clean = clean.slice(0, -4);
  } else {
    const m = clean.match(/^([^\W\d_]+)\d{4,}$/u);
    if (m && m[1]) {
      clean = m[1];
    }
  }
  return clean || 'Đ';
}

/**
 * Resolve effective DD, MM, subCode, and sanitized prefix for Đông mode.
 */
export function resolveDongParts(config = {}, seqIndex = 1, now = new Date()) {
  const todayDD = String(now.getDate()).padStart(2, '0');
  const todayMM = String(now.getMonth() + 1).padStart(2, '0');

  const rawDay = String(config?.dong_day || '').replace(/\D/g, '');
  const rawMonth = String(config?.dong_month || '').replace(/\D/g, '');
  const dd = rawDay
    ? String(Math.min(31, Math.max(1, parseInt(rawDay, 10) || 1))).padStart(2, '0')
    : todayDD;
  const mm = rawMonth
    ? String(Math.min(12, Math.max(1, parseInt(rawMonth, 10) || 1))).padStart(2, '0')
    : todayMM;

  const rawPrefix =
    config?.dong_prefix !== undefined && config?.dong_prefix !== null && String(config.dong_prefix).trim() !== ''
      ? config.dong_prefix
      : (config?.youtube_code_prefix || 'Đ');
  const prefix = dedupeDongPrefix(rawPrefix, dd, mm);

  const seq = Math.max(1, parseInt(seqIndex ?? config?.dong_start_index ?? 1, 10) || 1);
  const seqStr = String(seq).padStart(3, '0');

  const rawSub = config?.dong_sub_code !== undefined && config?.dong_sub_code !== null
    ? String(config.dong_sub_code)
    : '01';
  const sub = rawSub.replace(/[<>:"/\\|?*\x00-\x1f_\s]/g, '').trim() || '01';

  return { prefix, dd, mm, seqStr, sub, todayDD, todayMM };
}

/**
 * Build predicted Đông output filename: e.g. `Đ2611001_01_Title.mp4`.
 */
export function buildDongFilename(config = {}, seqIndex = 1, titleText = '', now = new Date()) {
  const { prefix, dd, mm, seqStr, sub } = resolveDongParts(config, seqIndex, now);
  const cleanTitle = String(titleText || '')
    .trim()
    .replace(/[<>:"/\\|?*\x00-\x1f]/g, '_')
    .slice(0, 45)
    .replace(/^[_\s]+|[_\s]+$/g, '');
  return `${prefix}${dd}${mm}${seqStr}_${sub}_${cleanTitle}.mp4`;
}

