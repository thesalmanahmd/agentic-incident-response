"""Knowledge base: documents become searchable passages in a Qdrant vector database."""

import io
import os
import re
import unicodedata
import uuid
from dataclasses import dataclass
from pathlib import PurePath

from qdrant_client import QdrantClient, models

COLLECTION = "knowledge"
MODEL = "BAAI/bge-small-en-v1.5"
SIZE = 900  # characters per passage
OVERLAP = 150
# Below this similarity a passage is treated as unrelated. Measured on the sample documents.
MIN_SCORE = 0.6
TYPES = {".pdf", ".md", ".txt"}


class BadFile(Exception):
    """The file cannot be used. The knowledge base was not changed."""


@dataclass(frozen=True)
class Passage:
    file: str
    page: int
    text: str
    score: float


def read(name: str, data: bytes) -> list[tuple[int, str]]:
    """Return the text of each page. Text files count as one page."""
    kind = PurePath(name).suffix.lower()
    if kind not in TYPES:
        raise BadFile(f"{name}: use PDF, Markdown or text files")
    if kind == ".pdf":
        from pypdf import PdfReader

        try:
            pages = [page.extract_text() or "" for page in PdfReader(io.BytesIO(data)).pages]
        except Exception as error:  # pypdf raises many types for damaged files
            raise BadFile(f"{name}: this PDF cannot be read") from error
    else:
        pages = [data.decode("utf-8", errors="replace")]
    found = [(number, text.strip()) for number, text in enumerate(pages, 1) if text.strip()]
    if not found:
        raise BadFile(f"{name}: no text found. A scanned PDF needs OCR first")
    return found


def split(text: str) -> list[str]:
    """Cut text into overlapping passages, preferring paragraph and sentence ends."""
    # PDF text often holds joined letters such as "ﬁ". Turn them back into normal ones.
    text = re.sub(r"[ \t]+", " ", unicodedata.normalize("NFKC", text)).strip()
    parts, start = [], 0
    while start < len(text):
        end = min(start + SIZE, len(text))
        if end < len(text):
            window = text[start + SIZE // 2 : end]
            cut = max(window.rfind("\n\n"), window.rfind(". "), window.rfind("\n"))
            if cut > 0:
                end = start + SIZE // 2 + cut + 1
        parts.append(text[start:end].strip())
        if end == len(text):
            break
        start = end - OVERLAP
    return [part for part in parts if part]


class Embedder:
    """A small embedding model that runs locally on the CPU."""

    def __init__(self):
        from fastembed import TextEmbedding

        self.model = TextEmbedding(MODEL)

    def passages(self, texts: list[str]) -> list[list[float]]:
        return [vector.tolist() for vector in self.model.embed(texts)]

    def query(self, text: str) -> list[float]:
        return next(iter(self.model.query_embed(text))).tolist()


def connect() -> QdrantClient:
    """Use a Qdrant server when QDRANT_URL is set, otherwise a local folder."""
    if url := os.environ.get("QDRANT_URL"):
        return QdrantClient(url=url)
    return QdrantClient(path=os.environ.get("KNOWLEDGE_DIR", ".incident/knowledge"))


class Knowledge:
    def __init__(self, client: QdrantClient | None = None, embedder=None):
        self.client = client or connect()
        self.embedder = embedder or Embedder()
        if not self.client.collection_exists(COLLECTION):
            size = len(self.embedder.query("size"))
            self.client.create_collection(
                COLLECTION,
                vectors_config=models.VectorParams(size=size, distance=models.Distance.COSINE),
            )

    @staticmethod
    def _only(file: str) -> models.Filter:
        return models.Filter(
            must=[models.FieldCondition(key="file", match=models.MatchValue(value=file))]
        )

    def add(self, name: str, data: bytes) -> int:
        """Import one file and return its number of passages. The same name is replaced."""
        name = PurePath(name.replace("\\", "/")).name
        passages = [(page, part) for page, text in read(name, data) for part in split(text)]
        vectors = self.embedder.passages([part for _, part in passages])
        points = [
            models.PointStruct(
                id=str(uuid.uuid5(uuid.NAMESPACE_URL, f"{name}#{index}")),
                vector=vector,
                payload={"file": name, "page": page, "text": part},
            )
            for index, ((page, part), vector) in enumerate(zip(passages, vectors, strict=True))
        ]
        # Everything is ready, so the old version can go.
        self.remove(name)
        self.client.upsert(COLLECTION, points)
        return len(points)

    def remove(self, name: str) -> None:
        self.client.delete(COLLECTION, models.FilterSelector(filter=self._only(name)))

    def files(self) -> dict[str, int]:
        """Imported files with their number of passages."""
        counts: dict[str, int] = {}
        offset = None
        while True:
            points, offset = self.client.scroll(
                COLLECTION, limit=500, offset=offset, with_payload=["file"]
            )
            for point in points:
                name = point.payload["file"]
                counts[name] = counts.get(name, 0) + 1
            if offset is None:
                return dict(sorted(counts.items()))

    def search(self, query: str, limit: int = 4) -> list[Passage]:
        hits = self.client.query_points(
            COLLECTION,
            query=self.embedder.query(query),
            limit=limit,
            score_threshold=MIN_SCORE,
        ).points
        return [Passage(**hit.payload, score=round(hit.score, 3)) for hit in hits]
