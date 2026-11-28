"""Queue dispatcher supporting Celery+Redis (production) and durable local worker pool (dev)."""

from __future__ import annotations

import logging
from concurrent.futures import Future, ThreadPoolExecutor

from app.core.config import get_settings
from app.workers.pipeline import run_processing_job

logger = logging.getLogger(__name__)

_local_executor = ThreadPoolExecutor(max_workers=4, thread_name_prefix="careops-worker")


def enqueue_processing_job(job_id: str, *, sync: bool = False) -> Future | str:
    """Dispatch a document processing job asynchronously via Celery or local worker pool."""
    if sync:
        return run_processing_job(job_id)

    settings = get_settings()
    if settings.queue_backend == "celery":
        try:
            from app.workers.celery_app import process_document_job_task

            process_document_job_task.delay(job_id)
            return "dispatched_celery"
        except Exception as exc:
            logger.warning("Celery dispatch failed (%s); falling back to local worker pool.", type(exc).__name__)

    return _local_executor.submit(run_processing_job, job_id)
