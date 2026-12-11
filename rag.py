import hashlib
import heapq
import json
import re
from functools import lru_cache
from pathlib import Path
from typing import Iterable

from pypdf import PdfReader


CHUNK_SIZE = 900
CHUNK_OVERLAP = 150
EMBEDDING_DIMENSIONS = 768
MAX_PDF_PAGES = 50


def extract_text(path: Path) -> str:
    if path.suffix.lower() == ".pdf":
        reader = PdfReader(str(path))
        pages = []
        for page_number, page in enumerate(reader.pages[:MAX_PDF_PAGES], start=1):
            page_text = page.extract_text() or ""
            if page_text.strip():
                pages.append(f"[Page {page_number}]\n{page_text}")
        return "\n\n".join(pages)
    if path.suffix.lower() in {".txt", ".md", ".csv"}:
        return path.read_text(encoding="utf-8", errors="replace")
    raise ValueError(f"Unsupported file type: {path.suffix}")


def split_text(text: str, chunk_size: int = CHUNK_SIZE, overlap: int = CHUNK_OVERLAP) -> list[str]:
    text = re.sub(r"\s+", " ", text).strip()
    if not text:
        return []

    chunks = []
    start = 0
    while start < len(text):
        end = min(start + chunk_size, len(text))
        if end < len(text):
            break_at = text.rfind(" ", start + chunk_size // 2, end)
            if break_at != -1:
                end = break_at
        chunks.append(text[start:end].strip())
        if end == len(text):
            break
        start = end - overlap
        if start < 0:
            start = 0
    return chunks


@lru_cache(maxsize=4096)
def embed_text(text: str) -> list[float]:
    vector = [0.0] * EMBEDDING_DIMENSIONS
    words = re.findall(r"[a-zA-Z]{2,}", text.lower())
    if not words:
        return vector

    word_counts: dict[str, int] = {}
    for word in words:
        word_counts[word] = word_counts.get(word, 0) + 1

    for word, count in word_counts.items():
        digest = hashlib.blake2b(word.encode("utf-8"), digest_size=4).digest()
        index = int.from_bytes(digest, "little") % EMBEDDING_DIMENSIONS
        vector[index] += count

    norm = sum(value * value for value in vector) ** 0.5
    return [value / norm for value in vector] if norm else vector


def cosine_similarity(left: list[float], right: list[float]) -> float:
    return sum(a * b for a, b in zip(left, right))


class LocalRAG:
    def __init__(self, index_path: Path, persist: bool = True):
        self.index_path = index_path
        self.persist = persist
        self.documents: list[dict] = []
        self.load()

    def load(self) -> None:
        if self.persist and self.index_path.exists():
            self.documents = json.loads(self.index_path.read_text(encoding="utf-8"))

    def save(self) -> None:
        if not self.persist:
            return
        self.index_path.parent.mkdir(parents=True, exist_ok=True)
        self.index_path.write_text(json.dumps(self.documents, ensure_ascii=False), encoding="utf-8")

    def clear(self) -> None:
        self.documents = []
        if self.persist and self.index_path.exists():
            self.index_path.unlink()

    def remove_source(self, source_name: str) -> int:
        previous_count = len(self.documents)
        self.documents = [
            item for item in self.documents if item["source"] != source_name
        ]
        removed = previous_count - len(self.documents)
        if removed:
            self.save()
        return removed

    def index_files(self, paths: Iterable[Path]) -> int:
        added = 0
        for path in paths:
            path = Path(path)
            try:
                text = extract_text(path)
            except (ValueError, OSError) as exc:
                raise ValueError(f"{path.name}: {exc}") from exc

            self.documents = [
                item for item in self.documents if item["source"] != path.name
            ]

            for chunk in split_text(text):
                self.documents.append(
                    {
                        "source": path.name,
                        "text": chunk,
                        "embedding": embed_text(chunk),
                    }
                )
                added += 1
        self.save()
        return added

    def retrieve(self, query: str, top_k: int = 4) -> list[dict]:
        if not self.documents:
            return []
        if top_k <= 0:
            return []
        query_embedding = embed_text(query)
        ranked = heapq.nlargest(
            top_k,
            (
                (cosine_similarity(query_embedding, item["embedding"]), item)
                for item in self.documents
                if item.get("embedding")
            ),
            key=lambda result: result[0],
        )
        return [{"score": score, **item} for score, item in ranked[:top_k] if score > 0]