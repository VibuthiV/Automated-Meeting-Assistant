"""
Reporter — PDF + Word (.docx) Generation
==========================================
Generates beautifully formatted meeting reports in both PDF and Word formats.
Reports include all extracted insights and the full transcript.
Files are saved to the /reports/ directory.

Updated to handle new extractor fields:
  - meeting_summary (string)
  - participants (list of strings)
  - risks_mentioned (list of dicts: risk, raised_by)
  - decisions (list of dicts: decision, made_by, impact)
  - key_topics (list of dicts: topic, summary)
  - follow_ups (list of dicts: topic, owner, suggested_date)
  - action_items (list of dicts: task, assigned_to, due_date, status)
  - deadlines (list of dicts: task, date, assigned_to, priority)
"""

import os
from datetime import datetime

# ── PDF generation (ReportLab) ──
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import cm
from reportlab.lib.colors import HexColor
from reportlab.lib.enums import TA_LEFT
from reportlab.platypus import (
    SimpleDocTemplate, Paragraph, Spacer, HRFlowable,
)

# ── Word generation (python-docx) ──
from docx import Document
from docx.shared import Pt, RGBColor
from docx.enum.text import WD_ALIGN_PARAGRAPH

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
REPORTS_DIR = os.path.join(BASE_DIR, 'reports')


# ══════════════════════════════════════════════════════════════
# PDF GENERATION
# ══════════════════════════════════════════════════════════════

def generate_pdf(insights, transcript, timestamp):
    os.makedirs(REPORTS_DIR, exist_ok=True)
    filename = f'meeting_report_{timestamp}.pdf'
    filepath = os.path.join(REPORTS_DIR, filename)

    doc = SimpleDocTemplate(
        filepath,
        pagesize=A4,
        rightMargin=2 * cm,
        leftMargin=2 * cm,
        topMargin=2 * cm,
        bottomMargin=2 * cm,
    )

    styles = getSampleStyleSheet()

    title_style = ParagraphStyle(
        'ReportTitle',
        parent=styles['Title'],
        fontSize=24,
        textColor=HexColor('#1e293b'),
        spaceAfter=4,
        leading=28,
    )
    subtitle_style = ParagraphStyle(
        'ReportSubtitle',
        parent=styles['Normal'],
        fontSize=10,
        textColor=HexColor('#64748b'),
        spaceAfter=20,
    )
    heading_style = ParagraphStyle(
        'SectionHeading',
        parent=styles['Heading2'],
        fontSize=14,
        textColor=HexColor('#6366f1'),
        spaceBefore=18,
        spaceAfter=8,
        leading=18,
    )
    body_style = ParagraphStyle(
        'BodyText',
        parent=styles['Normal'],
        fontSize=10,
        textColor=HexColor('#334155'),
        leading=15,
        spaceAfter=4,
    )
    summary_style = ParagraphStyle(
        'SummaryText',
        parent=styles['Normal'],
        fontSize=11,
        textColor=HexColor('#1e293b'),
        leading=16,
        spaceAfter=8,
        backColor=HexColor('#f8fafc'),
        borderPad=6,
    )
    transcript_style = ParagraphStyle(
        'TranscriptText',
        parent=styles['Normal'],
        fontSize=9,
        textColor=HexColor('#475569'),
        leading=13,
        spaceAfter=6,
    )

    elements = []

    # ── Title block ──────────────────────────────────────────
    meeting_date = datetime.now().strftime('%B %d, %Y at %I:%M %p')
    elements.append(Paragraph('Meeting Report', title_style))
    orig_lang = insights.get('_original_language')
    lang_suffix = f" | Original Language: {orig_lang.upper()}" if orig_lang and orig_lang != 'en' and orig_lang != 'unknown' else ""
    elements.append(Paragraph(
        f'Generated on {meeting_date} | AI Meeting Automator{lang_suffix}',
        subtitle_style,
    ))
    elements.append(HRFlowable(
        width='100%', thickness=1.5, color=HexColor('#e2e8f0'),
    ))
    elements.append(Spacer(1, 14))

    # ── Section: Meeting Summary (NEW) ───────────────────────
    summary = insights.get('meeting_summary', '')
    if summary and summary != 'Summary not available':
        elements.append(Paragraph('📋 Meeting Summary', heading_style))
        elements.append(Paragraph(_safe(summary), summary_style))
        elements.append(Spacer(1, 8))

    # ── Section: Participants (NEW) ──────────────────────────
    participants = insights.get('participants', [])
    if participants:
        elements.append(Paragraph('👥 Participants', heading_style))
        elements.append(Paragraph(
            '  •  '.join([_safe(p) for p in participants]),
            body_style,
        ))
        elements.append(Spacer(1, 8))

    # ── Section: Deadlines ───────────────────────────────────
    deadlines = insights.get('deadlines', [])
    if deadlines:
        elements.append(Paragraph('📅 Deadlines', heading_style))
        for d in deadlines:
            task     = _safe(d.get('task', 'N/A'))
            date     = _safe(d.get('date', 'TBD'))
            person   = _safe(d.get('assigned_to', 'Unknown'))
            priority = _safe(d.get('priority', 'medium')).capitalize()
            elements.append(Paragraph(
                f'• <b>{task}</b>  —  Due: {date}  —  '
                f'Assigned to: {person}  —  Priority: {priority}',
                body_style,
            ))
        elements.append(Spacer(1, 8))

    # ── Section: Action Items ────────────────────────────────
    action_items = insights.get('action_items', [])
    if action_items:
        elements.append(Paragraph('✅ Action Items', heading_style))
        for item in action_items:
            task     = _safe(item.get('task', 'N/A'))
            person   = _safe(item.get('assigned_to', 'Unknown'))
            due      = _safe(item.get('due_date', 'Not specified'))   # updated key
            priority = _safe(item.get('priority', 'medium')).capitalize()
            elements.append(Paragraph(
                f'• <b>{task}</b>  —  Assigned to: {person}  —  '
                f'Due: {due}  —  Priority: {priority}',
                body_style,
            ))
        elements.append(Spacer(1, 8))

    # ── Section: Decisions Made ──────────────────────────────
    decisions = insights.get('decisions', [])
    if decisions:
        elements.append(Paragraph('🎯 Decisions Made', heading_style))
        for d in decisions:
            # Now a dict: {decision, made_by, impact}
            if isinstance(d, dict):
                decision = _safe(d.get('decision', 'N/A'))
                made_by  = _safe(d.get('made_by', 'Unknown'))
                impact   = _safe(d.get('impact', ''))
                text = f'• <b>{decision}</b>  —  By: {made_by}'
                if impact:
                    text += f'  —  Impact: {impact}'
                elements.append(Paragraph(text, body_style))
            else:
                elements.append(Paragraph(f'• {_safe(str(d))}', body_style))
        elements.append(Spacer(1, 8))

    # ── Section: Key Topics ──────────────────────────────────
    key_topics = insights.get('key_topics', [])
    if key_topics:
        elements.append(Paragraph('📌 Key Topics', heading_style))
        for t in key_topics:
            # Now a dict: {topic, summary}
            if isinstance(t, dict):
                topic   = _safe(t.get('topic', 'N/A'))
                summary = _safe(t.get('summary', ''))
                text = f'• <b>{topic}</b>'
                if summary:
                    text += f'  —  {summary}'
                elements.append(Paragraph(text, body_style))
            else:
                elements.append(Paragraph(f'• {_safe(str(t))}', body_style))
        elements.append(Spacer(1, 8))

    # ── Section: Follow-ups ──────────────────────────────────
    follow_ups = insights.get('follow_ups', [])
    if follow_ups:
        elements.append(Paragraph('🔄 Follow-ups', heading_style))
        for f in follow_ups:
            if isinstance(f, dict):
                # New keys: topic, owner, suggested_date
                topic  = _safe(f.get('topic',  f.get('item', 'N/A')))
                owner  = _safe(f.get('owner',  f.get('responsible', 'Unknown')))
                date   = _safe(f.get('suggested_date', 'Not specified'))
                elements.append(Paragraph(
                    f'• <b>{topic}</b>  —  Owner: {owner}  —  Date: {date}',
                    body_style,
                ))
            else:
                elements.append(Paragraph(f'• {_safe(str(f))}', body_style))
        elements.append(Spacer(1, 8))

    # ── Section: Risks Mentioned (NEW) ──────────────────────
    risks = insights.get('risks_mentioned', [])
    if risks:
        elements.append(Paragraph('⚠️ Risks Mentioned', heading_style))
        for r in risks:
            if isinstance(r, dict):
                risk      = _safe(r.get('risk', 'N/A'))
                raised_by = _safe(r.get('raised_by', 'Unknown'))
                elements.append(Paragraph(
                    f'• <b>{risk}</b>  —  Raised by: {raised_by}',
                    body_style,
                ))
            else:
                elements.append(Paragraph(f'• {_safe(str(r))}', body_style))
        elements.append(Spacer(1, 8))

    # ── Section: Full Transcript ─────────────────────────────
    elements.append(HRFlowable(
        width='100%', thickness=1, color=HexColor('#e2e8f0'),
    ))
    elements.append(Spacer(1, 8))
    elements.append(Paragraph('📝 Full Transcript', heading_style))
    words = transcript.split()
    chunk_size = 200
    for i in range(0, len(words), chunk_size):
        chunk = ' '.join(words[i:i + chunk_size])
        elements.append(Paragraph(_safe(chunk), transcript_style))

    doc.build(elements)
    print(f"[Reporter] PDF saved: {filepath}")
    return filepath


# ══════════════════════════════════════════════════════════════
# WORD (.docx) GENERATION
# ══════════════════════════════════════════════════════════════

def generate_docx(insights, transcript, timestamp):
    os.makedirs(REPORTS_DIR, exist_ok=True)
    filename = f'meeting_report_{timestamp}.docx'
    filepath = os.path.join(REPORTS_DIR, filename)

    doc = Document()

    style = doc.styles['Normal']
    font = style.font
    font.name = 'Calibri'
    font.size = Pt(11)
    font.color.rgb = RGBColor(0x33, 0x41, 0x55)

    # ── Title ────────────────────────────────────────────────
    title = doc.add_heading('Meeting Report', level=0)
    title.alignment = WD_ALIGN_PARAGRAPH.LEFT
    for run in title.runs:
        run.font.color.rgb = RGBColor(0x1E, 0x29, 0x3B)

    meeting_date = datetime.now().strftime('%B %d, %Y at %I:%M %p')
    meta = doc.add_paragraph()
    orig_lang = insights.get('_original_language')
    lang_suffix = f" | Original Language: {orig_lang.upper()}" if orig_lang and orig_lang != 'en' and orig_lang != 'unknown' else ""
    meta_run = meta.add_run(
        f'Generated on {meeting_date} | AI Meeting Automator{lang_suffix}'
    )
    meta_run.font.size = Pt(10)
    meta_run.font.color.rgb = RGBColor(0x64, 0x74, 0x8B)
    doc.add_paragraph('─' * 70)

    # ── Section: Meeting Summary (NEW) ───────────────────────
    summary = insights.get('meeting_summary', '')
    if summary and summary != 'Summary not available':
        h = doc.add_heading('📋 Meeting Summary', level=1)
        for run in h.runs:
            run.font.color.rgb = RGBColor(0x1E, 0x29, 0x3B)
        p = doc.add_paragraph(summary)
        for run in p.runs:
            run.font.size = Pt(11)

    # ── Section: Participants (NEW) ──────────────────────────
    participants = insights.get('participants', [])
    if participants:
        h = doc.add_heading('👥 Participants', level=1)
        for run in h.runs:
            run.font.color.rgb = RGBColor(0x06, 0xB6, 0xD4)
        doc.add_paragraph('  •  '.join(str(participant) for participant in participants))

    # ── Section: Deadlines ───────────────────────────────────
    deadlines = insights.get('deadlines', [])
    if deadlines:
        h = doc.add_heading('📅 Deadlines', level=1)
        for run in h.runs:
            run.font.color.rgb = RGBColor(0x63, 0x66, 0xF1)
        for d in deadlines:
            p = doc.add_paragraph(style='List Bullet')
            p.add_run(str(d.get('task', 'N/A'))).bold = True
            p.add_run(
                f'  —  Due: {d.get("date", "TBD")}'
                f'  —  Assigned to: {d.get("assigned_to", "Unknown")}'
                f'  —  Priority: {str(d.get("priority", "medium")).capitalize()}'
            )

    # ── Section: Action Items ────────────────────────────────
    action_items = insights.get('action_items', [])
    if action_items:
        h = doc.add_heading('✅ Action Items', level=1)
        for run in h.runs:
            run.font.color.rgb = RGBColor(0x10, 0xB9, 0x81)
        for item in action_items:
            p = doc.add_paragraph(style='List Bullet')
            p.add_run(str(item.get('task', 'N/A'))).bold = True
            p.add_run(
                f'  —  Assigned to: {item.get("assigned_to", "Unknown")}'
                f'  —  Due: {item.get("due_date", "Not specified")}'   # updated key
                f'  —  Priority: {str(item.get("priority", "medium")).capitalize()}'
            )

    # ── Section: Decisions Made ──────────────────────────────
    decisions = insights.get('decisions', [])
    if decisions:
        h = doc.add_heading('🎯 Decisions Made', level=1)
        for run in h.runs:
            run.font.color.rgb = RGBColor(0xF5, 0x9E, 0x0B)
        for d in decisions:
            p = doc.add_paragraph(style='List Bullet')
            if isinstance(d, dict):
                p.add_run(str(d.get('decision', 'N/A'))).bold = True
                p.add_run(
                    f'  —  By: {d.get("made_by", "Unknown")}'
                    + (f'  —  Impact: {d.get("impact", "")}' if d.get('impact') else '')
                )
            else:
                p.add_run(str(d))

    # ── Section: Key Topics ──────────────────────────────────
    key_topics = insights.get('key_topics', [])
    if key_topics:
        h = doc.add_heading('📌 Key Topics', level=1)
        for run in h.runs:
            run.font.color.rgb = RGBColor(0x06, 0xB6, 0xD4)
        for t in key_topics:
            p = doc.add_paragraph(style='List Bullet')
            if isinstance(t, dict):
                p.add_run(str(t.get('topic', 'N/A'))).bold = True
                if t.get('summary'):
                    p.add_run(f'  —  {t.get("summary")}')
            else:
                p.add_run(str(t))

    # ── Section: Follow-ups ──────────────────────────────────
    follow_ups = insights.get('follow_ups', [])
    if follow_ups:
        h = doc.add_heading('🔄 Follow-ups', level=1)
        for run in h.runs:
            run.font.color.rgb = RGBColor(0x8B, 0x5C, 0xF6)
        for f in follow_ups:
            p = doc.add_paragraph(style='List Bullet')
            if isinstance(f, dict):
                # Support both old keys and new keys
                topic = str(f.get('topic', f.get('item', 'N/A')))
                owner = str(f.get('owner', f.get('responsible', 'Unknown')))
                date  = str(f.get('suggested_date', 'Not specified'))
                p.add_run(topic).bold = True
                p.add_run(f'  —  Owner: {owner}  —  Date: {date}')
            else:
                p.add_run(str(f))

    # ── Section: Risks Mentioned (NEW) ──────────────────────
    risks = insights.get('risks_mentioned', [])
    if risks:
        h = doc.add_heading('⚠️ Risks Mentioned', level=1)
        for run in h.runs:
            run.font.color.rgb = RGBColor(0xEF, 0x44, 0x44)
        for r in risks:
            p = doc.add_paragraph(style='List Bullet')
            if isinstance(r, dict):
                p.add_run(str(r.get('risk', 'N/A'))).bold = True
                p.add_run(f'  —  Raised by: {r.get("raised_by", "Unknown")}')
            else:
                p.add_run(str(r))

    # ── Section: Full Transcript ─────────────────────────────
    doc.add_paragraph('─' * 70)
    h = doc.add_heading('📝 Full Transcript', level=1)
    for run in h.runs:
        run.font.color.rgb = RGBColor(0x47, 0x55, 0x69)
    transcript_para = doc.add_paragraph(transcript)
    for run in transcript_para.runs:
        run.font.size = Pt(9)
        run.font.color.rgb = RGBColor(0x47, 0x55, 0x69)

    doc.save(filepath)
    print(f"[Reporter] DOCX saved: {filepath}")
    return filepath


# ── Utility ──────────────────────────────────────────────────

def _safe(text):
    """Escape XML-unsafe characters for ReportLab Paragraphs."""
    if not isinstance(text, str):
        text = str(text)
    return (
        text
        .replace('&', '&amp;')
        .replace('<', '&lt;')
        .replace('>', '&gt;')
    )