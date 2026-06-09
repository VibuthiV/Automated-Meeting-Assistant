"""
Calendar Sync — Google Calendar API
=====================================
Creates Google Calendar events for:
  - Deadlines (extracted by LLM)
  - Action Items (with due dates)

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
from datetime import datetime, timedelta

BASE_DIR         = os.path.dirname(os.path.abspath(__file__))
CREDENTIALS_FILE = os.path.join(BASE_DIR, 'credentials.json')
TOKEN_FILE       = os.path.join(BASE_DIR, 'session', 'calendar_token.json')

SCOPES = ['https://www.googleapis.com/auth/calendar.events']


def sync_to_calendar(insights):
    """
    Create Google Calendar events for deadlines AND action items.

    Args:
        insights: Dict from extractor.py

    Returns:
        dict with keys:
          - message:        overall status string
          - deadlines_added:  list of successfully created deadline titles
          - actions_added:    list of successfully created action item titles
          - skipped:          list of skipped items (unparseable dates)
    """
    deadlines    = insights.get('deadlines', [])
    action_items = insights.get('action_items', [])

    result = {
        'message':         '',
        'deadlines_added': [],
        'actions_added':   [],
        'skipped':         [],
    }

    if not deadlines and not action_items:
        result['message'] = '📅 No deadlines or action items found to sync'
        return result

    # ── Check credentials ────────────────────────────────────
    if not os.path.exists(CREDENTIALS_FILE):
        result['message'] = (
            '⚠️ Calendar sync skipped — credentials.json not found. '
            'See calendar_sync.py for setup instructions.'
        )
        return result

    try:
        from google.oauth2.credentials import Credentials
        from google_auth_oauthlib.flow import InstalledAppFlow
        from google.auth.transport.requests import Request
        from googleapiclient.discovery import build

        # ── Authenticate ─────────────────────────────────────
        creds = None
        if os.path.exists(TOKEN_FILE):
            creds = Credentials.from_authorized_user_file(TOKEN_FILE, SCOPES)

        if not creds or not creds.valid:
            if creds and creds.expired and creds.refresh_token:
                creds.refresh(Request())
            else:
                flow = InstalledAppFlow.from_client_secrets_file(
                    CREDENTIALS_FILE, SCOPES
                )
                creds = flow.run_local_server(port=0)

            os.makedirs(os.path.dirname(TOKEN_FILE), exist_ok=True)
            with open(TOKEN_FILE, 'w') as f:
                f.write(creds.to_json())

        service = build('calendar', 'v3', credentials=creds)
        today_str = datetime.now().strftime('%B %d, %Y')

        # ── Create Deadline Events ───────────────────────────
        for deadline in deadlines:
            task     = deadline.get('task', 'Meeting Deadline')
            date_str = deadline.get('date', '')
            assigned = deadline.get('assigned_to', 'Unknown')
            priority = deadline.get('priority', 'medium').capitalize()

            event_date = _parse_date(date_str)
            if not event_date:
                result['skipped'].append(f'[Deadline] {task} — unparseable date: "{date_str}"')
                print(f"[Calendar] Skipped deadline (bad date): {task}")
                continue

            event = {
                'summary': f'📅 [Deadline] {task}',
                'description': (
                    f'Deadline extracted from meeting on {today_str}\n'
                    f'Assigned to: {assigned}\n'
                    f'Priority: {priority}\n\n'
                    f'Auto-created by AI Meeting Automator'
                ),
                'start': {'date': event_date.strftime('%Y-%m-%d')},
                'end':   {'date': event_date.strftime('%Y-%m-%d')},
                'colorId': _priority_color(priority),
                'reminders': {
                    'useDefault': False,
                    'overrides': [
                        {'method': 'popup', 'minutes': 1440},  # 1 day before
                        {'method': 'popup', 'minutes': 60},    # 1 hour before
                        {'method': 'email', 'minutes': 1440},  # email 1 day before
                    ],
                },
            }

            service.events().insert(calendarId='primary', body=event).execute()
            result['deadlines_added'].append(task)
            print(f"[Calendar] ✓ Deadline: {task} → {event_date.strftime('%Y-%m-%d')}")

        # ── Create Action Item Events ────────────────────────
        for item in action_items:
            task     = item.get('task', 'Action Item')
            date_str = item.get('due_date', '')
            assigned = item.get('assigned_to', 'Unknown')
            priority = item.get('priority', 'medium').capitalize()

            # Skip if no due date at all
            if not date_str or date_str.lower() in (
                'not specified', 'n/a', 'none', 'unknown', ''
            ):
                result['skipped'].append(f'[Action] {task} — no due date')
                print(f"[Calendar] Skipped action item (no date): {task}")
                continue

            event_date = _parse_date(date_str)
            if not event_date:
                result['skipped'].append(
                    f'[Action] {task} — unparseable date: "{date_str}"'
                )
                print(f"[Calendar] Skipped action item (bad date): {task}")
                continue

            event = {
                'summary': f'✅ [Action] {task}',
                'description': (
                    f'Action item from meeting on {today_str}\n'
                    f'Assigned to: {assigned}\n'
                    f'Priority: {priority}\n\n'
                    f'Auto-created by AI Meeting Automator'
                ),
                'start': {'date': event_date.strftime('%Y-%m-%d')},
                'end':   {'date': event_date.strftime('%Y-%m-%d')},
                'colorId': _priority_color(priority),
                'reminders': {
                    'useDefault': False,
                    'overrides': [
                        {'method': 'popup', 'minutes': 1440},
                        {'method': 'popup', 'minutes': 60},
                    ],
                },
            }

            service.events().insert(calendarId='primary', body=event).execute()
            result['actions_added'].append(task)
            print(f"[Calendar] ✓ Action item: {task} → {event_date.strftime('%Y-%m-%d')}")

        # ── Build result message ─────────────────────────────
        parts = []
        if result['deadlines_added']:
            parts.append(f"{len(result['deadlines_added'])} deadline(s)")
        if result['actions_added']:
            parts.append(f"{len(result['actions_added'])} action item(s)")
        if result['skipped']:
            parts.append(f"{len(result['skipped'])} skipped")

        if parts:
            result['message'] = f"✅ Synced to Google Calendar: {', '.join(parts)}"
        else:
            result['message'] = '⚠️ Nothing synced — all items had missing/unparseable dates'

        return result

    except Exception as e:
        print(f"[Calendar] Error: {e}")
        result['message'] = f'⚠️ Calendar sync failed: {str(e)}'
        return result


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