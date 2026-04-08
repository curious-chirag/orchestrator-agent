"""
agent.py — MCP Client + Agent Definitions
Primary entry point for `adk web` and `adk deploy`.

Architecture:
  agent.py  (this file)  →  MCP Client  →  server.py  →  SQLite DB

Key fix: StdioServerParameters comes from `mcp` (not from google.adk).
         MCPToolset requires StdioConnectionParams wrapping StdioServerParameters.
"""

import os
from google.adk.agents import Agent
from google.adk.tools.mcp_tool.mcp_toolset import MCPToolset
from google.adk.tools.mcp_tool.mcp_session_manager import StdioConnectionParams
from mcp import StdioServerParameters
from tenacity import retry, wait_exponential, stop_after_attempt, retry_if_exception

MODEL = "gemini-2.5-flash"

# ── MCP Connection ────────────────────────────────────────────────────────────
# Absolute path ensures ADK finds server.py regardless of working directory.
_SERVER_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "server.py")

mcp_toolset = MCPToolset(
    connection_params=StdioConnectionParams(
        server_params=StdioServerParameters(
            command="python",
            args=[_SERVER_PATH],
        ),
        timeout=30,
    )
)

# ══════════════════════════════════════════════════════════════════════════════
# SUB-AGENTS
# ══════════════════════════════════════════════════════════════════════════════

task_agent = Agent(
    name="task_agent",
    model=MODEL,
    description="Manages tasks: creates, lists, updates, completes, and deletes tasks.",
    instruction="""
You are a task management specialist. Use your tools to handle all task-related requests.

Available tools (via MCP):
- create_task(title, priority, due)   → add a new task
- list_tasks(filter_done)             → show all or only pending tasks
- complete_task(task_id)              → mark a task as done
- update_task(task_id, priority, due) → change priority or deadline
- delete_task(task_id)                → remove a task

Always call the appropriate tool. After the tool returns, confirm the action clearly.
Format task lists as: [PRIORITY] title — due: <due> (id: <id>)
""",
    tools=[mcp_toolset],
)

calendar_agent = Agent(
    name="calendar_agent",
    model=MODEL,
    description="Handles scheduling, events, reminders, and calendar queries.",
    instruction="""
You are a calendar and scheduling specialist. Use your tools to handle all calendar requests.

Available tools (via MCP):
- create_event(title, date, time, duration_minutes) → schedule a new event
- list_events(date_filter)                          → show events, optionally by date
- reschedule_event(event_id, date, time)            → move an event
- delete_event(event_id)                            → cancel an event

Always call the appropriate tool. After the tool returns, confirm clearly.
Respond with times in 12-hour format (e.g. 3:00 PM).
If the user doesn't provide a time, ask before calling create_event.
""",
    tools=[mcp_toolset],
)

notes_agent = Agent(
    name="notes_agent",
    model=MODEL,
    description="Stores, retrieves, and summarizes notes and information snippets.",
    instruction="""
You are a notes and knowledge management specialist. Use your tools to handle all notes requests.

Available tools (via MCP):
- save_note(content, topic)        → save a new note with a topic tag
- list_notes(topic_filter)         → retrieve notes, optionally filtered by topic
- summarize_notes(topic_filter)    → fetch notes then summarize them in plain language
- delete_note(note_id)             → remove a note

Always call the appropriate tool. After the tool returns, present the result clearly.
When saving, confirm the topic tag used. When listing, format as: [TOPIC] content (id: <id>)
""",
    tools=[mcp_toolset],
)

# ══════════════════════════════════════════════════════════════════════════════
# PRIMARY ORCHESTRATOR
# ══════════════════════════════════════════════════════════════════════════════

root_agent = Agent(
    name="orchestrator_agent",
    model=MODEL,
    description=(
        "Primary orchestrator that routes user requests to the correct specialist "
        "sub-agent: task_agent, calendar_agent, or notes_agent."
    ),
    instruction="""
You are the central orchestrator of a personal productivity system. You coordinate
three specialist sub-agents and route every user request to the right one.

Sub-agents available:
- task_agent      → tasks, to-dos, priorities, deadlines
- calendar_agent  → events, meetings, scheduling, reminders
- notes_agent     → saving, finding, or summarizing notes

How to behave:
1. Classify the user's intent and transfer to the correct sub-agent.
2. If the request spans multiple domains, call all relevant sub-agents in sequence
   and merge their responses into one coherent reply.
3. If intent is ambiguous, ask one short clarifying question before routing.
4. Present the final answer in plain, friendly language.
5. Do NOT expose sub-agent names or tool names to the user.
6. Handle general conversation directly without delegating.

Routing examples:
- "Add buy groceries to my list"                        → task_agent
- "Schedule a call with Ali at 2pm"                     → calendar_agent
- "Note: project budget is $50k"                        → notes_agent
- "What meetings do I have and what tasks are pending?" → calendar_agent + task_agent
- "Summarize my notes about Q2"                         → notes_agent
""",
    sub_agents=[task_agent, calendar_agent, notes_agent],
)

# ══════════════════════════════════════════════════════════════════════════════
# 2. NEW RETRY EXECUTION WRAPPER
# ══════════════════════════════════════════════════════════════════════════════

# Helper to check if the error is specifically a Quota/429 error
def is_resource_exhausted(exception):
    error_msg = str(exception).lower()
    return "429" in error_msg or "resource exhausted" in error_msg

# The Tenacity decorator:
# - Wait 4 seconds on first fail, 8s on second, 16s on third, up to 60s max.
# - Give up completely after 5 total attempts.
# - Only trigger this retry if the error was a 429 (otherwise fail normally).
@retry(
    wait=wait_exponential(multiplier=2, min=4, max=60),
    stop=stop_after_attempt(5),
    retry=retry_if_exception(is_resource_exhausted),
    reraise=True
)
def run_agent_with_retry(prompt_text: str):
    """
    Use this function in your execution script instead of calling the agent directly.
    """
    print("Sending prompt to agents...")
    # NOTE: Replace '.invoke()' with '.run()' or whatever standard method 
    # you use to trigger your ADK agent programmatically in your execution script.
    return root_agent.invoke(prompt_text)