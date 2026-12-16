from fastapi import APIRouter, status

from src.app.schemas.voice import Task, TaskCreate, TaskReplace, TaskUpdate
from src.app.services import task_store

router = APIRouter(prefix="/tasks", tags=["tasks"])


@router.get("", response_model=list[Task], summary="List all tasks")
def get_tasks() -> list[dict]:
    return task_store.list_tasks()


@router.post(
    "",
    response_model=Task,
    status_code=status.HTTP_201_CREATED,
    summary="Create a task",
)
def create_task(payload: TaskCreate) -> dict:
    return task_store.create_task(payload)


@router.put(
    "/{task_id}",
    response_model=Task,
    summary="Replace a task",
    responses={404: {"description": "Task not found"}},
)
def replace_task(task_id: int, payload: TaskReplace) -> dict:
    return task_store.replace_task(task_id, payload)


@router.patch(
    "/{task_id}",
    response_model=Task,
    summary="Update a task's title and/or done status",
    responses={404: {"description": "Task not found"}},
)
def update_task(task_id: int, payload: TaskUpdate) -> dict:
    return task_store.update_task(task_id, payload)


@router.delete(
    "/{task_id}",
    summary="Delete a task",
    responses={404: {"description": "Task not found"}},
)
def delete_task(task_id: int) -> dict[str, str]:
    return task_store.delete_task(task_id)
