"""Turns a plain-text transcription into routing JSON using Groq.

All intent decisions come from the LLM. This module only builds the prompt,
calls Groq and checks that the answer has the required shape.
"""

import json
import re
from typing import Any

from fastapi import HTTPException, status
from groq import Groq
from pydantic import ValidationError

from src.app.core.config import get_settings
from src.app.schemas.voice import InstructionPayload
from src.app.services import task_store

SYSTEM_PROMPT = """You are the command router of a voice-controlled to-do list API.
The user speaks in Spanish or English. You receive the transcription of what they said
and the current list of tasks. You must decide which API call fulfils the request.

Respond ONLY with one JSON object, with no extra text, no markdown and no explanation,
in exactly this format:
{"endpoint": "<path>", "method": "<HTTP method>", "params": {<arguments>}}

Available API calls:
1. List all tasks         -> {"endpoint": "/tasks", "method": "GET", "params": {}}
2. Create a task          -> {"endpoint": "/tasks", "method": "POST", "params": {"title": "<task title>"}}
3. Replace a whole task   -> {"endpoint": "/tasks/<id>", "method": "PUT", "params": {"title": "<new title>", "done": <true|false>}}
4. Update part of a task  -> {"endpoint": "/tasks/<id>", "method": "PATCH", "params": {"done": true}}
                             or {"endpoint": "/tasks/<id>", "method": "PATCH", "params": {"title": "<new title>"}}
5. Delete a task          -> {"endpoint": "/tasks/<id>", "method": "DELETE", "params": {}}

Rules:
- "method" is always one of GET, POST, PUT, PATCH, DELETE, in uppercase.
- For PUT, PATCH and DELETE, put the numeric task id inside "endpoint" (for example "/tasks/3").
  Never write "<id>" or "{task_id}" literally.
- Find the id in the current task list: match by number ("task 2", "la tarea dos") or by title
  ("buy milk", "comprar leche"), ignoring case, accents and small wording differences.
- Marking a task as done/completed/finished ("marca", "completa", "ya hice", "done") is PATCH with {"done": true}.
  Marking it as pending again is PATCH with {"done": false}.
- Renaming or changing only the title is PATCH with {"title": "<new title>"}.
- Use PUT only when the user explicitly wants to replace the whole task (title and status together).
- Task titles: short, clean, capitalised, in the user's language, without filler words such as
  "add", "añade", "to my list", "a mi lista", "please", "por favor".
- "params" must contain only "title" and/or "done". "done" is a JSON boolean, not a string.
- If the request is unclear, unrelated to tasks, or refers to a task that is not in the list,
  answer with the safe read-only call: {"endpoint": "/tasks", "method": "GET", "params": {}}.

Examples (assuming tasks [{"id": 1, "title": "Comprar leche", "done": false}, {"id": 2, "title": "Call mom", "done": false}]):
- "añade comprar pan a mi lista" -> {"endpoint": "/tasks", "method": "POST", "params": {"title": "Comprar pan"}}
- "add walk the dog" -> {"endpoint": "/tasks", "method": "POST", "params": {"title": "Walk the dog"}}
- "qué tengo pendiente" -> {"endpoint": "/tasks", "method": "GET", "params": {}}
- "marca comprar leche como hecha" -> {"endpoint": "/tasks/1", "method": "PATCH", "params": {"done": true}}
- "change task 2 to call dad" -> {"endpoint": "/tasks/2", "method": "PATCH", "params": {"title": "Call dad"}}
- "replace task 1 with pay rent, already done" -> {"endpoint": "/tasks/1", "method": "PUT", "params": {"title": "Pay rent", "done": true}}
- "borra la tarea de llamar a mamá" -> {"endpoint": "/tasks/2", "method": "DELETE", "params": {}}
"""

ALLOWED_METHODS = {"GET", "POST", "PUT", "PATCH", "DELETE"}
_ENDPOINT_PATTERN = re.compile(r"^/tasks(/\d+)?$")

_client: Groq | None = None


def get_groq_client() -> Groq:
    global _client
    if _client is None:
        settings = get_settings()
        _client = Groq(
            api_key=settings.groq_api_key,
            timeout=settings.request_timeout_seconds,
        )
    return _client


def _build_user_message(transcription: str) -> str:
    current_tasks = json.dumps(task_store.list_tasks(), ensure_ascii=False)
    return f"Current tasks: {current_tasks}\nTranscription: {transcription.strip()}"


def _parse_and_validate(raw: str) -> InstructionPayload:
    """Checks the shape of the LLM answer. Raises ValueError if it is not usable."""
    data: Any = json.loads(raw)
    if not isinstance(data, dict):
        raise ValueError("LLM answer is not a JSON object")

    payload = InstructionPayload.model_validate(data)
    payload.method = payload.method.strip().upper()
    payload.endpoint = payload.endpoint.strip().rstrip("/") or "/tasks"

    if payload.method not in ALLOWED_METHODS:
        raise ValueError(f"Unsupported method: {payload.method}")
    if not _ENDPOINT_PATTERN.fullmatch(payload.endpoint):
        raise ValueError(f"Unsupported endpoint: {payload.endpoint}")

    has_id = payload.endpoint != "/tasks"
    if payload.method in {"GET", "POST"} and has_id:
        raise ValueError("GET and POST must target /tasks")
    if payload.method in {"PUT", "PATCH", "DELETE"} and not has_id:
        raise ValueError(f"{payload.method} needs a task id in the endpoint")

    # Keep only the fields the task endpoints understand.
    payload.params = {
        key: value for key, value in payload.params.items() if key in {"title", "done"}
    }
    return payload


def resolve_instruction(transcription: str, max_attempts: int = 2) -> InstructionPayload:
    """Asks Groq for the routing JSON. Retries once if the answer is not valid."""
    settings = get_settings()
    client = get_groq_client()
    messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": _build_user_message(transcription)},
    ]

    last_error = "unknown error"
    for _ in range(max_attempts):
        try:
            completion = client.chat.completions.create(
                model=settings.groq_model,
                messages=messages,
                temperature=0,
                response_format={"type": "json_object"},
            )
        except Exception as exc:  # network, auth or rate-limit errors from Groq
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail=f"Groq request failed: {exc.__class__.__name__}",
            ) from exc

        raw = completion.choices[0].message.content or ""
        try:
            return _parse_and_validate(raw)
        except (ValueError, ValidationError) as exc:
            last_error = str(exc)
            messages.append({"role": "assistant", "content": raw})
            messages.append(
                {
                    "role": "user",
                    "content": f"That answer was invalid ({last_error}). "
                    "Reply again with only the JSON object in the required format.",
                }
            )

    raise HTTPException(
        status_code=status.HTTP_502_BAD_GATEWAY,
        detail=f"The LLM did not return valid routing JSON: {last_error}",
    )
