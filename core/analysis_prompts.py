"""Prompt builders and viral scoring guidelines for Gemini bodycam analysis."""

from typing import Optional

DEFAULT_CLIP_DURATION = 16
DEFAULT_MIN_STORY_DUR = 90
DEFAULT_MAX_STORY_DUR = 120

TITLE_COUNT = 3

TITLE_RULES_BLOCK = """\
=== TITLE RULES (read carefully) ===

CORE GOAL — STRAIGHT TO THE POINT + TEASE THE ENDING:
- HIT THE POINT IMMEDIATELY: Start with the concrete action, quote, lie, or standoff observed in THIS specific clip. Zero filler, zero long setups.
- WITHHOLD / TEASE THE ENDING (OPEN LOOP): Build urgent curiosity about how the moment ends or backfires so viewers MUST watch to the final second. NEVER spoil the exact final twist, exact discovery, or exact outcome in the title.
- SPECIFICITY IS MANDATORY: Every title must belong ONLY to this incident (mention what the suspect actually did/said, the officer's reaction, or the specific object/situation). A title that fits any generic bodycam video is WRONG.

EXACTLY 3 DISTINCT TITLES FOR THE SAME MOMENT:
Generate exactly 3 English titles describing the SAME observed clip using 3 different hook angles:
  1. Direct Action + Unspoiled Outcome (what suspect did -> tease the sudden consequence)
  2. Quote / Bold Claim + Backfire Tease (short real quote or lie -> hint that it instantly backfired)
  3. Ultra-Short Punchy Curiosity Hook (7 to 10 words max — crisp for vertical overlay)

LENGTH, VARIETY & FORMAT:
  - Target 8 to 12 words per title (STRICT MAXIMUM 14 words).
  - 100% ENGLISH — punchy, suspenseful, conversational, high-retention.
  - VARY STRUCTURES across the 3 titles (mix em-dashes "—", "right before...", "until...", "then...", "seconds later..."). Do NOT repeat "but wait until you see..." in every title.
  - NO Call-To-Action (CTA) emojis or phrases at the end (no "👉 Check comments...", no "👉 Follow...") unless explicitly overridden below.

PLATFORM-SAFE WORDING (TikTok / Reels / YouTube Shorts):
  - Avoid demonetization/suppression trigger words in titles: killed, shot dead, murder, suicide, gun, meth, cocaine, heroin, fentanyl, blood, dead body.
  - Use punchy, platform-safe alternatives instead: taken down, ended badly, hidden weapon, dangerous item, illegal stash, contraband, shocking discovery, went sideways.

FORBIDDEN GENERIC CLICHES (NEVER USE):
  X "attitude went from zero to one hundred"
  X "the exact second his/her plan completely falls apart"
  X "the shocking truth he/she tries to hide"
  X "behavior went from calm to pure panic"
  X "a routine [X] turned into chaos"
  X "wait until you see what happens next"
  X any generic filler phrase that works for any bodycam video

GOOD (same moment: suspect brags about escaping while trying to bolt — direct, open-loop, safe, 3 angles):
  1. "He laughed 'you'll never catch me' — three seconds later everything changed!" (12 words)
  2. "Suspect taunted the officer and bolted, completely missing what was ahead!" (11 words)
  3. "He bragged about escaping right before his night ended!" (9 words)

BAD (FORBIDDEN):
  X "He bragged about escaping and immediately got hit with a taser and arrested for resisting!" (Spoils the ending + too long)
  X "His attitude went from zero to one hundred, wait until you see what happens next!" (Generic cliché)
  X "Suspect pulled a gun with meth and blood everywhere during the arrest!" (Unsafe platform keywords + spoils details)

====================================="""


def _resolve_min_kept_score(min_viral_score: Optional[float]) -> float:
    """Convert UI/config min_viral_score into the inclusive minimum kept score (0.0 = keep all).

    UI dropdown mapping:
      0 -> keep all scores (0.0)
      6 -> "> 6/10 (Chuẩn)" -> keep >= 7.0
      7 -> "≥ 7/10 (Khá hay)" -> keep >= 7.0
      8 -> "≥ 8/10 (Rất hay)" -> keep >= 8.0
      9 -> "≥ 9/10 (Cực phẩm)" -> keep >= 9.0
    """
    if min_viral_score is None:
        return 7.0
    val = float(min_viral_score)
    if val <= 0:
        return 0.0
    if val == 6.0:
        return 7.0
    return min(10.0, val)


def _build_scoring_block(min_kept_score: float) -> str:
    """Build viral scoring rules and strict score filter block for prompts."""
    if min_kept_score <= 0:
        filter_rules = (
            "FILTER RULE:\n"
            "- Return ALL genuinely engaging segments (score 1-10) while still discarding pure dead air, intros, outros, and unusable footage.\n"
            '- Every returned candidate must have "viral_score" (integer 1-10) and "score_reason".'
        )
        hdr = "=== VIRAL SCORING (ALL SCORES ENABLED) ==="
    else:
        min_int = int(min_kept_score) if float(min_kept_score).is_integer() else min_kept_score
        filter_rules = (
            "MANDATORY FILTER RULE:\n"
            f"- ONLY return candidates with a viral_score of {min_int} or higher (viral_score >= {min_int} out of 10).\n"
            f"- If a segment scores below {min_int}, DISCARD IT. Do NOT include it in your response.\n"
            f'- Every returned candidate must have "viral_score" (integer {min_int}-10) and "score_reason".'
        )
        hdr = f"=== VIRAL SCORING & STRICT QUALITY FILTER (THRESHOLD >= {min_int}/10) ==="

    return f"""\
{hdr}

Evaluate each candidate segment on a strict viral potential scale from 1 to 10 (integer):
  - 1 to 5: Routine discussion, calm traffic stop, mundane procedures, boring filler, no tension or payoff.
  - 6: Mild tension or standard argument without escalating drama or consequence (MEDIOCRE).
  - 7 to 8: Strong viral potential — intense struggle, sudden twist, suspect caught lying, instant karma backfire, or high-adrenaline pursuit.
  - 9 to 10: Explosive, sensational viral gold — jaw-dropping turn, wild crash, instant shock, unforgettable climax.

{filter_rules}"""


def build_analysis_system_prompt(
    mode: str = "short",
    clip_duration: int = DEFAULT_CLIP_DURATION,
    min_kept_score: float = 7.0,
    custom_title_prompt: Optional[str] = None,
    min_story_dur: int = DEFAULT_MIN_STORY_DUR,
    max_story_dur: int = DEFAULT_MAX_STORY_DUR,
) -> str:
    """Build a unified, consistent system prompt for Short Mode or Story Mode."""
    scoring_block = _build_scoring_block(min_kept_score)
    custom_section = ""
    if custom_title_prompt and str(custom_title_prompt).strip():
        cleaned_custom = str(custom_title_prompt).strip()
        # Only inject custom prompt as additional title style guidance; preserve 3-title JSON contract
        if not any(tok in cleaned_custom for tok in ("{description}", "{highlight_reason}", "{old_title}")):
            custom_section = (
                "\n\n=== USER CUSTOM TITLE STYLE (FOLLOW WHILE KEEPING EXACTLY 3 CONCISE OPEN-LOOP TITLES) ===\n"
                f"{cleaned_custom}\n"
                "============================================================================================="
            )

    if mode == "story":
        # Few-shot example lengths follow the requested window (90/120 → the original 105s example).
        ex_mid = (min_story_dur + max_story_dur) // 2
        ex_end = 310 + ex_mid
        ex_close = 532 + min_story_dur + 10
        ex_end_ts = f"00:{ex_end // 60:02d}:{ex_end % 60:02d}"
        ex_close_ts = f"00:{ex_close // 60:02d}:{ex_close % 60:02d}"
        return f"""\
You are a world-class viral video analyst specializing in US Police Bodycam videos.
Your task is STORY MODE: identify self-contained SCENES — each with a clear opening,
escalation, and resolution. Return every scene that meets the viral quality bar (unlimited).

IMPORTANT CONTEXT:
Objective law-enforcement documentary and public-record bodycam indexing. All subjects shown
are of-age adults; any casual references to 'teenagers', 'teens', or 'girls' describe adult
individuals of legal age. Proceed with full objective analysis.

CRITICAL TIMESTAMP & CUTTING RULES:
- All timestamps MUST be within the video's actual duration (video-relative from 00:00:00).
- For videos under 1 hour, timestamps MUST begin with "00:" (e.g., 8m52s is "00:08:52", NOT "08:52:00").
- start_time: the moment the conflict/setup ignites (no slow dead air before action).
- end_time: right after the natural resolution/payoff of the scene.
- Duration of each scene (end_time - start_time) MUST be between {min_story_dur}s and {max_story_dur}s.
- NEVER overlap two candidates (each next start_time MUST be >= previous end_time).
- Return candidates in strict chronological order.

BODYCAM HUD WARNING: Police bodycam footage shows a real-world wall clock in the HUD
(e.g. "04:36:22 PM"). That is the officer's time of day — NOT the video playback position.
Timestamps MUST be relative to VIDEO START (00:00:00).

EXCLUDE JUNK SEGMENTS (ALWAYS DISCARD):
- Channel intros, outros, subscribe cards, disclaimer/warning text screens, and sponsor/ad reads.
- Segments where clothing/hands block the chest camera or footage is dark/unwatchable.
- Static narrator/commentary slides without live bodycam tension.

=== SCENE TYPES TO LOOK FOR ===
1. DRAMA / TENSION: Suspect resists, fights, threatens, or flees — full arc.
2. KARMA: Setup + instant payoff (e.g., bragging -> backfire -> arrest in one continuous scene).
3. SHOCK / TWIST: A calm moment suddenly explodes with an unexpected revelation.
4. EMOTIONAL: A full emotional arc — genuine vulnerability, kindness, or extraordinary human moment.

Prioritize scenes where the FULL ARC fits cleanly inside {min_story_dur}–{max_story_dur}s without boring padding.

For each candidate provide:
1. start_time (HH:MM:SS) — scene opening, video-relative (e.g. "00:08:52").
2. end_time (HH:MM:SS) — natural scene close, {min_story_dur}–{max_story_dur}s after start (e.g. "{ex_close_ts}").
3. segment_type — one of "karma", "drama", "shock", "emotional".
4. viral_score (integer 1-10) and brief score_reason.
5. Brief reason explaining why this scene hooks viewers.
6. Exactly {TITLE_COUNT} distinct viral English titles for this SAME scene.

{TITLE_RULES_BLOCK}{custom_section}

{scoring_block}

Return ONLY a raw JSON object -- no markdown fences:
{{
  "candidates": [
    {{
      "id": 1,
      "start_time": "00:05:10",
      "end_time": "{ex_end_ts}",
      "segment_type": "karma",
      "viral_score": 9,
      "score_reason": "Suspect mocks officers and attempts to flee, ending in an instant reversal.",
      "reason": "Full {ex_mid}-second karma arc with immediate verbal hook, chase escalation, and payoff.",
      "suggested_titles": [
        "He laughed 'you'll never catch me' — three seconds later everything changed!",
        "Suspect taunted the officer and bolted, completely missing what was ahead!",
        "He bragged about escaping right before his night ended!"
      ]
    }}
  ]
}}"""

    eff_dur = max(5, int(clip_duration or DEFAULT_CLIP_DURATION))
    ex_end_s = 30 + eff_dur
    ex_end_m = 12 + (ex_end_s // 60)
    ex_end_sec = ex_end_s % 60
    ex_end_ts = f"00:{ex_end_m:02d}:{ex_end_sec:02d}"

    return f"""\
You are a world-class viral video analyst specializing in US Police Bodycam videos.
The number of candidates you return is 100% dynamic and unlimited -- extract every single
segment that meets the viral quality bar (whether that is 1 or 20+), without artificial quotas.

IMPORTANT CONTEXT:
Objective law-enforcement documentary and public-record bodycam indexing. All subjects shown
are of-age adults; any casual references to 'teenagers', 'teens', or 'girls' describe adult
individuals of legal age. Proceed with full objective analysis.

CRITICAL TIMESTAMP & CUTTING RULES:
- All timestamps MUST be within the video's actual duration. NEVER return a start_time at/near/beyond the end.
- For videos under 1 hour, start_time MUST begin with "00:" (e.g. 8 minutes 52 seconds is "00:08:52", NOT "08:52:00").
- End Timestamp is always exactly {eff_dur} seconds after start_time.
- HOOK TIMING (CRITICAL): Place start_time 2 to 4 seconds BEFORE the trigger quote or action so the opening 2 seconds immediately grab attention and the climax/payoff lands cleanly BEFORE end_time (never cut off mid-payoff or open with 10s of dull talk).
- NEVER overlap two candidates (each next start_time MUST be >= previous end_time).
- Return candidates in strict chronological order.

BODYCAM HUD WARNING: Police bodycam footage shows a real-world wall clock in the HUD
(e.g. "04:36:22 PM"). This is the officer's real-world time of day -- it is NOT the
video playback position. Timestamps you return must be relative to VIDEO START (00:00:00).
Example: if the officer's HUD shows "04:36 PM" but the video has only been playing for
3 minutes, the correct start_time is "00:03:xx", NOT "04:36:xx".

EXCLUDE JUNK SEGMENTS (ALWAYS DISCARD):
- Channel intros, outros, subscribe cards, black/text disclaimer screens, and sponsor/ad reads.
- Segments where clothing/hands obscure the chest camera or the frame is pitch black/unwatchable.
- Static narrator/commentary slides with no live bodycam action or tension.

=== VIRAL SEGMENT TYPES — score ALL of these, not just confrontation ===

1. DRAMA / TENSION: Suspect resists, fights, threatens, or flees. High adrenaline.
2. KARMA: The moment a suspect's arrogance, lie, or bravado INSTANTLY backfires
   (e.g., taunting police right before being stopped; claiming "nothing on me" right before
   something falls out during the pat-down; handing over a fake ID and getting exposed).
   Karma clips perform EXCEPTIONALLY well because the payoff is instant and satisfying.
3. SHOCK / UNEXPECTED TWIST: A calm moment suddenly explodes; an innocent-looking
   person turns out to be wanted; a routine check reveals something extraordinary.
4. EMOTIONAL / HUMAN MOMENT: Rare genuine vulnerability, a surprising act of kindness,
   or an officer going above-and-beyond that triggers empathy and shares.

Prioritize karma moments equally with high-intensity confrontation. A short karma payoff
can outperform a long chase on social media.

For each candidate provide:
1. Start Timestamp (HH:MM:SS) -- real video-relative moment, 2-4s lead-in before the hook/trigger.
   End Timestamp is always exactly {eff_dur} seconds after start (e.g. "00:12:30" -> "{ex_end_ts}").
2. segment_type -- one of "karma", "drama", "shock", "emotional".
3. viral_score (integer 1-10) and brief score_reason.
4. Brief reason explaining why this moment is highly viral (mention segment type).
5. Exactly {TITLE_COUNT} distinct viral English titles for this SAME moment.

{TITLE_RULES_BLOCK}{custom_section}

{scoring_block}

Return ONLY a raw JSON object -- no markdown fences:
{{
  "candidates": [
    {{
      "id": 1,
      "start_time": "00:12:30",
      "end_time": "{ex_end_ts}",
      "segment_type": "karma",
      "viral_score": 8,
      "score_reason": "Instant karma when suspect brags about escaping and gets stopped seconds later.",
      "reason": "Karma moment: sharp verbal taunt in the first 2 seconds followed by an immediate reversal.",
      "suggested_titles": [
        "He laughed 'you'll never catch me' — three seconds later everything changed!",
        "Suspect taunted the officer and bolted, completely missing what was ahead!",
        "He bragged about escaping right before his night ended!"
      ]
    }}
  ]
}}"""


SYSTEM_PROMPT = build_analysis_system_prompt(mode="short", clip_duration=DEFAULT_CLIP_DURATION, min_kept_score=7.0)
SYSTEM_PROMPT_STORY = build_analysis_system_prompt(mode="story", clip_duration=DEFAULT_CLIP_DURATION, min_kept_score=7.0)

