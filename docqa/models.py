"""Shared value types."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass
class Hit:
    chunk_id: str
    doc_id: str
    page: int
    section: str
    content_type: str
    content: str
    score: float
