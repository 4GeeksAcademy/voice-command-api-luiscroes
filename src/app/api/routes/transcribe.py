from fastapi import APIRouter, HTTPException, Request, status
from fastapi.concurrency import run_in_threadpool
from pydantic import ValidationError
from starlette.datastructures import UploadFile

from src.app.schemas.voice import InstructionRequest, TranscribeFlowResponse
from src.app.services.executor import execute_instruction
from src.app.services.instruction_router import resolve_instruction
from src.app.services.transcription import transcribe_audio
from src.app.utils.language import normalize_transcription_language

router = APIRouter(tags=["transcribe"])

MAX_AUDIO_BYTES = 25 * 1024 * 1024


@router.get("/")
async def healthcheck() -> dict[str, str]:
    return {"status": "ok"}


async def _transcription_from_request(request: Request) -> str:
    content_type = request.headers.get("content-type", "")

    # Typed text from the frontend's manual mode.
    if content_type.startswith("application/json"):
        try:
            body = InstructionRequest.model_validate(await request.json())
        except (ValueError, ValidationError) as exc:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="Send JSON like {\"transcription\": \"...\"}.",
            ) from exc
        return body.transcription

    # Recorded audio from the frontend's microphone mode.
    form = await request.form()
    upload = form.get("file")
    if not isinstance(upload, UploadFile):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Send the audio as multipart/form-data in a field named 'file'.",
        )
    content = await upload.read()
    if not content:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="The audio file is empty.")
    if len(content) > MAX_AUDIO_BYTES:
        raise HTTPException(status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, detail="Audio is too large.")

    language = normalize_transcription_language(form.get("language"))
    return await run_in_threadpool(
        transcribe_audio, upload.filename or "audio.webm", content, language
    )


@router.post(
    "/transcribe",
    response_model=TranscribeFlowResponse,
    summary="Full voice flow: audio (or text) -> instruction -> task action",
    responses={
        400: {"description": "Missing or empty audio"},
        404: {"description": "The instruction targets a task that does not exist"},
        502: {"description": "Groq failed or returned invalid JSON"},
    },
)
async def transcribe_and_run_flow(request: Request) -> TranscribeFlowResponse:
    transcription = await _transcription_from_request(request)
    instruction = await run_in_threadpool(resolve_instruction, transcription)
    result = execute_instruction(instruction)
    return TranscribeFlowResponse(
        transcription=transcription,
        instruction=instruction,
        result=result,
    )
