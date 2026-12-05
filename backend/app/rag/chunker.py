"""Clause-aware chunking: one chunk per clause or PO line, never a blind sliding window.

Markdown format used by data/kb/*.md:
    # <source name>      (document, e.g. "BRT-2025 contract" or "PO-114")
    ## <location>        (clause, e.g. "cl. 4.2 Payment terms")
    body text
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Optional


@dataclass
class Chunk:
    id: str
    source: str
    loc: str
    text: str
    untrusted: bool = False
    vendor: Optional[str] = None  # metadata used to filter retrieval to one vendor


def chunk_markdown(text: str, prefix: str = "") -> list[Chunk]:
    chunks: list[Chunk] = []
    source, loc, body = "", "", []
    vendor: Optional[str] = None

    def flush() -> None:
        if source and loc and body:
            content = " ".join(s.strip() for s in body if s.strip())
            if content:
                chunks.append(Chunk(id=f"{prefix}{source}|{loc}", source=source, loc=loc, text=content, vendor=vendor))

    for line in text.splitlines():
        if line.startswith("# "):
            flush()
            source, loc, body, vendor = line[2:].strip(), "", [], None
        elif not loc and line.lower().startswith("vendor:"):
            vendor = line.split(":", 1)[1].strip() or None
        elif line.startswith("## "):
            flush()
            loc, body = line[3:].strip(), []
        else:
            body.append(line)
    flush()
    return chunks


def load_directory(path: Path) -> list[Chunk]:
    out: list[Chunk] = []
    for f in sorted(path.glob("*.md")):
        out.extend(chunk_markdown(f.read_text(encoding="utf-8"), prefix=f"{f.stem}:"))
    return out
