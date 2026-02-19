from __future__ import annotations

import json
import queue
import threading
from datetime import datetime, timezone
from io import BytesIO
from typing import Any, Generator

from fastapi import APIRouter, HTTPException
from fastapi.responses import StreamingResponse

from app.schemas import PdfRequest, ResearchRequest, ResearchResponse
from app.services import DeepResearchService, build_pdf

router = APIRouter(prefix="/api", tags=["research"])

_service: DeepResearchService | None = None


def init_research_service(service: DeepResearchService) -> None:
    global _service
    _service = service


def _sse_event(event_name: str, payload: dict[str, Any]) -> str:
    return f"event: {event_name}\ndata: {json.dumps(payload)}\n\n"


@router.post("/research", response_model=ResearchResponse)
def run_research(payload: ResearchRequest) -> ResearchResponse:
    if _service is None:
        raise HTTPException(status_code=500, detail="Research service is not initialized")

    try:
        result = _service.run(
            topic=payload.topic,
            objectives=payload.objectives,
        )
    except Exception as exc:  # pragma: no cover
        raise HTTPException(status_code=500, detail=str(exc)) from exc

    return ResearchResponse(
        topic=payload.topic,
        report_markdown=result["report_markdown"],
        sources=result["sources"],
        research_plan=result["research_plan"],
        source_assessments=result["source_assessments"],
        evidence_matrix=result["evidence_matrix"],
        quality_checks=result["quality_checks"],
        generated_at=datetime.now(timezone.utc).isoformat(),
    )


@router.post("/research/stream")
def run_research_stream(payload: ResearchRequest) -> StreamingResponse:
    if _service is None:
        raise HTTPException(status_code=500, detail="Research service is not initialized")

    event_queue: queue.Queue[tuple[str, dict[str, Any]]] = queue.Queue()

    def emit_progress(update: dict[str, Any]) -> None:
        event_queue.put(("progress", update))

    def worker() -> None:
        try:
            emit_progress({"percent": 2, "message": "Initializing deep research agent..."})
            result = _service.run(
                topic=payload.topic,
                objectives=payload.objectives,
                progress_callback=emit_progress,
            )
            event_queue.put(
                (
                    "done",
                    {
                        "topic": payload.topic,
                        "report_markdown": result["report_markdown"],
                        "sources": result["sources"],
                        "research_plan": result["research_plan"],
                        "source_assessments": result["source_assessments"],
                        "evidence_matrix": result["evidence_matrix"],
                        "quality_checks": result["quality_checks"],
                        "generated_at": datetime.now(timezone.utc).isoformat(),
                    },
                )
            )
        except Exception as exc:  # pragma: no cover
            event_queue.put(("error", {"message": str(exc)}))
        finally:
            event_queue.put(("close", {}))

    threading.Thread(target=worker, daemon=True).start()

    def event_generator() -> Generator[str, None, None]:
        while True:
            event_name, payload_data = event_queue.get()
            if event_name == "close":
                break
            yield _sse_event(event_name, payload_data)

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@router.post("/research/pdf")
def export_pdf(payload: PdfRequest) -> StreamingResponse:
    try:
        pdf_bytes = build_pdf(payload.title, payload.report_markdown)
    except Exception as exc:  # pragma: no cover
        raise HTTPException(status_code=500, detail=str(exc)) from exc

    return StreamingResponse(
        BytesIO(pdf_bytes),
        media_type="application/pdf",
        headers={"Content-Disposition": 'attachment; filename="research-report.pdf"'},
    )
