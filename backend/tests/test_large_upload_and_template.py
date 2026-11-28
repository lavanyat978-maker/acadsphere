"""Large syllabus ingestion (embedding batches) and the college paper template."""
from __future__ import annotations

import io

import httpx
import pytest

from app.ai import embedder as embedder_module
from app.core.config import settings
from app.rag.pipeline import chunk_text
from app.services.paper_assembly import build_sections, render_paper_payload
from app.services.print_service import render_paper_pdf


class _FakeResponse:
    def __init__(self, status_code: int, body: dict):
        self.status_code = status_code
        self._body = body

    def json(self):
        return self._body

    def raise_for_status(self):
        if self.status_code >= 400:
            raise httpx.HTTPStatusError(
                "error", request=httpx.Request("POST", "http://x"), response=httpx.Response(self.status_code)
            )


def _fake_client(calls: list[int], limit: int = 100):
    class FakeClient:
        def __init__(self, *args, **kwargs): ...
        def __enter__(self): return self
        def __exit__(self, *args): return False

        def post(self, url, headers=None, json=None):
            size = len(json["input"])
            calls.append(size)
            if size > limit:  # what Gemini's OpenAI-compatible endpoint does
                return _FakeResponse(400, {"error": "batch too large"})
            return _FakeResponse(200, {"data": [{"index": i, "embedding": [float(i)]} for i in range(size)]})

    return FakeClient


def test_large_document_is_embedded_in_batches(monkeypatch):
    monkeypatch.setattr(settings, "LLM_API_KEY", "test-key")
    calls: list[int] = []
    monkeypatch.setattr(embedder_module.httpx, "Client", _fake_client(calls))
    text = ("Transactions guarantee atomicity and isolation in a relational database. " * 12 + "\n\n") * 400
    chunks = chunk_text(text)
    assert len(chunks) > 200  # a ~1-2 MB syllabus yields far more chunks than one request allows
    vectors = embedder_module.OpenAIEmbedder().embed(chunks)
    assert len(vectors) == len(chunks)
    assert max(calls) <= embedder_module.OpenAIEmbedder.BATCH_SIZE


def test_embedding_failure_reports_the_reason(monkeypatch):
    monkeypatch.setattr(settings, "LLM_API_KEY", "test-key")
    monkeypatch.setattr(embedder_module.httpx, "Client", _fake_client([], limit=0))
    with pytest.raises(embedder_module.EmbeddingError, match="HTTP 400"):
        embedder_module.OpenAIEmbedder().embed(["some text"])


def _question(i: int, marks: int, text: str) -> dict:
    return {
        "id": str(i), "question_text": text, "marks": marks, "topic_name": "T", "topic_id": "t",
        "difficulty": "MEDIUM", "bloom_level": "UNDERSTAND", "expected_answer": "Key points.",
    }


def test_generated_paper_uses_the_college_template():
    questions = [
        _question(1, 10, "Explain the ACID properties of a transaction."),
        _question(2, 2, "Define a primary key."),
        _question(3, 2, "Define a foreign key."),
    ]
    payload = render_paper_payload(
        exam={
            "subject": "Database Management Systems", "subject_code": "MCA201",
            "exam_type": "Internal Assessment 1", "exam_date": "2026-12-05T09:30:00+00:00",
            "duration_minutes": 90, "instructions": "Answer all questions.", "total_marks": 14,
            "paper_version": 1, "department": "Computer Applications",
        },
        sections=build_sections(questions),
        questions=questions,
        institution="Praxis Institute of Technology",
    )
    from pypdf import PdfReader

    text = PdfReader(io.BytesIO(render_paper_pdf(payload, "Controlled copy 1/3"))).pages[0].extract_text()
    for expected in (
        "PRAXIS INSTITUTE OF TECHNOLOGY",
        "Department of Computer Applications",
        "INTERNAL ASSESSMENT 1",
        "Register No.",
        "Max. Marks",
        "1 Hour 30 Minutes",
        "SECTION - A",
        "SECTION - B",
        "(2 x 2 = 4 Marks)",
        "END OF QUESTION PAPER",
    ):
        assert expected in text, expected
