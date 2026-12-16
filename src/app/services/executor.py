"""Runs the task action described by a routing instruction."""

from typing import Any

from fastapi import HTTPException, status
from pydantic import ValidationError

from src.app.schemas.voice import InstructionPayload, TaskCreate, TaskReplace, TaskUpdate
from src.app.services import task_store


def execute_instruction(instruction: InstructionPayload) -> Any:
    method = instruction.method
    params = instruction.params
    task_id = None
    if instruction.endpoint != "/tasks":
        task_id = int(instruction.endpoint.rsplit("/", 1)[1])

    try:
        if method == "GET":
            return task_store.list_tasks()
        if method == "POST":
            return task_store.create_task(TaskCreate.model_validate(params))
        if method == "PUT":
            # A full replacement needs both fields; keep the current value of any
            # field the user did not mention.
            current = task_store.get_task(task_id)
            merged = {"title": current["title"], "done": current["done"], **params}
            return task_store.replace_task(task_id, TaskReplace.model_validate(merged))
        if method == "PATCH":
            return task_store.update_task(task_id, TaskUpdate.model_validate(params))
        if method == "DELETE":
            return task_store.delete_task(task_id)
    except ValidationError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Invalid parameters for {method} {instruction.endpoint}: {exc.errors()}",
        ) from exc

    raise HTTPException(
        status_code=status.HTTP_400_BAD_REQUEST,
        detail=f"Unsupported method: {method}",
    )
