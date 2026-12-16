from fastapi import APIRouter
from fastapi.concurrency import run_in_threadpool

from src.app.schemas.voice import InstructionPayload, InstructionRequest
from src.app.services.instruction_router import resolve_instruction

router = APIRouter(tags=["instruction"])


@router.post(
    "/instruction",
    response_model=InstructionPayload,
    summary="Turn a transcription into routing JSON",
    description=(
        "Receives plain text and asks the LLM which task endpoint to call. "
        "Returns only the routing JSON (endpoint, method, params); it does not run the action."
    ),
    responses={502: {"description": "Groq failed or returned invalid JSON"}},
)
async def route_instruction(payload: InstructionRequest) -> InstructionPayload:
    return await run_in_threadpool(resolve_instruction, payload.transcription)
