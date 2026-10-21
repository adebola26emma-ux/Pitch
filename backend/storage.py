import mimetypes
import secrets
from pathlib import Path

from fastapi import HTTPException, UploadFile
from mutagen.mp3 import MP3

from backend.config import settings

MAX_BYTES = settings.max_upload_mb * 1024 * 1024


async def save_mp3(upload: UploadFile, directory: str) -> tuple[str, int]:
    if upload.content_type not in {"audio/mpeg", "audio/mp3", "application/octet-stream"}:
        raise HTTPException(415, "Upload must be an MP3 audio file")
    contents = await upload.read(MAX_BYTES + 1)
    if len(contents) > MAX_BYTES:
        raise HTTPException(413, f"Audio exceeds {settings.max_upload_mb} MB limit")
    if not (contents.startswith(b"ID3") or (len(contents) > 1 and contents[0] == 0xFF and contents[1] & 0xE0 == 0xE0)):
        raise HTTPException(415, "File does not contain a valid MP3 signature")
    folder = settings.storage_dir / directory
    folder.mkdir(parents=True, exist_ok=True)
    key = f"{secrets.token_hex(16)}.mp3"
    path = folder / key
    path.write_bytes(contents)
    try:
        duration = int(MP3(path).info.length)
    except Exception:
        path.unlink(missing_ok=True)
        raise HTTPException(422, "Could not read MP3 metadata")
    return key, duration


async def save_cover(upload: UploadFile | None) -> str | None:
    if upload is None:
        return None
    mime = upload.content_type or mimetypes.guess_type(upload.filename or "")[0]
    contents = await upload.read(5 * 1024 * 1024 + 1)
    if len(contents) > 5 * 1024 * 1024:
        raise HTTPException(413, "Cover artwork exceeds 5 MB")
    signatures = {"image/jpeg": contents.startswith(b"\xff\xd8\xff"),
                  "image/png": contents.startswith(b"\x89PNG\r\n\x1a\n"),
                  "image/webp": contents.startswith(b"RIFF") and contents[8:12] == b"WEBP"}
    if not signatures.get(mime, False):
        raise HTTPException(415, "Cover must be a valid JPEG, PNG, or WebP image")
    ext = {"image/jpeg": "jpg", "image/png": "png", "image/webp": "webp"}[mime]
    folder = settings.storage_dir / "covers"
    folder.mkdir(parents=True, exist_ok=True)
    key = f"{secrets.token_hex(16)}.{ext}"
    (folder / key).write_bytes(contents)
    return key


def audio_path(key: str) -> Path:
    return settings.storage_dir / "audio" / key


def cover_path(key: str) -> Path:
    return settings.storage_dir / "covers" / key