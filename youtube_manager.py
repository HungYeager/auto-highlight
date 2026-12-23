"""
Module: youtube_manager.py
Zero-friction YouTube Asset Code tracking, duplicate detection, and reverse lookup registry.
Format: [PREFIX][DDMM]_[INDEX] (e.g., COP0710_01)
"""

import os
import re
import sys
import json
import csv
import shutil
import threading
import time
import unicodedata
from datetime import datetime
from pathlib import Path
from typing import Optional, Dict, Any, List, Tuple


_VIDEO_EXT_RE = re.compile(r"\.(mp4|mkv|mov|webm|avi)$", re.I)


def _norm_code(text: str) -> str:
    """Normalize Vietnamese/Unicode asset or Đông codes to NFC uppercase."""
    return unicodedata.normalize("NFC", (text or "").strip()).upper()


def _strip_video_ext(text: str) -> str:
    s = unicodedata.normalize("NFC", (text or "").strip())
    return _VIDEO_EXT_RE.sub("", s).strip()


def _extract_dong_code_from_filename(
    filename: str, asset_code: str = "", force: bool = False
) -> Optional[str]:
    """Extract normalized Đông code (e.g. Đ0112003_20) from an exported clip filename."""
    stem = _strip_video_ext(filename)
    m = re.match(r"^([^\W\d_][^\W_]*\d{7,})_([^_\s.]{1,12})(?:_|$)", stem, flags=re.UNICODE)
    if not m:
        return None
    base_part, sub_part = m.group(1), m.group(2)
    if not force:
        # Exported Đông files always carry the trailing underscore title separator: PREFIXddmmNNN_SUB_...
        if not stem.startswith(f"{base_part}_{sub_part}_"):
            return None
        if not re.fullmatch(r"[A-Za-z0-9\-]{1,8}", sub_part):
            return None
        if not (any(ch.isdigit() for ch in sub_part) or len(sub_part) <= 3):
            return None
        clean_asset = _norm_code(asset_code).replace("_", "")
        if (
            clean_asset
            and _norm_code(base_part) == clean_asset
            and not sub_part.isdigit()
        ):
            return None
        if (
            clean_asset
            and len(_norm_code(base_part)) == len(clean_asset) + 2
            and _norm_code(base_part).startswith(clean_asset)
            and _norm_code(base_part)[len(clean_asset):].isdigit()
            and not sub_part.isdigit()
        ):
            return None
    return _norm_code(f"{base_part}_{sub_part}")


def _extract_dong_code_from_query(token: str) -> Tuple[Optional[str], bool]:
    """Parse a lookup token as a Đông code and report whether it is strictly a Đông pattern."""
    stem = _strip_video_ext(token)
    m = re.match(r"^([^\W\d_][^\W_]*\d{7,})_([^_\s.]{1,12})(?:_(.*))?$", stem, flags=re.UNICODE)
    if not m:
        return None, False
    base_part, sub_part, rest = m.group(1), m.group(2), m.group(3)
    dong_code = _norm_code(f"{base_part}_{sub_part}")
    is_strict = bool(
        re.fullmatch(r"[A-Za-z0-9\-]{1,6}", sub_part)
        and any(ch.isdigit() for ch in sub_part)
        and (rest is not None or " " not in stem)
    )
    return dong_code, is_strict


def extract_youtube_id(url_or_id: str) -> Optional[str]:
    """Extract canonical 11-character YouTube video ID from various URL formats.
    Supports watch?v=, youtu.be/, shorts/, embed/, and raw IDs.
    """
    if not url_or_id or not isinstance(url_or_id, str):
        return None
    s = url_or_id.strip()
    if re.fullmatch(r"[a-zA-Z0-9_\-]{11}", s):
        return s

    patterns = [
        r"(?:v=|\/v\/|embed\/|shorts\/|youtu\.be\/|\/e\/)([a-zA-Z0-9_\-]{11})",
        r"(?:watch\?.*v=)([a-zA-Z0-9_\-]{11})",
    ]
    for p in patterns:
        m = re.search(p, s)
        if m:
            return m.group(1)
    return None


def read_json_retry(path: Path, attempts: int = 10, delay: float = 0.5) -> Any:
    """json.load, retrying while the file is locked: OneDrive sync and antivirus scans hold it for seconds."""
    for i in range(attempts):
        try:
            with open(path, "r", encoding="utf-8") as f:
                return json.load(f)
        except OSError:
            if i == attempts - 1:
                raise
            time.sleep(delay)


def backup_unreadable_file(path: Path, reason: Exception) -> None:
    """Copy a state file we could not read aside before the caller starts empty:
    its next save would otherwise overwrite the only copy."""
    path = Path(path)
    dst = path.with_name(f"{path.name}.broken-{datetime.now():%Y%m%d-%H%M%S}")
    try:
        shutil.copy2(path, dst)
        print(f"[state] Could not read {path.name} ({reason}); kept a copy at {dst}", flush=True)
    except OSError as e:
        print(f"[state] Could not read {path.name} ({reason}) and could not back it up ({e})", flush=True)


def _resolve_default_storage_path() -> Path:
    """Store youtube_history.json beside OpenCutStudio.exe when frozen (never inside PyInstaller _MEIPASS)."""
    if getattr(sys, "frozen", False):
        exe_hist = Path(sys.executable).resolve().parent / "youtube_history.json"
        if exe_hist.exists():
            return exe_hist
        cwd_hist = Path.cwd() / "youtube_history.json"
        if cwd_hist.exists():
            return cwd_hist
        return exe_hist
    return Path(__file__).resolve().parent / "youtube_history.json"


class YouTubeHistoryManager:
    """Thread-safe persistent registry for YouTube asset codes, duplicate detection, and reverse lookup."""

    def __init__(self, storage_path: Optional[str] = None):
        self.lock = threading.Lock()
        self.storage_path = Path(storage_path) if storage_path else _resolve_default_storage_path()
        self._load()

    def _load(self):
        with self.lock:
            if self.storage_path.exists():
                try:
                    data = read_json_retry(self.storage_path)
                    self.by_yt_id: Dict[str, Dict[str, Any]] = data.get("by_yt_id", {})
                    self.by_code: Dict[str, str] = data.get("by_code", {})
                    self.daily_counters: Dict[str, int] = data.get("daily_counters", {})
                    raw_aliases = data.get("by_alias")
                    has_persisted_aliases = isinstance(raw_aliases, dict)
                    self.by_alias: Dict[str, str] = (
                        {_norm_code(k): v for k, v in raw_aliases.items() if k and v}
                        if has_persisted_aliases
                        else {}
                    )
                    self._backfill_aliases_unlocked(has_persisted_aliases)
                    return
                except Exception as e:
                    print(f"[YouTubeHistoryManager] Error reading {self.storage_path}: {e}")
                    backup_unreadable_file(self.storage_path, e)
            self.by_yt_id = {}
            self.by_code = {}
            self.daily_counters = {}
            self.by_alias = {}

    def _backfill_aliases_unlocked(self, has_persisted_aliases: bool):
        """Backfill by_alias and per-record dong_codes from historical clip_names on load."""
        ordered_recs = sorted(self.by_yt_id.values(), key=lambda r: r.get("created_at", ""))
        for rec in ordered_recs:
            yid = rec.get("yt_id")
            if not yid:
                continue
            seen_dc: List[str] = []
            for existing_dc in rec.get("dong_codes", []) or []:
                norm_dc = _norm_code(existing_dc)
                if norm_dc and norm_dc not in seen_dc:
                    seen_dc.append(norm_dc)
            for cn in rec.get("clip_names", []) or []:
                dc = _extract_dong_code_from_filename(cn, asset_code=rec.get("asset_code", ""))
                if dc and dc not in seen_dc:
                    seen_dc.append(dc)
            for dc in seen_dc:
                if not has_persisted_aliases:
                    self.by_alias[dc] = yid
                elif dc not in self.by_alias:
                    self.by_alias[dc] = yid

        # Synchronize per-record dong_codes so only the authoritative owner holds each Đông code
        for rec in ordered_recs:
            yid = rec.get("yt_id")
            candidates: List[str] = []
            for existing_dc in rec.get("dong_codes", []) or []:
                norm_dc = _norm_code(existing_dc)
                if norm_dc and self.by_alias.get(norm_dc) == yid and norm_dc not in candidates:
                    candidates.append(norm_dc)
            for cn in rec.get("clip_names", []) or []:
                dc = _extract_dong_code_from_filename(cn, asset_code=rec.get("asset_code", ""))
                if dc and self.by_alias.get(dc) == yid and dc not in candidates:
                    candidates.append(dc)
            if candidates or "dong_codes" in rec:
                rec["dong_codes"] = candidates

    def _save_unlocked(self):
        try:
            temp_path = self.storage_path.with_suffix(".tmp")
            data = {
                "by_yt_id": self.by_yt_id,
                "by_code": self.by_code,
                "daily_counters": self.daily_counters,
                "by_alias": self.by_alias,
            }
            with open(temp_path, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False, indent=2)
            temp_path.replace(self.storage_path)
        except Exception as e:
            print(f"[YouTubeHistoryManager] Error saving history: {e}")

    @staticmethod
    def _normalize_prefix(prefix: Optional[str], default: str = "COP") -> str:
        """Normalize prefix and strip accidentally pasted date/code digits (e.g. H1411001 -> H)."""
        cleaned = re.sub(r'[<>:"/\\|?*\x00-\x1f\s]+', "", _norm_code(prefix or ""))[:12]
        m_tail = re.match(r"^([^\W\d_]+)\d{4,}$", cleaned, flags=re.UNICODE)
        if m_tail:
            cleaned = m_tail.group(1)
        return cleaned or default

    def peek_next_code(self, prefix: str = "COP", target_date: Optional[datetime] = None) -> str:
        """Preview what the next code will be for today without incrementing counter."""
        now = target_date or datetime.now()
        day_str = now.strftime("%d%m")
        date_key = now.strftime("%Y%m%d")
        clean_prefix = self._normalize_prefix(prefix, default="COP")
        counter_key = f"{clean_prefix}_{date_key}"
        with self.lock:
            curr = self.daily_counters.get(counter_key, 0)
            if curr == 0 and clean_prefix == "COP":
                curr = self.daily_counters.get(date_key, 0)
            next_idx = curr + 1
            code = f"{clean_prefix}{day_str}{next_idx:02d}"
            while code in self.by_code:
                next_idx += 1
                code = f"{clean_prefix}{day_str}{next_idx:02d}"
            return code

    def check_url(self, url: str, prefix: str = "COP") -> Dict[str, Any]:
        """Fast instant check whether a YouTube URL has been processed before."""
        yt_id = extract_youtube_id(url)
        if not yt_id:
            return {"valid": False, "exists": False, "yt_id": None, "record": None, "next_code": ""}

        with self.lock:
            record = self.by_yt_id.get(yt_id)
            if record:
                return {
                    "valid": True,
                    "exists": True,
                    "yt_id": yt_id,
                    "record": record,
                    "next_code": record.get("asset_code", ""),
                }

        next_code = self.peek_next_code(prefix)
        return {
            "valid": True,
            "exists": False,
            "yt_id": yt_id,
            "record": None,
            "next_code": next_code,
        }

    def register_or_get(
        self,
        url: str,
        title: str = "",
        duration: float = 0.0,
        channel: str = "",
        prefix: str = "COP",
        output_folder: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Registers a YouTube video into history if not already present.
        Returns the existing or newly created record with its asset_code.
        """
        yt_id = extract_youtube_id(url)
        if not yt_id:
            return {}

        now = datetime.now()
        day_str = now.strftime("%d%m")
        date_key = now.strftime("%Y%m%d")
        clean_prefix = self._normalize_prefix(prefix, default="COP")
        counter_key = f"{clean_prefix}_{date_key}"

        canonical_url = f"https://www.youtube.com/watch?v={yt_id}"

        with self.lock:
            if yt_id in self.by_yt_id:
                rec = self.by_yt_id[yt_id]
                # Update title/duration if previously missing
                if not rec.get("title") and title:
                    rec["title"] = title
                if not rec.get("duration") and duration:
                    rec["duration"] = duration
                if not rec.get("channel") and channel:
                    rec["channel"] = channel
                self._save_unlocked()
                self._sync_csv_unlocked(output_folder)
                return rec

            # Generate unique code for today under this prefix (no middle underscore: H081060)
            curr_idx = self.daily_counters.get(counter_key, 0)
            if curr_idx == 0 and clean_prefix == "COP":
                curr_idx = self.daily_counters.get(date_key, 0)
            curr_idx += 1
            code = f"{clean_prefix}{day_str}{curr_idx:02d}"
            # Ensure no code collision across restarts
            existing_clean_codes = {c.replace("_", "") for c in self.by_code}
            while code in self.by_code or code in existing_clean_codes:
                curr_idx += 1
                code = f"{clean_prefix}{day_str}{curr_idx:02d}"

            self.daily_counters[counter_key] = curr_idx

            rec = {
                "asset_code": code,
                "yt_id": yt_id,
                "url": canonical_url,
                "title": title or "YouTube Video",
                "duration": duration,
                "channel": channel,
                "date_added": now.strftime("%d/%m/%Y"),
                "created_at": now.isoformat(),
                "clips_count": 0,
                "clip_names": [],
            }
            self.by_yt_id[yt_id] = rec
            self.by_code[code] = yt_id
            self._save_unlocked()
            self._sync_csv_unlocked(output_folder)
            return rec

    def increment_clips(self, yt_id_or_code: str, clip_name: str = "", output_folder: Optional[str] = None):
        """Record that a clip was cut/exported for this YouTube asset."""
        with self.lock:
            yt_id = yt_id_or_code
            if yt_id in self.by_code:
                yt_id = self.by_code[yt_id]
            else:
                # Support code match without underscore (e.g. H081060 vs H0810_60)
                clean_target = yt_id.replace("_", "").upper()
                for c_key, yid in self.by_code.items():
                    if c_key.replace("_", "").upper() == clean_target:
                        yt_id = yid
                        break

            if yt_id in self.by_yt_id:
                rec = self.by_yt_id[yt_id]
                rec["clips_count"] = rec.get("clips_count", 0) + 1
                if clip_name:
                    clips = rec.setdefault("clip_names", [])
                    if clip_name not in clips:
                        clips.append(clip_name)
                self._save_unlocked()
                self._sync_csv_unlocked(output_folder)

    def record_exported_alias(
        self,
        source_stem: str,
        exported_filename: str,
        output_folder: Optional[str] = None,
        yt_url_hint: Optional[str] = None,
        asset_code_hint: Optional[str] = None,
        is_dong: bool = False,
    ) -> bool:
        """Link a renamed exported filename (e.g. Đông mode) back to its YouTube history record."""
        if not exported_filename:
            return False
        if not (yt_url_hint or asset_code_hint or source_stem):
            return False

        with self.lock:
            rec: Optional[Dict[str, Any]] = None
            if yt_url_hint:
                yid_hint = extract_youtube_id(yt_url_hint)
                if yid_hint:
                    rec = self.by_yt_id.get(yid_hint)
            if rec is None and asset_code_hint:
                hits = self._match_single_token_with_code_unlocked(asset_code_hint)
                if len(hits) == 1:
                    rec = hits[0][0]
            if rec is None and source_stem:
                hits = self._match_single_token_with_code_unlocked(source_stem)
                if len(hits) == 1:
                    rec = hits[0][0]
            if rec is None:
                return False

            changed = False
            clips = rec.setdefault("clip_names", [])
            if exported_filename not in clips:
                clips.append(exported_filename)
                changed = True

            dong_code = _extract_dong_code_from_filename(
                exported_filename, asset_code=rec.get("asset_code", ""), force=is_dong
            )
            if dong_code:
                yid = rec.get("yt_id")
                if yid:
                    prev_yid = self.by_alias.get(dong_code)
                    if prev_yid and prev_yid != yid:
                        prev_rec = self.by_yt_id.get(prev_yid)
                        if prev_rec and dong_code in (prev_rec.get("dong_codes") or []):
                            prev_rec["dong_codes"] = [
                                c for c in prev_rec.get("dong_codes", []) if c != dong_code
                            ]
                            changed = True
                    if prev_yid != yid:
                        self.by_alias[dong_code] = yid
                        changed = True
                d_codes = rec.setdefault("dong_codes", [])
                if dong_code not in d_codes:
                    d_codes.append(dong_code)
                    changed = True

            if changed:
                self._save_unlocked()
                self._sync_csv_unlocked(output_folder)
            return True

    def _match_single_token_with_code_unlocked(
        self, token: str
    ) -> List[Tuple[Dict[str, Any], Optional[str]]]:
        """Match a single token and optionally return the matched Đông alias code."""
        t = unicodedata.normalize("NFC", (token or "").strip())
        if not t:
            return []

        # 1. Check if token is a YouTube URL or 11-char ID
        extracted_id = extract_youtube_id(t)
        if extracted_id and extracted_id in self.by_yt_id:
            return [(self.by_yt_id[extracted_id], None)]

        stem = _strip_video_ext(t)
        has_video_ext = bool(_VIDEO_EXT_RE.search(t))

        # 2. Exact full filename / stem match in clip_names (preserves access to older re-used aliases)
        if has_video_ext or stem.count("_") >= 2:
            t_low = t.lower()
            stem_low = stem.lower()
            exact_file_hits: List[Tuple[Dict[str, Any], Optional[str]]] = []
            for rec in self.by_yt_id.values():
                for cn in rec.get("clip_names", []) or []:
                    cn_nfc = unicodedata.normalize("NFC", str(cn).strip())
                    if cn_nfc.lower() == t_low or _strip_video_ext(cn_nfc).lower() == stem_low:
                        dc = _extract_dong_code_from_filename(
                            cn_nfc, asset_code=rec.get("asset_code", ""), force=True
                        )
                        exact_file_hits.append((rec, dc))
                        break
            if exact_file_hits:
                exact_file_hits.sort(key=lambda pair: pair[0].get("created_at", ""), reverse=True)
                return exact_file_hits

        # 3. Đông alias match BEFORE Default by_code prefix matching
        dong_code, is_strict_dong = _extract_dong_code_from_query(t)
        if dong_code:
            alias_yid = self.by_alias.get(dong_code)
            if alias_yid and alias_yid in self.by_yt_id:
                return [(self.by_yt_id[alias_yid], dong_code)]

            # Fallback exact scan across dong_codes and clip_names
            alias_hits: List[Dict[str, Any]] = []
            for rec in self.by_yt_id.values():
                d_codes = [_norm_code(c) for c in (rec.get("dong_codes") or [])]
                if dong_code in d_codes or any(
                    _extract_dong_code_from_filename(
                        cn, asset_code=rec.get("asset_code", ""), force=True
                    )
                    == dong_code
                    for cn in (rec.get("clip_names") or [])
                ):
                    alias_hits.append(rec)
            if alias_hits:
                alias_hits.sort(key=lambda r: r.get("created_at", ""), reverse=True)
                return [(r, dong_code) for r in alias_hits]

        # 4. Default mode base code & clip code match (exact first, then longest-prefix-first)
        code_candidates: List[str] = []
        if not is_strict_dong:
            m_legacy = re.match(r"^([^\W\d_]{1,12}\d{4}_\d{2,3})(?:_|$)", stem, flags=re.UNICODE)
            if m_legacy:
                code_candidates.append(_norm_code(m_legacy.group(1)).replace("_", ""))
        primary_cand = stem.split("_")[0].strip() if "_" in stem else stem
        primary_norm = _norm_code(primary_cand).replace("_", "")
        if primary_norm and primary_norm not in code_candidates:
            code_candidates.append(primary_norm)

        # 4a. Exact match in by_code
        for cand in code_candidates:
            if cand in self.by_code:
                rec = self.by_yt_id.get(self.by_code[cand])
                if rec:
                    return [(rec, None)]
            for c_key, yid in self.by_code.items():
                if _norm_code(c_key).replace("_", "") == cand:
                    rec = self.by_yt_id.get(yid)
                    if rec:
                        return [(rec, None)]

        # 4b. Longest base code first clip-index match (fixes #10 vs #100 collision)
        sorted_codes = sorted(
            self.by_code.items(),
            key=lambda kv: len(_norm_code(kv[0]).replace("_", "")),
            reverse=True,
        )
        for cand in code_candidates:
            for c_key, yid in sorted_codes:
                c_clean = _norm_code(c_key).replace("_", "")
                if (
                    len(cand) == len(c_clean) + 2
                    and cand.startswith(c_clean)
                    and cand[len(c_clean):].isdigit()
                ):
                    rec = self.by_yt_id.get(yid)
                    if rec:
                        return [(rec, None)]
            for c_key, yid in sorted_codes:
                c_clean = _norm_code(c_key).replace("_", "")
                if (
                    len(cand) == len(c_clean) + 3
                    and cand.startswith(c_clean)
                    and cand[len(c_clean):].isdigit()
                    and int(cand[len(c_clean):]) >= 100
                ):
                    rec = self.by_yt_id.get(yid)
                    if rec:
                        return [(rec, None)]

        # Strict non-existent Đông code must NOT fall through to Step 5 substring search (e.g. _2 matching _20)
        if is_strict_dong:
            return []

        # 5. Substring search across asset_code, yt_id, title, url, dong_codes, clip_names
        q_low = t.lower()
        q_clean = q_low.replace("_", "")
        matched_pairs: List[Tuple[Dict[str, Any], Optional[str]]] = []
        for rec in self.by_yt_id.values():
            code = unicodedata.normalize("NFC", rec.get("asset_code", "")).lower()
            clean_code = code.replace("_", "")
            yt_id = rec.get("yt_id", "").lower()
            title = unicodedata.normalize("NFC", rec.get("title", "")).lower()
            url = rec.get("url", "").lower()
            clip_names_str = " ".join(
                unicodedata.normalize("NFC", str(cn)) for cn in (rec.get("clip_names") or [])
            ).lower()
            dong_codes_list = [unicodedata.normalize("NFC", dc) for dc in (rec.get("dong_codes") or [])]

            base_hit = (
                q_low in code
                or q_clean in clean_code
                or q_low in yt_id
                or q_low in title
                or q_low in url
            )
            matching_dcs = [dc for dc in dong_codes_list if q_low in dc.lower()]
            if base_hit or matching_dcs or q_low in clip_names_str:
                matched_dc = matching_dcs[0] if (not base_hit and len(matching_dcs) == 1) else None
                matched_pairs.append((rec, matched_dc))

        matched_pairs.sort(key=lambda pair: pair[0].get("created_at", ""), reverse=True)
        return matched_pairs

    def _match_single_token_unlocked(self, token: str) -> List[Dict[str, Any]]:
        """Match a single query token (Asset Code, Clip Code like H28104901, Filename, YT URL/ID, or Title)."""
        return [rec for rec, _ in self._match_single_token_with_code_unlocked(token)]

    def lookup_with_meta(self, query: str) -> Dict[str, Any]:
        """Support both single search and batch lookup (multiple codes, filenames, or URLs)."""
        raw = unicodedata.normalize("NFC", (query or "").strip())
        if not raw:
            return {"results": [], "not_found": [], "is_batch": False, "queried_count": 0}

        # Split by newline, comma, semicolon, or tab first
        lines = [p.strip() for p in re.split(r"[\r\n,;\t]+", raw) if p.strip()]

        # If a single line has multiple whitespace-separated tokens that ALL look like codes or URLs, split by whitespace too
        tokens: List[str] = []
        code_or_url_re = re.compile(
            r"^(?:https?://\S+|[^\W\d_][^\W_]{0,11}\d{4,}(?:_[^\s]+)?|[A-Za-z0-9_\-]{11})$",
            flags=re.UNICODE,
        )
        for ln in lines:
            parts = ln.split()
            if len(parts) > 1 and all(code_or_url_re.match(p) for p in parts):
                tokens.extend(parts)
            else:
                tokens.append(ln)

        is_batch = len(tokens) > 1
        seen_keys = set()
        results: List[Dict[str, Any]] = []
        not_found: List[str] = []

        with self.lock:
            for tok in tokens:
                hits = self._match_single_token_with_code_unlocked(tok)
                if not hits:
                    not_found.append(tok)
                else:
                    for h, matched_code in hits:
                        yid = h.get("yt_id") or h.get("asset_code")
                        dedup_key = (yid, matched_code or "")
                        if dedup_key not in seen_keys:
                            seen_keys.add(dedup_key)
                            rec_copy = dict(h)
                            rec_copy["dong_codes"] = list(h.get("dong_codes", []))
                            if matched_code:
                                rec_copy["matched_code"] = matched_code
                            if (
                                is_batch
                                or matched_code
                                or _norm_code(tok) != _norm_code(h.get("asset_code", ""))
                            ):
                                rec_copy["matched_query"] = tok
                            results.append(rec_copy)

        return {
            "results": results,
            "not_found": not_found,
            "is_batch": is_batch,
            "queried_count": len(tokens),
        }

    def lookup(self, query: str) -> List[Dict[str, Any]]:
        """Find videos by Asset Code(s), Clip Code(s), YouTube ID/URL(s), or Title keyword."""
        return self.lookup_with_meta(query).get("results", [])

    def get_all(self, limit: int = 100) -> List[Dict[str, Any]]:
        """Return history records sorted by newest first."""
        with self.lock:
            records = [
                {**r, "dong_codes": list(r.get("dong_codes", []))}
                for r in self.by_yt_id.values()
            ]
        records.sort(key=lambda r: r.get("created_at", ""), reverse=True)
        return records[:limit]

    def _sync_csv_unlocked(self, output_folder: Optional[str] = None):
        """Export a clean, UTF-8 BOM CSV that opens directly in Microsoft Excel."""
        target_dirs: List[Path] = []
        seen_dirs = set()
        for cand in (self.storage_path.parent, Path(output_folder) if output_folder else None):
            if cand is None:
                continue
            try:
                if cand.exists() and cand.is_dir():
                    key = os.path.normcase(str(cand.resolve()))
                    if key not in seen_dirs:
                        seen_dirs.add(key)
                        target_dirs.append(cand)
            except Exception:
                pass

        headers = [
            "Mã Video",
            "Ngày Làm",
            "Tiêu Đề Video",
            "Link YouTube Gốc",
            "Số Lượng Clip",
            "YouTube ID",
            "Mã Đông Đã Xuất",
        ]
        records = sorted(self.by_yt_id.values(), key=lambda r: r.get("created_at", ""), reverse=True)

        for d in target_dirs:
            try:
                csv_p = d / "danh_sach_youtube_goc.csv"
                with open(csv_p, "w", encoding="utf-8-sig", newline="") as f:
                    writer = csv.writer(f)
                    writer.writerow(headers)
                    for r in records:
                        writer.writerow([
                            r.get("asset_code", ""),
                            r.get("date_added", ""),
                            r.get("title", ""),
                            r.get("url", ""),
                            r.get("clips_count", 0),
                            r.get("yt_id", ""),
                            ", ".join(r.get("dong_codes", [])),
                        ])
            except Exception:
                pass


# Global singleton
yt_history_manager = YouTubeHistoryManager()
