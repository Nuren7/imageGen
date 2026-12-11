import asyncio
import logging
from sqlmodel import Session, select
from database import engine
from models import Job, Thumbnail
from services.cloudflare_service import generate_thumbnail
from services.imagekit_service import upload_file

logger = logging.getLogger(__name__)

STYLES = {
    "bold_dramatic": (
        "Create a bold, dramatic YouTube thumbnail with high contrast, "
        "cinematic lighting, dark moody background, and powerful composition. "
        "The person's face should be prominent with a dramatic expression."
    ),
    "clean_minimal": (
        "Create a clean, minimal YouTube thumbnail with bright lighting, "
        "white/light background, modern professional aesthetic, plenty of "
        "whitespace, and sharp clean composition. The person should look "
        "approachable and professional."
    ),
    "vibrant_energetic": (
        "Create a vibrant, energetic YouTube thumbnail with colorful gradients, "
        "dynamic angles, eye-catching pop-art style colors, and energetic "
        "composition. The person should have an excited or engaging expression."
    ),
}

STYLE_ORDER = ["bold_dramatic", "clean_minimal", "vibrant_energetic"]


def _set_thumbnail_generating(thumbnail_id: str) -> tuple[str, str] | None:
    with Session(engine) as session:
        thumb = session.get(Thumbnail, thumbnail_id)
        if not thumb:
            logger.error(f"Thumbnail {thumbnail_id} not found")
            return None
        thumb.status = "generating"
        session.add(thumb)
        session.commit()
        return thumb.style_name, thumb.job_id


def _update_thumbnail_result(
    thumbnail_id: str,
    status: str,
    url: str | None = None,
    error_message: str | None = None,
):
    with Session(engine) as session:
        thumb = session.get(Thumbnail, thumbnail_id)
        if not thumb:
            logger.error(f"Thumbnail {thumbnail_id} not found during update")
            return
        thumb.status = status
        if url:
            thumb.imagekit_url = url
        if error_message:
            thumb.error_message = error_message[:500]
        session.add(thumb)
        session.commit()


async def generate_single_thumbnail(thumbnail_id: str, prompt: str, headshot_url: str):
    record = await asyncio.to_thread(_set_thumbnail_generating, thumbnail_id)
    if not record:
        return

    style_name, job_id = record
    style_prompt = STYLES.get(style_name, STYLES["bold_dramatic"])

    try:
        image_bytes = await generate_thumbnail(prompt, style_prompt, headshot_url)

        url = await asyncio.to_thread(
            upload_file,
            file_bytes=image_bytes,
            file_name=f"{job_id}_{thumbnail_id}.png",
            folder_path=f"thumbnails/{job_id}",
        )

        await asyncio.to_thread(
            _update_thumbnail_result, thumbnail_id, status="uploaded", url=url
        )
        logger.info(f"Thumbnail {thumbnail_id} uploaded successfully")

    except Exception as e:
        logger.error(f"Error generating thumbnail {thumbnail_id}: {e}")
        await asyncio.to_thread(
            _update_thumbnail_result,
            thumbnail_id,
            status="failed",
            error_message=str(e),
        )


def _start_job(job_id: str) -> tuple[str, str, list[str]] | None:
    with Session(engine) as session:
        job = session.get(Job, job_id)
        if not job:
            logger.error(f"Job {job_id} not found")
            return None

        job.status = "processing"
        session.add(job)
        session.commit()

        thumbnails = session.exec(
            select(Thumbnail).where(Thumbnail.job_id == job_id)
        ).all()
        thumbnail_ids = [t.id for t in thumbnails]

        return job.prompt, job.headshot_url, thumbnail_ids


def _complete_job(job_id: str):
    with Session(engine) as session:
        thumbnails = session.exec(
            select(Thumbnail).where(Thumbnail.job_id == job_id)
        ).all()
        all_failed = all(t.status == "failed" for t in thumbnails)

        job = session.get(Job, job_id)
        if not job:
            logger.error(f"Job {job_id} not found during completion")
            return

        job.status = "failed" if all_failed else "completed"
        session.add(job)
        session.commit()


async def process_job(job_id: str):
    job_data = await asyncio.to_thread(_start_job, job_id)
    if not job_data:
        return

    prompt, headshot_url, thumbnail_ids = job_data

    tasks = [
        generate_single_thumbnail(tid, prompt, headshot_url) for tid in thumbnail_ids
    ]
    await asyncio.gather(*tasks, return_exceptions=True)

    await asyncio.to_thread(_complete_job, job_id)
