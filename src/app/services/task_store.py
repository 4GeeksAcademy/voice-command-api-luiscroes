"""In-memory task storage.

Tasks live in a module-level list for the lifetime of the server process.
Restarting the server resets the list (expected behaviour for this project).
"""

from fastapi import HTTPException, status

from src.app.schemas.voice import TaskCreate, TaskReplace, TaskUpdate

# Module-level data store: each task is a dict with id, title and done.
tasks: list[dict] = []

# Monotonic counter so IDs are never reused, even after a task is deleted.
_next_id = 1


def _find_index(task_id: int) -> int:
    for index, task in enumerate(tasks):
        if task["id"] == task_id:
            return index
    raise HTTPException(
        status_code=status.HTTP_404_NOT_FOUND,
        detail=f"Task {task_id} not found",
    )


def list_tasks() -> list[dict]:
    return tasks


def get_task(task_id: int) -> dict:
    return tasks[_find_index(task_id)]


def create_task(payload: TaskCreate) -> dict:
    global _next_id
    task = {"id": _next_id, "title": payload.title.strip(), "done": payload.done}
    _next_id += 1
    tasks.append(task)
    return task


def replace_task(task_id: int, payload: TaskReplace) -> dict:
    index = _find_index(task_id)
    task = {"id": task_id, "title": payload.title.strip(), "done": payload.done}
    tasks[index] = task
    return task


def update_task(task_id: int, payload: TaskUpdate) -> dict:
    index = _find_index(task_id)
    changes = payload.model_dump(exclude_unset=True, exclude_none=True)
    if "title" in changes:
        changes["title"] = changes["title"].strip()
    tasks[index] = {**tasks[index], **changes}
    return tasks[index]


def delete_task(task_id: int) -> dict[str, str]:
    index = _find_index(task_id)
    removed = tasks.pop(index)
    return {"message": f"Task {task_id} ('{removed['title']}') deleted"}
