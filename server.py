"""
server.py — FastMCP Server (stdio transport)
Exposes all SQLite database operations as MCP tools.
Spawned as a subprocess by ADK via StdioConnectionParams.

CRITICAL rules for stdio MCP servers:
  - NEVER print() anything to stdout — it corrupts the MCP protocol stream.
  - All logging must go to stderr only.
  - mcp.run() must be called with transport="stdio".
"""

import sys
import sqlite3
import uuid
import logging
from mcp.server.fastmcp import FastMCP

# ── Logging: stderr ONLY — stdout is reserved for the MCP protocol ────────────
logging.basicConfig(
    stream=sys.stderr,
    level=logging.WARNING,
    format="%(asctime)s [server] %(levelname)s: %(message)s",
)

# ── MCP Server Init ───────────────────────────────────────────────────────────
mcp = FastMCP("orchestrator_db")

# ── Database Setup ────────────────────────────────────────────────────────────
import os
_DB_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "orchestrator.db")

conn = sqlite3.connect(_DB_PATH, check_same_thread=False)
conn.row_factory = sqlite3.Row
cursor = conn.cursor()

cursor.executescript("""
    CREATE TABLE IF NOT EXISTS tasks (
        id TEXT PRIMARY KEY,
        title TEXT NOT NULL,
        priority TEXT DEFAULT 'medium',
        due TEXT DEFAULT 'no deadline',
        done BOOLEAN DEFAULT 0
    );
    CREATE TABLE IF NOT EXISTS events (
        id TEXT PRIMARY KEY,
        title TEXT NOT NULL,
        date TEXT NOT NULL,
        time TEXT NOT NULL,
        duration_minutes INTEGER DEFAULT 60
    );
    CREATE TABLE IF NOT EXISTS notes (
        id TEXT PRIMARY KEY,
        topic TEXT DEFAULT 'General',
        content TEXT NOT NULL
    );
""")
conn.commit()


def _new_id(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex[:6]}"


# ══════════════════════════════════════════════════════════════════════════════
# TASK TOOLS
# ══════════════════════════════════════════════════════════════════════════════

@mcp.tool()
def create_task(title: str, priority: str = "medium", due: str = "no deadline") -> dict:
    """Create a new task and store it in the database."""
    task_id = _new_id("tsk")
    cursor.execute(
        "INSERT INTO tasks (id, title, priority, due, done) VALUES (?, ?, ?, ?, ?)",
        (task_id, title, priority, due, False),
    )
    conn.commit()
    return {"status": "created", "task": {"id": task_id, "title": title, "priority": priority, "due": due, "done": False}}


@mcp.tool()
def list_tasks(filter_done: bool = False) -> dict:
    """List all tasks. Set filter_done=True to show only pending (incomplete) tasks."""
    if filter_done:
        cursor.execute("SELECT * FROM tasks WHERE done = 0")
    else:
        cursor.execute("SELECT * FROM tasks")
    tasks = [dict(row) for row in cursor.fetchall()]
    return {"tasks": tasks, "count": len(tasks)}


@mcp.tool()
def complete_task(task_id: str) -> dict:
    """Mark a task as completed by its ID."""
    cursor.execute("UPDATE tasks SET done = 1 WHERE id = ?", (task_id,))
    conn.commit()
    if cursor.rowcount == 0:
        return {"status": "error", "message": f"Task '{task_id}' not found."}
    cursor.execute("SELECT * FROM tasks WHERE id = ?", (task_id,))
    return {"status": "completed", "task": dict(cursor.fetchone())}


@mcp.tool()
def update_task(task_id: str, priority: str = None, due: str = None) -> dict:
    """Update a task's priority or due date by its ID."""
    if priority and due:
        cursor.execute("UPDATE tasks SET priority = ?, due = ? WHERE id = ?", (priority, due, task_id))
    elif priority:
        cursor.execute("UPDATE tasks SET priority = ? WHERE id = ?", (priority, task_id))
    elif due:
        cursor.execute("UPDATE tasks SET due = ? WHERE id = ?", (due, task_id))
    else:
        return {"status": "error", "message": "Provide at least one of: priority, due."}
    conn.commit()
    if cursor.rowcount == 0:
        return {"status": "error", "message": f"Task '{task_id}' not found."}
    cursor.execute("SELECT * FROM tasks WHERE id = ?", (task_id,))
    return {"status": "updated", "task": dict(cursor.fetchone())}


@mcp.tool()
def delete_task(task_id: str) -> dict:
    """Delete a task by its ID."""
    cursor.execute("DELETE FROM tasks WHERE id = ?", (task_id,))
    conn.commit()
    if cursor.rowcount == 0:
        return {"status": "error", "message": f"Task '{task_id}' not found."}
    return {"status": "deleted", "message": f"Task '{task_id}' removed."}


# ══════════════════════════════════════════════════════════════════════════════
# CALENDAR / EVENT TOOLS
# ══════════════════════════════════════════════════════════════════════════════

@mcp.tool()
def create_event(title: str, date: str, time: str, duration_minutes: int = 60) -> dict:
    """Schedule a new calendar event."""
    event_id = _new_id("evt")
    cursor.execute(
        "INSERT INTO events (id, title, date, time, duration_minutes) VALUES (?, ?, ?, ?, ?)",
        (event_id, title, date, time, duration_minutes),
    )
    conn.commit()
    return {"status": "scheduled", "event": {"id": event_id, "title": title, "date": date, "time": time, "duration_minutes": duration_minutes}}


@mcp.tool()
def list_events(date_filter: str = None) -> dict:
    """List all calendar events, optionally filtered by a date string."""
    if date_filter:
        cursor.execute("SELECT * FROM events WHERE date LIKE ?", (f"%{date_filter}%",))
    else:
        cursor.execute("SELECT * FROM events")
    events = [dict(row) for row in cursor.fetchall()]
    return {"events": events, "count": len(events)}


@mcp.tool()
def reschedule_event(event_id: str, date: str = None, time: str = None) -> dict:
    """Reschedule an event to a new date and/or time by its ID."""
    if date and time:
        cursor.execute("UPDATE events SET date = ?, time = ? WHERE id = ?", (date, time, event_id))
    elif date:
        cursor.execute("UPDATE events SET date = ? WHERE id = ?", (date, event_id))
    elif time:
        cursor.execute("UPDATE events SET time = ? WHERE id = ?", (time, event_id))
    else:
        return {"status": "error", "message": "Provide at least one of: date, time."}
    conn.commit()
    if cursor.rowcount == 0:
        return {"status": "error", "message": f"Event '{event_id}' not found."}
    cursor.execute("SELECT * FROM events WHERE id = ?", (event_id,))
    return {"status": "rescheduled", "event": dict(cursor.fetchone())}


@mcp.tool()
def delete_event(event_id: str) -> dict:
    """Cancel and delete a calendar event by its ID."""
    cursor.execute("DELETE FROM events WHERE id = ?", (event_id,))
    conn.commit()
    if cursor.rowcount == 0:
        return {"status": "error", "message": f"Event '{event_id}' not found."}
    return {"status": "cancelled", "message": f"Event '{event_id}' deleted."}


# ══════════════════════════════════════════════════════════════════════════════
# NOTES TOOLS
# ══════════════════════════════════════════════════════════════════════════════

@mcp.tool()
def save_note(content: str, topic: str = "General") -> dict:
    """Save a new note with an optional topic tag."""
    note_id = _new_id("note")
    cursor.execute(
        "INSERT INTO notes (id, topic, content) VALUES (?, ?, ?)",
        (note_id, topic, content),
    )
    conn.commit()
    return {"status": "saved", "note": {"id": note_id, "topic": topic, "content": content}}


@mcp.tool()
def list_notes(topic_filter: str = None) -> dict:
    """Retrieve all notes, optionally filtered by topic or content keyword."""
    if topic_filter:
        cursor.execute(
            "SELECT * FROM notes WHERE topic LIKE ? OR content LIKE ?",
            (f"%{topic_filter}%", f"%{topic_filter}%"),
        )
    else:
        cursor.execute("SELECT * FROM notes")
    notes = [dict(row) for row in cursor.fetchall()]
    return {"notes": notes, "count": len(notes)}


@mcp.tool()
def summarize_notes(topic_filter: str = None) -> dict:
    """Fetch notes (optionally filtered) so the agent can summarize them."""
    if topic_filter:
        cursor.execute(
            "SELECT * FROM notes WHERE topic LIKE ? OR content LIKE ?",
            (f"%{topic_filter}%", f"%{topic_filter}%"),
        )
    else:
        cursor.execute("SELECT * FROM notes")
    notes = [dict(row) for row in cursor.fetchall()]
    if not notes:
        return {"status": "empty", "message": "No matching notes found."}
    return {"notes": notes, "count": len(notes)}


@mcp.tool()
def delete_note(note_id: str) -> dict:
    """Delete a note by its ID."""
    cursor.execute("DELETE FROM notes WHERE id = ?", (note_id,))
    conn.commit()
    if cursor.rowcount == 0:
        return {"status": "error", "message": f"Note '{note_id}' not found."}
    return {"status": "deleted", "message": f"Note '{note_id}' removed."}


# ── Entrypoint ────────────────────────────────────────────────────────────────
if __name__ == "__main__":
    # transport="stdio" is required — ADK communicates over stdin/stdout.
    mcp.run(transport="stdio")
