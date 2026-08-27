"""
Notion Sync — Notion API (Production)
===================================================
Creates Notion Database items for deadlines and action items.
"""

import os
import traceback
from datetime import datetime, timedelta
from dotenv import load_dotenv

load_dotenv()

# Configuration
NOTION_ENABLED = os.getenv('NOTION_ENABLED', 'true').lower() in ('true', '1', 'yes')
DRY_RUN = os.getenv('NOTION_DRY_RUN', 'false').lower() in ('true', '1', 'yes')

def sync_to_notion(insights, socketio=None, meeting_type='corporate'):
    """
    Create Notion database items - selectively filtered by meeting_type.
    """
    meeting_type = (meeting_type or insights.get('meeting_type') or 'corporate').lower().strip()

    result = {
        'message': '',
        'created': [],
        'skipped': [],
        'failed':  [],
    }

    if not NOTION_ENABLED:
        msg = '📅 Notion sync is disabled by configuration.'
        result['message'] = msg
        if socketio:
            socketio.emit('status_update', {
                'step': 'notion', 'message': msg, 'status': 'done',
            })
        return result

    if DRY_RUN:
        print('[Notion] DRY RUN MODE — no items will be created')
        if socketio:
            socketio.emit('status_update', {
                'step': 'notion',
                'message': '🔍 Notion sync running in dry-run mode...',
                'status': 'running',
            })

    api_key = os.getenv('NOTION_API_KEY')
    database_id = os.getenv('NOTION_DATABASE_ID')

    if not api_key or not database_id:
        msg = (
            '⚠️ Notion sync skipped — NOTION_API_KEY or NOTION_DATABASE_ID not found in .env. '
        )
        result['message'] = msg
        if socketio:
            socketio.emit('status_update', {
                'step': 'notion', 'message': msg, 'status': 'error',
            })
        return result

    try:
        from notion_client import Client
        from notion_client.errors import APIResponseError
        notion = Client(auth=api_key)
        try:
            database = notion.databases.retrieve(database_id=database_id)
        except APIResponseError as error:
            if getattr(error, 'code', '') == 'object_not_found':
                raise ValueError(
                    'The configured database was not found or is not shared with '
                    'the "AI meeting extractor" integration. Open the Meeting Tasks '
                    'database, choose Share > Connections, add the integration, then '
                    'copy the database link ID again.'
                ) from error
            raise
        title_property, date_property = _find_database_properties(database)

        print(f'[Notion] Connected to Notion API | Meeting type: {meeting_type}')

        # ── Build the list of items from insights ──
        notion_items = _select_notion_items(insights, meeting_type)

        if not notion_items:
            result['message'] = f'📅 No action items or deadlines found for {meeting_type} meeting'
            if socketio:
                socketio.emit('status_update', {
                    'step': 'notion',
                    'message': result['message'],
                    'status': 'done',
                })
            return result

        total_items = len(notion_items)
        processed = 0

        for item_meta in notion_items:
            processed += 1
            task      = item_meta['title']
            date_str  = item_meta['date']
            label     = item_meta.get('label', 'Event')
            desc_extra = item_meta.get('description', '')

            event_date = _parse_date(date_str)
            if not event_date:
                result['skipped'].append({'title': task, 'reason': f'Unparseable date: "{date_str}"'})
                print(f'[Notion] Skipped (bad date): {task}')
                continue
                
            date_iso = event_date.strftime('%Y-%m-%d')

            properties = {
                title_property: {
                    "title": [
                        {
                            "text": {
                                "content": task
                            }
                        }
                    ]
                },
            }
            if date_property:
                properties[date_property] = {"date": {"start": date_iso}}
            
            blocks = [
                {
                    "object": "block",
                    "type": "paragraph",
                    "paragraph": {
                        "rich_text": [
                            {
                                "type": "text",
                                "text": {
                                    "content": f"Category: {label}\n{desc_extra}"
                                }
                            }
                        ]
                    }
                }
            ]

            if DRY_RUN:
                result['created'].append({
                    'title': task, 'date': date_iso,
                    'type': label, 'dry_run': True,
                })
                print(f'[Notion] [DRY RUN] Would create: {task} → {date_iso}')
            else:
                try:
                    notion.pages.create(
                        parent={"database_id": database_id},
                        properties=properties,
                        children=blocks
                    )
                    result['created'].append({
                        'title': task,
                        'date': date_iso,
                        'type': label,
                    })
                    print(f"[Notion] ✓ Created: {task}")
                except Exception as e:
                    error_str = str(e)
                    result['failed'].append({'title': task, 'error': error_str})
                    print(f"[Notion] ✗ Failed to create: {task} - {error_str}")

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
        error_msg = f'Notion sync error: {str(e)}'
        print(f'[Notion] ERROR: {error_msg}')
        traceback.print_exc()
        result['message'] = f'⚠️ {error_msg}'
        if socketio:
            socketio.emit('status_update', {
                'step': 'notion', 'message': f'⚠️ {error_msg}', 'status': 'error',
            })
        return result


def _select_notion_items(insights: dict, meeting_type: str) -> list:
    """
    Return a flat list of items for the given meeting_type.
    """
    items = []
    
    if meeting_type == 'preplacement':
        company = insights.get('company_name', 'Company')
        for dl in _dict_records(insights, 'deadlines'):
            evt_type = dl.get('event_type', 'other').lower().strip()
            task = dl.get('task', 'Placement Event')
            items.append({
                'title':       f'{company} — {task}' if company else task,
                'date':        dl.get('date', 'not specified'),
                'label':       'PPT Event',
                'description': f'Company: {company}\nEvent type: {evt_type}',
            })
            
    elif meeting_type == 'academic':
        for dl in _dict_records(insights, 'assignment_deadlines'):
            course = insights.get('course_or_event', '')
            task = dl.get('task', 'Assignment')
            items.append({
                'title':       f'{course} — {task}' if course else task,
                'date':        dl.get('date', 'not specified'),
                'label':       'Academic',
                'description': f'Course: {course}\nLecture: {insights.get("lecture_topic","")}',
            })
        for exam in _dict_records(insights, 'exam_dates'):
            topics = ', '.join(exam.get('topics_covered', []))
            items.append({
                'title':       exam.get('exam_name', 'Exam'),
                'date':        exam.get('date', 'not specified'),
                'label':       'Exam',
                'description': f'Topics: {topics}' if topics else '',
            })
            
    elif meeting_type == 'client':
        client = insights.get('client_name', 'Client')
        for step in _dict_records(insights, 'agreed_next_steps'):
            date_str = step.get('date', 'not specified')
            if not date_str or date_str.lower() in ('not specified', 'n/a', 'none', 'unknown', ''):
                continue
            task = step.get('task', 'Client Meeting')
            items.append({
                'title':       f'{client} — {task}' if client else task,
                'date':        date_str,
                'label':       'Client Event',
                'description': f'Client: {client}\nOwner: {step.get("owner","")}',
            })
            
    else:  # corporate (default)
        for dl in _dict_records(insights, 'deadlines'):
            date_str = dl.get('date', 'not specified')
            if not date_str or date_str.lower() in ('not specified', 'n/a', 'none', 'unknown', ''):
                continue
            items.append({
                'title':       dl.get('task', 'Deadline'),
                'date':        date_str,
                'label':       'Deadline',
                'description': f'Assigned to: {dl.get("assigned_to","Unknown")}',
            })
        for ai in _dict_records(insights, 'action_items'):
            date_str = ai.get('due_date', 'not specified')
            if not date_str or date_str.lower() in ('not specified', 'n/a', 'none', 'unknown', ''):
                continue
            items.append({
                'title':       ai.get('task', 'Action Item'),
                'date':        date_str,
                'label':       'Action',
                'description': f'Assigned to: {ai.get("assigned_to","Unknown")}',
            })

    print(f'[Notion] {len(items)} items selected for {meeting_type} meeting')
    return items


def _build_result_message(result):
    parts = []
    if DRY_RUN:
        parts.append("🔍 DRY RUN")
    if result['created']:
        parts.append(f"{len(result['created'])} item(s) created")
    if result['skipped']:
        parts.append(f"{len(result['skipped'])} skipped")
    if result['failed']:
        parts.append(f"{len(result['failed'])} failed")

    if parts:
        prefix = "✅" if not result['failed'] else "⚠️"
        return f"{prefix} Notion sync: {', '.join(parts)}"
    else:
        return '⚠️ Nothing synced — all items had missing/unparseable dates'


def _find_database_properties(database):
    properties = database.get('properties', {})
    title_properties = [
        name for name, value in properties.items()
        if isinstance(value, dict) and value.get('type') == 'title'
    ]
    date_properties = [
        name for name, value in properties.items()
        if isinstance(value, dict) and value.get('type') == 'date'
    ]
    if not title_properties:
        raise ValueError('The Notion database must contain a title property.')
    return title_properties[0], date_properties[0] if date_properties else None


def _dict_records(insights, key):
    records = insights.get(key, [])
    if not isinstance(records, list):
        return []
    return [record for record in records if isinstance(record, dict)]


def _parse_date(date_str):
    if not date_str:
        return None
    cleaned = str(date_str).strip()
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
