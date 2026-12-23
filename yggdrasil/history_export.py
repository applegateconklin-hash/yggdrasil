"""Write a complete, portable resident-history workbook using the standard library."""

import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from xml.sax.saxutils import escape
from zipfile import ZIP_DEFLATED, ZipFile


SHEETS = {
    "events": "Action History", "decisions": "Decisions", "artifacts": "Creations and Journals",
    "artifact_versions": "Creation Versions", "reading_progress": "Reading Progress",
    "reading_notes": "Reading Notes", "ia_history": "Archive Reading History",
    "ia_bookmarks": "Reading Bookmarks", "memories": "Memories",
    "cognitive_exposures": "Memory Exposures", "intentions": "Projects",
    "intention_steps": "Project Steps", "offerings": "Crafting and Offerings",
    "messages": "Conversations", "mail": "Correspondence", "world": "World State",
    "world_metadata": "World Metadata", "actors": "Resident Metadata",
    "prospective_intentions": "Prospective Intention Records",
    "prospective_revisions": "Prospective Revision Records",
    "prospective_retrievals": "Prospective Retrieval Records",
    "associations": "Personal Significance Records",
    "association_revisions": "Association Revision Records",
    "association_links": "Association Relationship Records",
    "association_retrievals": "Association Retrieval Records",
}

EVENT_KEYS = {
    "events": "id", "decisions": "event_id", "artifacts": "updated_event",
    "artifact_versions": "event_id", "memories": "event_id",
    "cognitive_exposures": "event_id", "reading_progress": "updated_event",
    "ia_history": "event", "ia_notes": "event", "messages": "event_id",
    "mail": "event_id", "intentions": "updated_event",
    "intention_steps": "updated_event", "offerings": "claimed_event",
    "world_items": "updated_event", "local_passages": "first_event",
    "profile_history": "event_id", "actors": "created_event",
    "cognitive_memory_index": "source_event", "companion_interactions": "event_id",
    "discovered_places": "event_id", "event_witnesses": "event_id",
    "foundry_deliveries": "event_id", "harvested": "event_id",
    "ia_bookmarks": "event", "ia_jobs": "event", "library_works": "event_id",
    "proposals": "review_event", "visits": "entered_event",
    "prospective_intentions": "source_event", "prospective_revisions": "event_id",
    "prospective_retrievals": "event_id",
    "associations": "source_event", "association_revisions": "event_id",
    "association_links": "source_event", "association_retrievals": "event_id",
}

EVENT_HEAD = "e.id AS event_id, d.id AS decision_id, e.utc AS utc, e.tick AS tick, (SELECT world_id FROM world_metadata WHERE id=1) AS world_id, "
EVENT_JOIN = " FROM events e LEFT JOIN decisions d ON d.event_id=e.id "
FOCUSED = [
    ("Personal Significance", "SELECT " + EVENT_HEAD +
     "a.id AS association_id,a.actor,a.subject_type,a.subject_id,a.source_kind,a.original_wording,"
     "a.current_wording,a.current_reason,a.uncertain,a.disposition,a.created_utc,a.created_tick "
     "FROM associations a JOIN events e ON e.id=a.source_event LEFT JOIN decisions d ON d.event_id=e.id ORDER BY a.id"),
    ("Association Revisions", "SELECT " + EVENT_HEAD +
     "r.association_id,r.operation,r.wording,r.reason,r.uncertain,r.disposition,r.source_kind "
     "FROM association_revisions r JOIN events e ON e.id=r.event_id "
     "LEFT JOIN decisions d ON d.event_id=e.id ORDER BY r.id"),
    ("Association Relationships", "SELECT " + EVENT_HEAD +
     "l.association_id,l.related_type,l.related_id,l.active,l.retired_event "
     "FROM association_links l JOIN events e ON e.id=l.source_event "
     "LEFT JOIN decisions d ON d.event_id=e.id ORDER BY l.association_id,l.related_type,l.related_id"),
    ("Association Retrievals", "SELECT " + EVENT_HEAD +
     "r.association_id,r.cue,r.score,r.reason,r.selected,r.included,r.selected_action "
     "FROM association_retrievals r JOIN events e ON e.id=r.event_id "
     "LEFT JOIN decisions d ON d.event_id=e.id ORDER BY r.id"),
    ("Association Exposures", "SELECT " + EVENT_HEAD +
     "r.association_id,r.cue,r.score,r.selected_action "
     "FROM association_retrievals r JOIN events e ON e.id=r.event_id "
     "LEFT JOIN decisions d ON d.event_id=e.id WHERE r.included=1 ORDER BY r.id"),
    ("Released Associations", "SELECT " + EVENT_HEAD +
     "r.association_id,r.wording,r.reason,r.uncertain,r.disposition "
     "FROM association_revisions r JOIN events e ON e.id=r.event_id "
     "LEFT JOIN decisions d ON d.event_id=e.id WHERE r.operation='release' ORDER BY r.id"),
    ("Object Provenance", "SELECT " + EVENT_HEAD +
     "w.id AS object_id,w.actor AS recorded_actor,w.kind,w.asset,w.title,w.text,w.x,w.y,"
     "w.event_id AS creation_event_id,w.updated_event "
     "FROM world_items w JOIN events e ON e.id=w.event_id "
     "LEFT JOIN decisions d ON d.event_id=e.id ORDER BY w.event_id,w.id"),
    ("Related Intentions", "SELECT " + EVENT_HEAD +
     "l.association_id,l.related_id AS intention_id,p.current_wording,i.status,l.active "
     "FROM association_links l JOIN prospective_intentions p ON l.related_type='project' "
     "AND l.related_id=CAST(p.id AS TEXT) JOIN intentions i ON i.id=p.id "
     "JOIN events e ON e.id=l.source_event LEFT JOIN decisions d ON d.event_id=e.id "
     "ORDER BY l.association_id,p.id"),
    ("Intentions", "SELECT " + EVENT_HEAD +
     "p.id AS intention_id,p.actor,p.source_kind,p.original_wording,p.current_wording,p.trigger_text,"
     "i.status,p.created_utc,p.created_tick,p.related_intention "
     "FROM prospective_intentions p JOIN intentions i ON i.id=p.id JOIN events e ON e.id=p.source_event "
     "LEFT JOIN decisions d ON d.event_id=e.id ORDER BY p.id"),
    ("Intention Revisions", "SELECT " + EVENT_HEAD +
     "r.intention_id,r.operation,r.wording,r.trigger_text,r.status,r.defer_until,r.evidence_event,r.related_intention "
     "FROM prospective_revisions r JOIN events e ON e.id=r.event_id LEFT JOIN decisions d ON d.event_id=e.id ORDER BY r.id"),
    ("Trigger Matches", "SELECT " + EVENT_HEAD +
     "r.intention_id,r.trigger_match,r.score,r.reason,r.selected,r.included "
     "FROM prospective_retrievals r JOIN events e ON e.id=r.event_id LEFT JOIN decisions d ON d.event_id=e.id "
     "WHERE r.trigger_match!='' ORDER BY r.id"),
    ("Intention Retrievals", "SELECT " + EVENT_HEAD +
     "r.intention_id,r.eligible,r.selected,r.included,r.score,r.reason,r.trigger_match,r.selected_action "
     "FROM prospective_retrievals r JOIN events e ON e.id=r.event_id LEFT JOIN decisions d ON d.event_id=e.id ORDER BY r.id"),
    ("Intention Exposures", "SELECT " + EVENT_HEAD +
     "r.intention_id,r.score,r.trigger_match,r.selected_action "
     "FROM prospective_retrievals r JOIN events e ON e.id=r.event_id LEFT JOIN decisions d ON d.event_id=e.id "
     "WHERE r.included=1 ORDER BY r.id"),
    ("Deferrals", "SELECT " + EVENT_HEAD +
     "r.intention_id,r.wording,r.defer_until,r.status "
     "FROM prospective_revisions r JOIN events e ON e.id=r.event_id LEFT JOIN decisions d ON d.event_id=e.id "
     "WHERE r.operation='defer' ORDER BY r.id"),
    ("Abandonments", "SELECT " + EVENT_HEAD +
     "r.intention_id,r.wording,r.status,r.related_intention "
     "FROM prospective_revisions r JOIN events e ON e.id=r.event_id LEFT JOIN decisions d ON d.event_id=e.id "
     "WHERE r.operation IN ('abandon','replaced') ORDER BY r.id"),
    ("Completion Evidence", "SELECT " + EVENT_HEAD +
     "r.intention_id,r.wording,r.evidence_event,r.status "
     "FROM prospective_revisions r JOIN events e ON e.id=r.event_id LEFT JOIN decisions d ON d.event_id=e.id "
     "WHERE r.operation='complete' ORDER BY r.id"),
    ("Reconsideration History", "SELECT " + EVENT_HEAD +
     "r.intention_id,r.operation,r.wording,r.status,r.related_intention "
     "FROM prospective_revisions r JOIN events e ON e.id=r.event_id LEFT JOIN decisions d ON d.event_id=e.id "
     "WHERE r.operation NOT IN ('create','replace') ORDER BY r.id"),
    ("Event History", "SELECT " + EVENT_HEAD + "e.origin,e.kind,e.summary,e.details" + EVENT_JOIN + "ORDER BY e.id"),
    ("Decision Timeline", "SELECT " + EVENT_HEAD + "d.model,e.kind,e.summary,e.details" +
     " FROM decisions d JOIN events e ON e.id=d.event_id ORDER BY e.id"),
    ("Journal Entries", "SELECT " + EVENT_HEAD + "v.artifact,v.author,v.title,v.body,v.folder,v.shared" +
     " FROM artifact_versions v JOIN events e ON e.id=v.event_id LEFT JOIN decisions d ON d.event_id=e.id "
     "WHERE v.kind='reflect' UNION ALL SELECT " + EVENT_HEAD +
     "a.id AS artifact,NULL AS author,a.title,a.body,a.folder,a.shared "
     "FROM artifacts a JOIN events e ON e.id=a.updated_event LEFT JOIN decisions d ON d.event_id=e.id "
     "WHERE a.kind='reflect' AND NOT EXISTS(SELECT 1 FROM artifact_versions v WHERE v.artifact=a.id) "
     "ORDER BY event_id"),
    ("Memory History", "SELECT " + EVENT_HEAD + "m.id AS memory_id,m.kind,m.content" +
     " FROM memories m JOIN events e ON e.id=m.event_id LEFT JOIN decisions d ON d.event_id=e.id ORDER BY e.id,m.id"),
    ("Memory Retrievals", "SELECT " + EVENT_HEAD +
     "r.value AS retrieved_source_event_id,m.id AS memory_id,m.kind,m.content" +
     " FROM events e JOIN json_each(e.details,'$.recalled_source_events') r "
     "LEFT JOIN decisions d ON d.event_id=e.id LEFT JOIN memories m ON m.event_id=r.value "
     "ORDER BY e.id,r.key,m.id"),
    ("Reading History", "SELECT " + EVENT_HEAD + "e.kind,e.summary,e.details" + EVENT_JOIN +
     "WHERE e.kind IN ('read','read_unread','next_page','previous_page','open_bookmark','read_welcome_letter') ORDER BY e.id"),
    ("Archive Passages", "SELECT " + EVENT_HEAD + "h.book,h.page,h.digest" +
     " FROM ia_history h JOIN events e ON e.id=h.event LEFT JOIN decisions d ON d.event_id=e.id ORDER BY e.id"),
    ("Conversation History", "SELECT " + EVENT_HEAD + "m.id AS message_id,m.speaker,m.body,m.pending,m.reply_to" +
     " FROM messages m JOIN events e ON e.id=m.event_id LEFT JOIN decisions d ON d.event_id=e.id ORDER BY e.id,m.id"),
    ("Correspondence History", "SELECT " + EVENT_HEAD +
     "m.id AS mail_id,m.sender,m.recipient,m.thread,m.reply_to,m.kind,m.body,m.artifact,m.sent,m.received" +
     " FROM mail m JOIN events e ON e.id=m.event_id LEFT JOIN decisions d ON d.event_id=e.id ORDER BY e.id,m.id"),
    ("Project History", "SELECT " + EVENT_HEAD +
     "s.id AS step_id,s.intention,s.actor,s.description,s.expected_choice,s.status,s.created_event,s.evidence_event" +
     " FROM intention_steps s JOIN events e ON e.id=s.updated_event LEFT JOIN decisions d ON d.event_id=e.id ORDER BY e.id,s.id"),
    ("Crafting History", "SELECT " + EVENT_HEAD + "e.kind,e.summary,e.details" + EVENT_JOIN +
     "WHERE e.kind IN ('craft','harvest','make','stock','offer','claim') ORDER BY e.id"),
    ("Object Interactions", "SELECT " + EVENT_HEAD + "e.kind,e.summary,e.details" + EVENT_JOIN +
     "WHERE e.kind IN ('inspect','open','browse','craft','harvest','plant','place','observe') ORDER BY e.id"),
    ("Movement History", "SELECT " + EVENT_HEAD + "e.kind,e.summary,e.details" + EVENT_JOIN +
     "WHERE e.kind IN ('move','resident_arrived') ORDER BY e.id"),
    ("Model Performance", "SELECT " + EVENT_HEAD +
     "json_extract(e.details,'$.model') AS model,"
     "json_extract(e.details,'$.metrics.prompt_eval_count') AS prompt_tokens,"
     "json_extract(e.details,'$.metrics.eval_count') AS output_tokens,"
     "json_extract(e.details,'$.metrics.total_duration') AS total_duration_ns,"
     "json_extract(e.details,'$.metrics.eval_duration') AS output_duration_ns,e.kind" + EVENT_JOIN +
     "WHERE json_type(e.details,'$.metrics') IS NOT NULL ORDER BY e.id"),
    ("Errors and Rejections", "SELECT " + EVENT_HEAD + "e.origin,e.kind,e.summary,e.details" + EVENT_JOIN +
     "WHERE e.kind IN ('rejected','malformed','inference_error','internal_error','archive_unavailable') "
     "OR e.kind LIKE '%error%' ORDER BY e.id"),
]


def _cell(value):
    if value is None:
        return '<c t="inlineStr"><is><t></t></is></c>'
    if isinstance(value, bytes):
        value = value.hex()
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return f'<c><v>{value}</v></c>'
    value = str(value)
    value = ''.join(char for char in value if char in '\t\n\r' or ord(char) >= 32)
    # Excel limits one cell to 32,767 characters. Keep the source text intact in
    # an adjacent continuation row when a value exceeds that limit.
    return '<c t="inlineStr"><is><t xml:space="preserve">' + escape(value) + '</t></is></c>'


def _rows(db, table, world_id, event_links, decision_links, artifact_links, memory_links):
    quoted = '"' + table.replace('"', '""') + '"'
    cursor = db.execute(f'SELECT * FROM {quoted}')
    columns = [column[0] for column in cursor.description]
    yield ['related_event_id', 'related_decision_id', 'related_utc', 'related_tick', 'world_id', *columns]
    key = EVENT_KEYS.get(table)
    key_index = columns.index(key) if key in columns else None
    artifact_index = columns.index('artifact') if table == 'reading_notes' else None
    memory_index = columns.index('memory_id') if table in {'memory_terms', 'memory_owners'} else None
    for row in cursor:
        event_id = (row[key_index] if key_index is not None else
                    artifact_links.get(row[artifact_index]) if artifact_index is not None else
                    memory_links.get(row[memory_index]) if memory_index is not None else None)
        utc, tick = event_links.get(event_id, (None, None))
        yield (event_id, decision_links.get(event_id), utc, tick, world_id, *row)


def _query(db, sql):
    cursor = db.execute(sql)
    yield [column[0] for column in cursor.description]
    yield from cursor


def _overview(db):
    event = db.execute('SELECT id,utc FROM events ORDER BY id DESC LIMIT 1').fetchone()
    event_id, event_utc = event if event else (None, None)
    state = json.loads(db.execute('SELECT state FROM world WHERE id=1').fetchone()[0])
    world_id = db.execute('SELECT world_id FROM world_metadata WHERE id=1').fetchone()[0]
    yield ('event_id', 'decision_id', 'utc', 'world_id', 'field', 'value')
    yield (event_id, None, event_utc, world_id, 'schema_version', db.execute('PRAGMA user_version').fetchone()[0])
    for key, value in state.items():
        yield (event_id, None, event_utc, world_id, 'world.' + key,
               json.dumps(value, ensure_ascii=False) if isinstance(value, (dict, list)) else value)
    metadata = db.execute('SELECT * FROM world_metadata WHERE id=1')
    columns = [item[0] for item in metadata.description]
    metadata = db.execute('SELECT * FROM world_metadata WHERE id=1').fetchone()
    for key, value in zip(columns, metadata):
        yield (event_id, None, event_utc, world_id, 'metadata.' + key, value)


def _diagnostic_rows(records, world_id):
    yield ('diagnostic_id', 'event_id', 'decision_id', 'utc', 'world_id', 'model', 'outcome', 'attempts_json', 'context_json', 'raw_payload')
    for item in records:
        raw = item.get('payload', '{}')
        try:
            data = json.loads(raw)
        except (TypeError, ValueError):
            data = {}
        context = {key: value for key, value in data.items() if key not in {'decision', 'event_id', 'utc', 'model', 'outcome', 'attempts'}}
        yield (item.get('id'), data.get('event_id'), data.get('decision'), data.get('utc'), world_id,
               data.get('model'), data.get('outcome'), json.dumps(data.get('attempts', []), ensure_ascii=False),
               json.dumps(context, ensure_ascii=False), raw)


def _sheet(zipfile, index, rows, title, overflow=None):
    with zipfile.open(f'xl/worksheets/sheet{index}.xml', 'w') as output:
        output.write(b'<?xml version="1.0" encoding="UTF-8"?><worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData>')
        for number, row in enumerate(rows, 1):
            if number > 1_048_576:
                raise RuntimeError('A history sheet exceeds the Excel row limit.')
            cells = []
            for column, value in enumerate(row, 1):
                if isinstance(value, bytes):
                    value = value.hex()
                if isinstance(value, str) and len(value) > 32_000:
                    if overflow is None:
                        raise RuntimeError('The long text continuation exceeds an Excel cell.')
                    if title == 'Decision Diagnostics':
                        links = (row[1], row[2], row[3], row[4])
                    elif title == 'Overview':
                        links = (row[0], row[1], row[2], row[3])
                    elif title == 'Export Guide':
                        links = (None, None, None, None)
                    else:
                        links = (row[0], row[1], row[2], row[4])
                    for part, offset in enumerate(range(0, len(value), 32_000), 1):
                        overflow.append((*links, title, number, column, part,
                                         value[offset:offset + 32_000]))
                    value = 'Complete value in Long Text sheet'
                cells.append(_cell(value))
            output.write(f'<row r="{number}">{"".join(cells)}</row>'.encode('utf-8'))
        output.write(b'</sheetData></worksheet>')


def write_workbook(db: sqlite3.Connection, destination, *, diagnostics=(), diagnostics_dropped=0):
    """Export all current application rows and the retained diagnostic records."""
    tables = [row[0] for row in db.execute(
        "SELECT name FROM sqlite_schema WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name")]
    world_id = db.execute('SELECT world_id FROM world_metadata WHERE id=1').fetchone()[0]
    event_links = {event: (utc, tick) for event, utc, tick in db.execute('SELECT id,utc,tick FROM events')}
    decision_links = {event: decision for decision, event in db.execute('SELECT id,event_id FROM decisions')}
    artifact_links = {artifact: event for artifact, event in db.execute('SELECT id,updated_event FROM artifacts')}
    memory_links = {memory: event for memory, event in db.execute('SELECT id,event_id FROM memories')}
    raw_names = []
    for table in tables:
        title = SHEETS.get(table, table.replace('_', ' ').title())[:31]
        if title in raw_names:
            title = table[:31]
        raw_names.append(title)
    names = ['Export Guide', 'Overview', *(title for title, _ in FOCUSED),
             *raw_names, 'Decision Diagnostics', 'Long Text']
    if len(names) != len(set(names)):
        raise RuntimeError('History sheet names are not unique.')
    guide = [('Resident history export',),
             ('Created UTC', datetime.now(timezone.utc).isoformat()),
             ('World schema', db.execute('PRAGMA user_version').fetchone()[0]),
             ('World ID', world_id),
             ('Scope', 'All application tables, all rows, retained decision diagnostics, and focused history views.'),
             ('Correlation', 'Event ID, decision ID, and UTC lead focused sheets. Related fields lead source table sheets when an event link exists.'),
             ('Retrieval history', 'Earlier releases did not retain exact recalled-memory links. New decisions record recalled source events; older exposure and diagnostic context is included.'),
             ('Diagnostics retention', 'Optional diagnostics may expire or be disabled; unavailable records cannot be reconstructed.'),
             ('Diagnostics dropped during this runtime', diagnostics_dropped),
             ('Reasoning summaries', 'Only recorded context and outcome summaries are available; private model reasoning traces are not stored.'),
             ('Long text', 'Values exceeding 32,000 characters are preserved in numbered chunks on the Long Text sheet.'),
             ('Sheet', 'Source'),
             ('Overview', 'Current world state and world metadata'),
             *((title, 'Event-linked history view') for title, _ in FOCUSED),
             *zip(raw_names, tables),
             ('Decision Diagnostics', 'All currently retained MIMIR diagnostics'),
             ('Long Text', 'Continuation chunks for oversized values')]
    overflow = []
    target = Path(destination) if isinstance(destination, (str, Path)) else destination
    with ZipFile(target, 'w', compression=ZIP_DEFLATED, allowZip64=True) as archive:
        archive.writestr('[Content_Types].xml', '<?xml version="1.0" encoding="UTF-8"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/><Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>' + ''.join(f'<Override PartName="/xl/worksheets/sheet{i}.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>' for i in range(1, len(names)+1)) + '</Types>')
        archive.writestr('_rels/.rels', '<?xml version="1.0" encoding="UTF-8"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/></Relationships>')
        archive.writestr('xl/workbook.xml', '<?xml version="1.0" encoding="UTF-8"?><workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets>' + ''.join(f'<sheet name="{escape(name)}" sheetId="{i}" r:id="rId{i}"/>' for i, name in enumerate(names, 1)) + '</sheets></workbook>')
        archive.writestr('xl/_rels/workbook.xml.rels', '<?xml version="1.0" encoding="UTF-8"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">' + ''.join(f'<Relationship Id="rId{i}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet{i}.xml"/>' for i in range(1, len(names)+1)) + '</Relationships>')
        index = 1
        _sheet(archive, index, guide, names[index-1], overflow); index += 1
        _sheet(archive, index, _overview(db), names[index-1], overflow); index += 1
        for title, sql in FOCUSED:
            _sheet(archive, index, _query(db, sql), title, overflow); index += 1
        for title, table in zip(raw_names, tables):
            _sheet(archive, index, _rows(db, table, world_id, event_links, decision_links, artifact_links, memory_links), title, overflow); index += 1
        _sheet(archive, index, _diagnostic_rows(diagnostics, world_id), names[index-1], overflow); index += 1
        _sheet(archive, index, [('event_id', 'decision_id', 'utc', 'world_id', 'source_sheet', 'source_row', 'source_column', 'part', 'text'), *overflow],
               'Long Text')
    return destination
