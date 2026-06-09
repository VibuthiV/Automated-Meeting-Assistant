"""
Extractor — Groq API + LLaMA 3.3 70B
=======================================
Fixes applied:
  - Deduplication across sections
  - Date normalization (YYYY-MM-DD)
  - Priority normalization (high/medium/low)
  - Long meeting chunking (>12000 chars)
  - Retry logic on failure
"""

import os
import json
import re
from datetime import datetime, timedelta
from groq import Groq
from dotenv import load_dotenv

load_dotenv()
client = Groq(api_key=os.getenv("GROQ_API_KEY"))


# ══════════════════════════════════════════════════════════════
# PROMPTS
# ══════════════════════════════════════════════════════════════

SYSTEM_PROMPT = """
You are an expert meeting analyst with 10 years of experience.
Extract structured information from meeting transcripts with HIGH ACCURACY.

STRICT RULES:
- Only extract what is EXPLICITLY stated — never guess or assume
- Deadlines: must have a real date or clear timeframe mentioned
- Action items: must have a person AND a task clearly stated
- Decisions: only things the team explicitly AGREED on
- Return ONLY valid JSON — no explanation, no markdown, no backticks
- If nothing found for a category, return empty list []
- Accuracy is more important than quantity

DEDUPLICATION RULES (critical):
- Each item must appear in ONLY ONE section
- If a task has a date → put in deadlines ONLY, not action_items
- If already in deadlines → do NOT repeat in action_items
- If already in action_items → do NOT repeat in follow_ups
- decisions and key_topics must be completely different things
- Never repeat the same concept twice anywhere

DATE NORMALIZATION RULES:
- Always convert to YYYY-MM-DD format where possible
- "next Friday" → calculate the actual date
- "EOD" or "end of day" → use today's date
- "ASAP" → use tomorrow's date
- "Q3" → use {year}-09-30
- "Q1" → use {year}-03-31
- "Q2" → use {year}-06-30
- "Q4" → use {year}-12-31
- "next week" → use next Monday's date
- "end of month" → last day of current month
- If truly unknown → use "not specified"
"""


def _build_prompt(transcript: str, today: str) -> str:
    return f"""
Today's date: {today}

Analyze this meeting transcript step by step:

STEP 1 — Read the full transcript carefully
STEP 2 — Identify every person speaking
STEP 3 — Extract structured data following ALL rules above

Return this EXACT JSON:

{{
  "meeting_summary": "2-3 sentence overview of the meeting",
  "participants": ["name1", "name2"],
  "deadlines": [
    {{
      "task": "what needs to be done",
      "date": "YYYY-MM-DD or not specified",
      "assigned_to": "person or team",
      "priority": "high/medium/low"
    }}
  ],
  "action_items": [
    {{
      "task": "specific task (NOT already in deadlines)",
      "assigned_to": "person name",
      "due_date": "YYYY-MM-DD or not specified",
      "priority": "high/medium/low",
      "status": "pending"
    }}
  ],
  "decisions": [
    {{
      "decision": "what was decided",
      "made_by": "person or team",
      "impact": "why this matters"
    }}
  ],
  "key_topics": [
    {{
      "topic": "topic name",
      "summary": "1 sentence about what was discussed"
    }}
  ],
  "follow_ups": [
    {{
      "topic": "what needs follow up (NOT already in action_items)",
      "owner": "person responsible",
      "suggested_date": "YYYY-MM-DD or not specified"
    }}
  ],
  "risks_mentioned": [
    {{
      "risk": "risk or concern raised",
      "raised_by": "person name or unknown"
    }}
  ]
}}

TRANSCRIPT:
{transcript}

IMPORTANT: Return ONLY valid JSON. No explanation. No markdown. No backticks.
"""


# ══════════════════════════════════════════════════════════════
# MAIN ENTRY POINT
# ══════════════════════════════════════════════════════════════

def extract_insights(transcript: str) -> dict:
    """
    Main function — extracts structured insights from transcript.
    Handles chunking, dedup, normalization, retry.
    """
    today = datetime.now().strftime('%Y-%m-%d')
    print(f"[Extractor] Transcript: {len(transcript)} chars | Date: {today}")

    chunks = _chunk_transcript(transcript)
    all_insights = []

    for i, chunk in enumerate(chunks):
        print(f"[Extractor] Processing chunk {i+1}/{len(chunks)}...")
        try:
            result = _call_groq(chunk, today, temperature=0.1)
            all_insights.append(result)
        except Exception as e:
            print(f"[Extractor] Chunk {i+1} failed: {e} — retrying...")
            try:
                result = _retry_groq(chunk)
                all_insights.append(result)
            except Exception as e2:
                print(f"[Extractor] Retry also failed: {e2}")

    if not all_insights:
        print("[Extractor] All chunks failed — returning empty result")
        return _empty_result()

    # Merge if multiple chunks
    merged = _merge_chunked_insights(all_insights) if len(all_insights) > 1 \
             else all_insights[0]

    # Post-processing pipeline
    merged = _ensure_all_keys(merged)
    merged = _normalize_dates(merged, today)
    merged = _normalize_priorities(merged)
    merged = _deduplicate(merged)

    _log_summary(merged)
    return merged


# ══════════════════════════════════════════════════════════════
# GROQ API CALLS
# ══════════════════════════════════════════════════════════════

def _call_groq(transcript: str, today: str, temperature: float = 0.1) -> dict:
    """Primary extraction call."""
    year = today[:4]
    system = SYSTEM_PROMPT.replace('{year}', year)

    response = client.chat.completions.create(
        model="llama-3.3-70b-versatile",
        messages=[
            {"role": "system", "content": system},
            {"role": "user",   "content": _build_prompt(transcript, today)}
        ],
        temperature=temperature,
        max_tokens=3000
    )
    raw = response.choices[0].message.content.strip()
    print(f"[Extractor] Response: {len(raw)} chars")
    return _parse_json(raw)


def _retry_groq(transcript: str) -> dict:
    """Fallback retry with stricter prompt."""
    response = client.chat.completions.create(
        model="llama-3.3-70b-versatile",
        messages=[
            {
                "role": "system",
                "content": "Return ONLY valid JSON. Nothing else whatsoever."
            },
            {
                "role": "user",
                "content": (
                    "Extract meeting insights as JSON with keys: "
                    "meeting_summary, participants, deadlines, action_items, "
                    "decisions, key_topics, follow_ups, risks_mentioned.\n\n"
                    f"Transcript:\n{transcript[:3000]}"
                )
            }
        ],
        temperature=0.0,
        max_tokens=2000
    )
    raw = response.choices[0].message.content.strip()
    return _parse_json(raw)


# ══════════════════════════════════════════════════════════════
# POST-PROCESSING
# ══════════════════════════════════════════════════════════════

def _deduplicate(insights: dict) -> dict:
    """Remove cross-section duplicates. Deadlines > action_items > follow_ups."""

    # Step 1: deadline tasks take priority
    deadline_tasks = {
        _normalize_str(d.get('task', ''))
        for d in insights.get('deadlines', [])
    }

    # Remove action items already in deadlines
    insights['action_items'] = [
        a for a in insights.get('action_items', [])
        if _normalize_str(a.get('task', '')) not in deadline_tasks
    ]

    # Step 2: action item tasks take priority over follow_ups
    action_tasks = {
        _normalize_str(a.get('task', ''))
        for a in insights.get('action_items', [])
    }
    insights['follow_ups'] = [
        f for f in insights.get('follow_ups', [])
        if _normalize_str(f.get('topic', '')) not in action_tasks
        and _normalize_str(f.get('topic', '')) not in deadline_tasks
    ]

    # Step 3: deduplicate decisions (first 40 chars as key)
    seen = set()
    unique = []
    for d in insights.get('decisions', []):
        key = str(d.get('decision', d))[:40].lower().strip()
        if key not in seen:
            seen.add(key)
            unique.append(d)
    insights['decisions'] = unique

    # Step 4: deduplicate key_topics
    seen_topics = set()
    unique_topics = []
    for t in insights.get('key_topics', []):
        key = str(t.get('topic', t))[:40].lower().strip()
        if key not in seen_topics:
            seen_topics.add(key)
            unique_topics.append(t)
    insights['key_topics'] = unique_topics

    # Step 5: deduplicate participants
    insights['participants'] = list(set(insights.get('participants', [])))

    return insights


def _normalize_priorities(insights: dict) -> dict:
    """Force all priorities to strictly high/medium/low."""
    valid = {'high', 'medium', 'low'}

    for section in ('deadlines', 'action_items'):
        for item in insights.get(section, []):
            p = str(item.get('priority', '')).lower().strip()
            item['priority'] = p if p in valid else 'medium'

    return insights


def _normalize_dates(insights: dict, today: str) -> dict:
    """
    Normalize common date expressions to YYYY-MM-DD.
    Runs as safety net after LLM (LLM should already do this).
    """
    for section, key in [('deadlines', 'date'),
                          ('action_items', 'due_date'),
                          ('follow_ups', 'suggested_date')]:
        for item in insights.get(section, []):
            raw = item.get(key, '')
            normalized = _parse_date_str(raw, today)
            if normalized:
                item[key] = normalized

    return insights


def _parse_date_str(date_str: str, today_str: str) -> str:
    """Convert a date string to YYYY-MM-DD. Returns original if can't parse."""
    if not date_str:
        return date_str

    cleaned = date_str.strip().lower()
    skip = {'not specified', 'n/a', 'tbd', 'none', 'unknown', ''}
    if cleaned in skip:
        return 'not specified'

    today = datetime.strptime(today_str, '%Y-%m-%d')
    year  = today.year

    # Already in correct format
    if re.match(r'^\d{4}-\d{2}-\d{2}$', cleaned):
        return cleaned

    # Relative expressions
    relative = {
        'today':              today,
        'eod':                today,
        'end of day':         today,
        'asap':               today + timedelta(days=1),
        'tomorrow':           today + timedelta(days=1),
        'day after tomorrow': today + timedelta(days=2),
        'next week':          today + timedelta(weeks=1),
        'in a week':          today + timedelta(weeks=1),
        'in two weeks':       today + timedelta(weeks=2),
        'in 2 weeks':         today + timedelta(weeks=2),
        'next month':         today + timedelta(days=30),
        'in a month':         today + timedelta(days=30),
        f'q1':                datetime(year, 3, 31),
        f'q2':                datetime(year, 6, 30),
        f'q3':                datetime(year, 9, 30),
        f'q4':                datetime(year, 12, 31),
    }

    for phrase, dt in relative.items():
        if phrase in cleaned:
            return dt.strftime('%Y-%m-%d')

    # End of week → Friday
    if 'end of week' in cleaned:
        days = (4 - today.weekday()) % 7
        return (today + timedelta(days=days or 7)).strftime('%Y-%m-%d')

    # End of month
    if 'end of month' in cleaned:
        if today.month == 12:
            dt = datetime(year + 1, 1, 1) - timedelta(days=1)
        else:
            dt = datetime(year, today.month + 1, 1) - timedelta(days=1)
        return dt.strftime('%Y-%m-%d')

    # Standard format attempts
    formats = [
        '%Y-%m-%d', '%m/%d/%Y', '%d/%m/%Y',
        '%B %d, %Y', '%b %d, %Y',
        '%d %B %Y', '%d %b %Y',
        '%B %d %Y', '%m-%d-%Y',
        '%Y/%m/%d', '%d-%m-%Y',
    ]
    for fmt in formats:
        try:
            return datetime.strptime(date_str.strip(), fmt).strftime('%Y-%m-%d')
        except ValueError:
            continue

    # Return original if nothing worked
    return date_str


# ══════════════════════════════════════════════════════════════
# CHUNKING
# ══════════════════════════════════════════════════════════════

def _chunk_transcript(transcript: str, max_chars: int = 12000) -> list:
    """Split long transcripts into overlapping chunks."""
    if len(transcript) <= max_chars:
        return [transcript]

    chunks  = []
    overlap = 500
    start   = 0
    while start < len(transcript):
        end = start + max_chars
        chunks.append(transcript[start:end])
        start = end - overlap

    print(f"[Extractor] Split into {len(chunks)} chunks")
    return chunks


def _merge_chunked_insights(all_insights: list) -> dict:
    """Merge insights from multiple chunks."""
    merged = {
        'meeting_summary': all_insights[0].get('meeting_summary', ''),
        'participants':    [],
        'deadlines':       [],
        'action_items':    [],
        'decisions':       [],
        'key_topics':      [],
        'follow_ups':      [],
        'risks_mentioned': [],
    }
    for ins in all_insights:
        merged['participants']    += ins.get('participants',    [])
        merged['deadlines']       += ins.get('deadlines',       [])
        merged['action_items']    += ins.get('action_items',    [])
        merged['decisions']       += ins.get('decisions',       [])
        merged['key_topics']      += ins.get('key_topics',      [])
        merged['follow_ups']      += ins.get('follow_ups',      [])
        merged['risks_mentioned'] += ins.get('risks_mentioned', [])
    return merged


# ══════════════════════════════════════════════════════════════
# UTILITIES
# ══════════════════════════════════════════════════════════════

def _parse_json(text: str) -> dict:
    """Parse JSON from LLM — handles markdown blocks and stray text."""
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        pass

    block = re.search(r'```(?:json)?\s*\n?(.*?)\n?\s*```', text, re.DOTALL)
    if block:
        try:
            return json.loads(block.group(1).strip())
        except json.JSONDecodeError:
            pass

    start = text.find('{')
    end   = text.rfind('}')
    if start != -1 and end != -1 and end > start:
        try:
            return json.loads(text[start:end + 1])
        except json.JSONDecodeError:
            pass

    print(f"[Extractor] WARNING: JSON parse failed. Preview: {text[:200]}")
    return {}


def _ensure_all_keys(data: dict) -> dict:
    """Fill any missing keys with safe defaults."""
    defaults = {
        'meeting_summary': 'Summary not available',
        'participants':    [],
        'deadlines':       [],
        'action_items':    [],
        'decisions':       [],
        'key_topics':      [],
        'follow_ups':      [],
        'risks_mentioned': [],
    }
    for key, val in defaults.items():
        if key not in data:
            data[key] = val
    return data


def _normalize_str(s: str) -> str:
    """Lowercase + strip for comparison."""
    return s.lower().strip()


def _log_summary(data: dict):
    print(
        f"[Extractor] ✓ "
        f"{len(data['deadlines'])} deadlines | "
        f"{len(data['action_items'])} actions | "
        f"{len(data['decisions'])} decisions | "
        f"{len(data['key_topics'])} topics | "
        f"{len(data['follow_ups'])} follow-ups | "
        f"{len(data['risks_mentioned'])} risks"
    )


def _empty_result() -> dict:
    return {
        'meeting_summary': 'Extraction failed — check GROQ_API_KEY in .env',
        'participants':    [],
        'deadlines':       [],
        'action_items':    [],
        'decisions':       [],
        'key_topics':      [],
        'follow_ups':      [],
        'risks_mentioned': [],
    }