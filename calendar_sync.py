"""
Calendar Sync — Google Calendar API (Production)
===================================================
Creates Google Calendar events for deadlines and action items.

Features:
  - Clear error messages via Socket.IO for OAuth issues
  - Retry logic: up to 3 retries with exponential backoff on failures
  - Timezone-aware: detects local timezone via tzlocal library
  - Duplicate detection: searches Calendar before creating events
  - Dry-run mode: CALENDAR_DRY_RUN=true in .env logs without API calls
  - Structured result: {created, skipped, failed} lists
  - Real-time Socket.IO updates during sync

Setup Instructions:
  1. Go to https://console.cloud.google.com
  2. Create a new project (or use existing)
  3. Enable the "Google Calendar API"
  4. Go to Credentials → Create OAuth 2.0 Client ID (type: Desktop App)
  5. Download the JSON file and save it as 'credentials.json' in project root
  6. First run will open your browser for Google authorization
  7. Token saved to session/calendar_token.json — no re-auth needed after
"""

import os
import time
import traceback
from datetime import datetime, timedelta
from dotenv import load_dotenv

load_dotenv()

BASE_DIR         = os.path.dirname(os.path.abspath(__file__))
CREDENTIALS_FILE = os.path.join(BASE_DIR, 'credentials.json')
TOKEN_FILE       = os.path.join(BASE_DIR, 'session', 'calendar_token.json')

SCOPES = ['https://www.googleapis.com/auth/calendar.events',
           'https://www.googleapis.com/auth/calendar.readonly']

# Configuration
CALENDAR_ENABLED = os.getenv('CALENDAR_ENABLED', 'true').lower() in ('true', '1', 'yes')
DRY_RUN = os.getenv('CALENDAR_DRY_RUN', 'false').lower() in ('true', '1', 'yes')
MAX_RETRIES = 3


def sync_to_calendar(insights, socketio=None, meeting_type='corporate'):
    """
    Create Google Calendar events — selectively filtered by meeting_type.

    Filtering rules:
      preplacement  → only event_type in application_deadline / test_date / interview_date
      academic      → assignment_deadlines + exam_dates lists
      corporate     → deadlines + action_items with priority high/medium AND a valid date
      client        → agreed_next_steps with priority high/medium AND a valid date

    Args:
        insights:      Dict from extractor.py (schema depends on meeting_type).
        socketio:      Optional Socket.IO instance for real-time updates.
        meeting_type:  Meeting category string (default 'corporate').

    Returns:
        dict with keys: message, created, skipped, failed
    """
    meeting_type = (meeting_type or insights.get('meeting_type') or 'corporate').lower().strip()

    result = {
        'message': '',
        'created': [],
        'skipped': [],
        'failed':  [],
    }

    if not CALENDAR_ENABLED:
        msg = '📅 Google Calendar sync is disabled by configuration.'
        result['message'] = msg
        if socketio:
            socketio.emit('status_update', {
                'step': 'calendar', 'message': msg, 'status': 'done',
            })
        return result

    if DRY_RUN:
        print('[Calendar] DRY RUN MODE — no events will be created')
        if socketio:
            socketio.emit('status_update', {
                'step': 'calendar',
                'message': '🔍 Calendar sync running in dry-run mode...',
                'status': 'running',
            })

    # ── Check credentials ──────────────────────────────────────
    if not os.path.exists(CREDENTIALS_FILE):
        msg = (
            '⚠️ Calendar sync skipped — credentials.json not found. '
            'See calendar_sync.py for setup instructions.'
        )
        result['message'] = msg
        if socketio:
            socketio.emit('status_update', {
                'step': 'calendar', 'message': msg, 'status': 'error',
            })
        return result

    try:
        from google.oauth2.credentials import Credentials
        from google_auth_oauthlib.flow import InstalledAppFlow
        from google.auth.transport.requests import Request
        from googleapiclient.discovery import build
        from googleapiclient.errors import HttpError

        service = _authenticate(socketio)
        if service is None:
            result['message'] = '⚠️ Calendar authentication failed'
            return result

        local_tz = _get_local_timezone()
        print(f'[Calendar] Using timezone: {local_tz} | Meeting type: {meeting_type}')

        today_str = datetime.now().strftime('%B %d, %Y')

        # ── Build the list of calendar candidates from insights ──
        calendar_items = _select_calendar_items(insights, meeting_type)

        if not calendar_items:
            result['message'] = f'📅 No calendar-worthy items found for {meeting_type} meeting'
            if socketio:
                socketio.emit('status_update', {
                    'step': 'calendar',
                    'message': result['message'],
                    'status': 'done',
                })
            return result

        total_items = len(calendar_items)
        processed = 0

        for item_meta in calendar_items:
            processed += 1
            task      = item_meta['title']
            date_str  = item_meta['date']
            emoji     = item_meta.get('emoji', '📅')
            label     = item_meta.get('label', 'Event')
            desc_extra = item_meta.get('description', '')
            priority  = item_meta.get('priority', 'medium').capitalize()

            event_date = _parse_date(date_str)
            if not event_date:
                result['skipped'].append({'title': task, 'reason': f'Unparseable date: "{date_str}"'})
                print(f'[Calendar] Skipped (bad date): {task}')
                continue

            title = f'{emoji} [{label}] {task}'

            if not DRY_RUN and _event_exists(service, title, event_date, local_tz):
                result['skipped'].append({'title': task, 'reason': 'Duplicate — event already exists'})
                print(f'[Calendar] Skipped duplicate: {task}')
                continue

            event_body = {
                'summary': title,
                'description': (
                    f'Source: {meeting_type.capitalize()} meeting — {today_str}\n'
                    f'{desc_extra}\n\n'
                    f'Auto-created by AI Meeting Automator'
                ),
                'start': {'date': event_date.strftime('%Y-%m-%d'), 'timeZone': local_tz},
                'end':   {'date': event_date.strftime('%Y-%m-%d'), 'timeZone': local_tz},
                'colorId': _priority_color(priority),
                'reminders': {
                    'useDefault': False,
                    'overrides': [
                        {'method': 'popup', 'minutes': 1440},
                        {'method': 'popup', 'minutes': 60},
                        {'method': 'email', 'minutes': 1440},
                    ],
                },
            }

            if DRY_RUN:
                result['created'].append({
                    'title': task, 'date': event_date.strftime('%Y-%m-%d'),
                    'type': label, 'dry_run': True,
                })
                print(f'[Calendar] [DRY RUN] Would create: {title} → {event_date.strftime("%Y-%m-%d")}')
            else:
                success = _create_event_with_retry(service, event_body, task, result)
                if success:
                    result['created'].append({
                        'title': task,
                        'date': event_date.strftime('%Y-%m-%d'),
                        'type': label,
                    })

            if socketio:
                socketio.emit('calendar_result', {
                    'progress': f'{processed}/{total_items}',
                    'last_item': task,
                    'created_count': len(result['created']),
                    'skipped_count': len(result['skipped']),
                })

        result['message'] = _build_result_message(result)
        if socketio:
            socketio.emit('calendar_result', result)

        return result

    except Exception as e:
        error_msg = f'Calendar sync error: {str(e)}'
        print(f'[Calendar] ERROR: {error_msg}')
        traceback.print_exc()
        result['message'] = f'⚠️ {error_msg}'
        if socketio:
            socketio.emit('status_update', {
                'step': 'calendar', 'message': f'⚠️ {error_msg}', 'status': 'error',
            })
        return result


# ══════════════════════════════════════════════════════════════
# SELECTIVE ITEM SELECTION (per meeting type)
# ══════════════════════════════════════════════════════════════

def _select_calendar_items(insights: dict, meeting_type: str) -> list:
    """
    Return a flat list of calendar-worthy items for the given meeting_type.
    Each item dict has: title, date, emoji, label, description, priority.
    """
    items = []

    if meeting_type == 'preplacement':
        # Only sync application deadlines, test dates, and interview dates
        ALLOWED_EVENT_TYPES = {'application_deadline', 'test_date', 'interview_date'}
        EMOJI_MAP = {
            'application_deadline': '🎓',
            'test_date':            '💻',
            'interview_date':       '👔',
            'result_date':          '📋',
            'other':                '📅',
        }
        LABEL_MAP = {
            'application_deadline': 'Campus Application',
            'test_date':            'Placement Test',
            'interview_date':       'Interview Slot',
            'result_date':          'Results',
            'other':                'PPT Event',
        }
        company = insights.get('company_name', 'Company')
        for dl in insights.get('deadlines', []):
            evt_type = dl.get('event_type', 'other').lower().strip()
            if evt_type not in ALLOWED_EVENT_TYPES:
                print(f'[Calendar] Skipping non-critical PPT event: {dl.get("task","?")} ({evt_type})')
                continue
            task = dl.get('task', 'Placement Event')
            items.append({
                'title':       f'{company} — {task}' if company else task,
                'date':        dl.get('date', 'not specified'),
                'emoji':       EMOJI_MAP.get(evt_type, '📅'),
                'label':       LABEL_MAP.get(evt_type, 'PPT Event'),
                'description': f'Company: {company}\nEvent type: {evt_type}',
                'priority':    dl.get('priority', 'high'),
            })

    elif meeting_type == 'academic':
        # Sync assignment deadlines and exam dates
        for dl in insights.get('assignment_deadlines', []):
            evt_type = dl.get('event_type', 'assignment_due').lower()
            EMOJI_MAP = {'assignment_due': '📑', 'quiz_date': '📝',
                         'exam_date': '✍️', 'project_due': '🗂️', 'other': '📚'}
            LABEL_MAP = {'assignment_due': 'Assignment Due', 'quiz_date': 'Quiz',
                         'exam_date': 'Exam', 'project_due': 'Project Due', 'other': 'Academic'}
            course = insights.get('course_or_event', '')
            task = dl.get('task', 'Assignment')
            items.append({
                'title':       f'{course} — {task}' if course else task,
                'date':        dl.get('date', 'not specified'),
                'emoji':       EMOJI_MAP.get(evt_type, '📚'),
                'label':       LABEL_MAP.get(evt_type, 'Academic'),
                'description': f'Course: {course}\nLecture: {insights.get("lecture_topic","")}',
                'priority':    dl.get('priority', 'high'),
            })
        for exam in insights.get('exam_dates', []):
            topics = ', '.join(exam.get('topics_covered', []))
            items.append({
                'title':       exam.get('exam_name', 'Exam'),
                'date':        exam.get('date', 'not specified'),
                'emoji':       '✍️',
                'label':       'Exam',
                'description': f'Topics: {topics}' if topics else '',
                'priority':    'high',
            })

    elif meeting_type == 'client':
        # Sync agreed next steps with high/medium priority only
        ALLOWED_PRIORITIES = {'high', 'medium'}
        EMOJI_MAP = {'proposal_deadline': '📑', 'follow_up': '📞',
                     'demo_date': '🖥️', 'contract_deadline': '📝', 'other': '🤝'}
        LABEL_MAP = {'proposal_deadline': 'Proposal Deadline', 'follow_up': 'Follow-up Call',
                     'demo_date': 'Demo Session', 'contract_deadline': 'Contract Deadline', 'other': 'Client Event'}
        client = insights.get('client_name', 'Client')
        for step in insights.get('agreed_next_steps', []):
            priority = step.get('priority', 'medium').lower()
            if priority not in ALLOWED_PRIORITIES:
                continue
            date_str = step.get('date', 'not specified')
            if not date_str or date_str.lower() in ('not specified', 'n/a', 'none', 'unknown', ''):
                continue
            evt_type = step.get('event_type', 'other').lower()
            task = step.get('task', 'Client Meeting')
            items.append({
                'title':       f'{client} — {task}' if client else task,
                'date':        date_str,
                'emoji':       EMOJI_MAP.get(evt_type, '🤝'),
                'label':       LABEL_MAP.get(evt_type, 'Client Event'),
                'description': f'Client: {client}\nOwner: {step.get("owner","")}',
                'priority':    priority,
            })

    else:  # corporate (default) — only high/medium priority deadlines + action items with valid dates
        ALLOWED_PRIORITIES = {'high', 'medium'}
        for dl in insights.get('deadlines', []):
            priority = dl.get('priority', 'medium').lower()
            if priority not in ALLOWED_PRIORITIES:
                continue
            date_str = dl.get('date', 'not specified')
            if not date_str or date_str.lower() in ('not specified', 'n/a', 'none', 'unknown', ''):
                continue
            items.append({
                'title':       dl.get('task', 'Deadline'),
                'date':        date_str,
                'emoji':       '📅',
                'label':       'Deadline',
                'description': f'Assigned to: {dl.get("assigned_to","Unknown")}\nPriority: {priority.capitalize()}',
                'priority':    priority,
            })
        for ai in insights.get('action_items', []):
            priority = ai.get('priority', 'medium').lower()
            if priority not in ALLOWED_PRIORITIES:
                continue
            date_str = ai.get('due_date', 'not specified')
            if not date_str or date_str.lower() in ('not specified', 'n/a', 'none', 'unknown', ''):
                continue
            items.append({
                'title':       ai.get('task', 'Action Item'),
                'date':        date_str,
                'emoji':       '✅',
                'label':       'Action',
                'description': f'Assigned to: {ai.get("assigned_to","Unknown")}\nPriority: {priority.capitalize()}',
                'priority':    priority,
            })

    print(f'[Calendar] {len(items)} calendar-worthy items selected for {meeting_type} meeting')
    return items




# ══════════════════════════════════════════════════════════════
# AUTHENTICATION
# ══════════════════════════════════════════════════════════════

def _authenticate(socketio=None):
    """
    Authenticate with Google Calendar API.
    Returns a service object or None on failure.
    """
    try:
        from google.oauth2.credentials import Credentials
        from google_auth_oauthlib.flow import InstalledAppFlow
        from google.auth.transport.requests import Request
        from googleapiclient.discovery import build

        creds = None

        if os.path.exists(TOKEN_FILE):
            try:
                creds = Credentials.from_authorized_user_file(TOKEN_FILE, SCOPES)
            except Exception as e:
                print(f"[Calendar] Token file corrupted: {e} — will re-authenticate")
                if socketio:
                    socketio.emit('status_update', {
                        'step': 'calendar',
                        'message': '⚠️ Calendar token expired — re-authenticating...',
                        'status': 'running',
                    })

        if not creds or not creds.valid:
            if creds and creds.expired and creds.refresh_token:
                try:
                    creds.refresh(Request())
                    print("[Calendar] Token refreshed successfully")
                except Exception as e:
                    print(f"[Calendar] Token refresh failed: {e} — starting new OAuth flow")
                    if socketio:
                        socketio.emit('status_update', {
                            'step': 'calendar',
                            'message': '⚠️ Token refresh failed — please authorize in browser...',
                            'status': 'running',
                        })
                    creds = None

            if not creds:
                try:
                    flow = InstalledAppFlow.from_client_secrets_file(
                        CREDENTIALS_FILE, SCOPES
                    )
                    # Use a 60 second timeout so we don't hang indefinitely if OAuth is blocked
                    creds = flow.run_local_server(port=0, timeout_seconds=60)
                    print("[Calendar] New OAuth authorization completed")
                except Exception as e:
                    error_msg = f'OAuth flow failed: {str(e)}'
                    print(f"[Calendar] ERROR: {error_msg}")
                    if socketio:
                        socketio.emit('status_update', {
                            'step': 'calendar',
                            'message': f'⚠️ {error_msg}',
                            'status': 'error',
                        })
                    return None

            # Save token
            os.makedirs(os.path.dirname(TOKEN_FILE), exist_ok=True)
            with open(TOKEN_FILE, 'w') as f:
                f.write(creds.to_json())

        return build('calendar', 'v3', credentials=creds)

    except Exception as e:
        error_msg = f'Authentication error: {str(e)}'
        print(f"[Calendar] ERROR: {error_msg}")
        if socketio:
            socketio.emit('status_update', {
                'step': 'calendar',
                'message': f'⚠️ {error_msg}',
                'status': 'error',
            })
        return None


# ══════════════════════════════════════════════════════════════
# EVENT CREATION WITH RETRY
# ══════════════════════════════════════════════════════════════

def _create_event_with_retry(service, event_body, task_title, result):
    """
    Create a calendar event with up to MAX_RETRIES attempts
    using exponential backoff.

    Returns True if successful, False otherwise.
    """
    for attempt in range(1, MAX_RETRIES + 1):
        try:
            service.events().insert(calendarId='primary', body=event_body).execute()
            print(f"[Calendar] ✓ Created: {task_title}")
            return True

        except Exception as e:
            error_str = str(e)
            print(f"[Calendar] Attempt {attempt}/{MAX_RETRIES} failed for '{task_title}': {error_str}")

            if attempt < MAX_RETRIES:
                # Exponential backoff: 1s, 2s, 4s
                backoff = 2 ** (attempt - 1)
                print(f"[Calendar] Retrying in {backoff}s...")
                time.sleep(backoff)
            else:
                result['failed'].append({
                    'title': task_title,
                    'error': error_str,
                })
                print(f"[Calendar] ✗ Failed after {MAX_RETRIES} retries: {task_title}")
                return False


# ══════════════════════════════════════════════════════════════
# DUPLICATE DETECTION
# ══════════════════════════════════════════════════════════════

def _event_exists(service, title, event_date, timezone):
    """
    Check if an event with the same title already exists on the given date.
    Returns True if a duplicate is found.
    """
    try:
        # Search for events on that date
        time_min = event_date.strftime('%Y-%m-%dT00:00:00')
        time_max = (event_date + timedelta(days=1)).strftime('%Y-%m-%dT00:00:00')

        # Append timezone offset
        try:
            import pytz
            tz = pytz.timezone(timezone)
            offset = datetime.now(tz).strftime('%z')
            offset_str = f"{offset[:3]}:{offset[3:]}"
        except Exception:
            offset_str = '+00:00'

        events_result = service.events().list(
            calendarId='primary',
            timeMin=f"{time_min}{offset_str}",
            timeMax=f"{time_max}{offset_str}",
            q=title[:50],  # Search by title (first 50 chars)
            singleEvents=True,
            maxResults=10,
        ).execute()

        existing = events_result.get('items', [])
        for event in existing:
            if event.get('summary', '').strip() == title.strip():
                return True

        return False

    except Exception as e:
        print(f"[Calendar] Duplicate check failed: {e} — proceeding with creation")
        return False


# ══════════════════════════════════════════════════════════════
# TIMEZONE
# ══════════════════════════════════════════════════════════════

def _get_local_timezone():
    """
    Detect the user's local timezone using tzlocal.
    Falls back to UTC if tzlocal is not installed.
    """
    try:
        # pyrefly: ignore [missing-import]
        from tzlocal import get_localzone
        tz = get_localzone()
        # tzlocal returns a timezone object — get its key/name
        tz_name = str(tz)
        if tz_name:
            return tz_name
    except ImportError:
        print("[Calendar] tzlocal not installed — using UTC")
        print("[Calendar] Install with: pip install tzlocal")
    except Exception as e:
        print(f"[Calendar] Timezone detection failed: {e} — using UTC")

    return 'UTC'


# ══════════════════════════════════════════════════════════════
# HELPERS
# ══════════════════════════════════════════════════════════════

def _build_result_message(result):
    """Build a human-readable summary message from the result."""
    parts = []

    if DRY_RUN:
        parts.append("🔍 DRY RUN")

    if result['created']:
        parts.append(f"{len(result['created'])} event(s) created")
    if result['skipped']:
        parts.append(f"{len(result['skipped'])} skipped")
    if result['failed']:
        parts.append(f"{len(result['failed'])} failed")

    if parts:
        prefix = "✅" if not result['failed'] else "⚠️"
        return f"{prefix} Calendar sync: {', '.join(parts)}"
    else:
        return '⚠️ Nothing synced — all items had missing/unparseable dates'


def _priority_color(priority: str) -> str:
    """
    Map priority to Google Calendar color ID.
    1=Lavender 2=Sage 3=Grape 4=Flamingo 5=Banana
    6=Tangerine 7=Peacock 8=Graphite 9=Blueberry 10=Basil 11=Tomato
    """
    mapping = {
        'High':   '11',  # Tomato (red)
        'Medium': '5',   # Banana (yellow)
        'Low':    '2',   # Sage (green)
    }
    return mapping.get(priority, '7')  # Peacock (blue) default


def _parse_date(date_str):
    """
    Parse a date string from LLM output into a datetime object.
    Handles standard formats and relative expressions.
    """
    if not date_str:
        return None

    cleaned = date_str.strip()

    if cleaned.lower() in ('unknown', 'n/a', 'tbd', 'none', 'not specified', ''):
        return None

    formats = [
        '%Y-%m-%d', '%m/%d/%Y', '%d/%m/%Y',
        '%B %d, %Y', '%b %d, %Y',
        '%d %B %Y', '%d %b %Y',
        '%B %d %Y', '%m-%d-%Y',
        '%Y/%m/%d', '%d-%m-%Y',
    ]

    for fmt in formats:
        try:
            return datetime.strptime(cleaned, fmt)
        except ValueError:
            continue

    lower = cleaned.lower()
    today = datetime.now()

    relative_map = {
        'today':              timedelta(days=0),
        'tomorrow':           timedelta(days=1),
        'day after tomorrow': timedelta(days=2),
        'next week':          timedelta(weeks=1),
        'next month':         timedelta(days=30),
        'in two weeks':       timedelta(weeks=2),
        'in 2 weeks':         timedelta(weeks=2),
        'in a week':          timedelta(weeks=1),
        'in a month':         timedelta(days=30),
    }

    for phrase, delta in relative_map.items():
        if phrase in lower:
            return today + delta

    if 'end of week' in lower or 'end of the week' in lower:
        days_until_friday = (4 - today.weekday()) % 7
        return today + timedelta(days=days_until_friday or 7)

    if 'end of month' in lower or 'end of the month' in lower:
        if today.month == 12:
            return today.replace(year=today.year + 1, month=1, day=1) - timedelta(days=1)
        else:
            return today.replace(month=today.month + 1, day=1) - timedelta(days=1)

    return None