"""Messages from background jobs to the conversation: "The song is ready", "The report is done".

Jobs that take minutes (songs, movies, research reports) run apart from the turn that started them.
When one ends, it calls announce(); the conversation it was started in shows it and keeps it in the
assistant's memory of that conversation, so "play it again" or "what did the report say?" work
afterwards. A job started in one conversation never lands in another one: the conversation that is open
when the turn starts is the job's origin (set_origin), and announce() passes it on.
Listeners are called on the job's own thread: the conversation hops to the GUI thread itself.
"""
from __future__ import annotations

import inspect

_listeners: list = []
_origin = ""  # the conversation of the turn now running (one turn at a time)


def subscribe(fn) -> None:
    if fn not in _listeners:
        _listeners.append(fn)


def unsubscribe(fn) -> None:
    if fn in _listeners:
        _listeners.remove(fn)


def set_origin(conversation_id: str) -> None:
    global _origin
    _origin = conversation_id or ""


def origin() -> str:
    """The conversation a job started now belongs to; capture it when the job starts."""
    return _origin


def _takes_origin(fn) -> bool:
    try:
        return "origin" in inspect.signature(fn).parameters
    except (TypeError, ValueError):
        return False


def announce(text: str, path: str = "", origin: str = "") -> None:
    for fn in list(_listeners):
        try:
            if _takes_origin(fn):
                fn(text, path, origin=origin)
            else:
                fn(text, path)
        except Exception as e:  # noqa: BLE001 - a broken listener must not break the job
            print(f"notify: {type(e).__name__}: {e}")
