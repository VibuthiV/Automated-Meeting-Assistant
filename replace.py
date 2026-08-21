import re

file_path = 'src/app/extractor/page.tsx'

with open(file_path, 'r', encoding='utf-8') as f:
    c = f.read()

c = c.replace('CalendarBlank', 'NotionLogo')
c = c.replace('Calendar Sync', 'Notion Sync')
c = c.replace('calendarSyncDetails', 'notionSyncDetails')
c = c.replace('setCalendarSyncDetails', 'setNotionSyncDetails')
c = c.replace('Google Calendar Sync', 'Notion Sync')
c = c.replace('id: "calendar"', 'id: "notion"')
c = c.replace('calendar:', 'notion:')
c = c.replace("step: 'calendar'", "step: 'notion'")
c = c.replace('step === "calendar"', 'step === "notion"')
c = c.replace("'calendar'", "'notion'")
c = c.replace('"calendar"', '"notion"')
c = c.replace('calendarSync', 'notionSync')
c = c.replace('Google Calendar', 'Notion')
c = c.replace('Calendar', 'Notion')
c = c.replace('calendar_result', 'notion_result')

with open(file_path, 'w', encoding='utf-8') as f:
    f.write(c)

print("Done")
