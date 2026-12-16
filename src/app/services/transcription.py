"""Speech-to-text with Groq Whisper."""

from fastapi import HTTPException, status

from src.app.core.config import get_settings
from src.app.services.instruction_router import get_groq_client


def transcribe_audio(filename: str, content: bytes, language: str | None) -> str:
    settings = get_settings()
    client = get_groq_client()
    options = {"language": language} if language else {}
    try:
        result = client.audio.transcriptions.create(
            file=(filename, content),
            model=settings.groq_transcription_model,
            temperature=0,
            **options,
        )
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"Groq transcription failed: {exc.__class__.__name__}",
        ) from exc

    text = (getattr(result, "text", "") or "").strip()
    if not text:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="No speech was detected in the audio.",
        )
    return text
