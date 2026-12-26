"""Local runbook search using TF-IDF. No network and no model needed."""

import math
import re
from collections import Counter
from dataclasses import dataclass
from importlib import resources


@dataclass(frozen=True)
class Runbook:
    name: str
    title: str
    action: str | None
    text: str


def _tokens(text: str) -> list[str]:
    return re.findall(r"[a-z0-9]+", text.lower())


def load() -> list[Runbook]:
    books = []
    for path in sorted(
        resources.files(__package__).joinpath("data/runbooks").iterdir(), key=lambda p: p.name
    ):
        text = path.read_text(encoding="utf-8")
        action = re.search(r"^Action: (\w+)$", text, re.MULTILINE).group(1)
        title = text.splitlines()[0].removeprefix("# ")
        books.append(Runbook(path.name, title, None if action == "none" else action, text))
    return books


def search(query: str, books: list[Runbook] | None = None) -> tuple[Runbook, float] | None:
    """Return the closest runbook and its cosine score, or None if nothing matches."""
    books = books or load()
    documents = [Counter(_tokens(book.text)) for book in books]
    seen_in = Counter(word for document in documents for word in document)

    def vector(counts: Counter) -> dict[str, float]:
        return {
            word: count * math.log(1 + len(books) / seen_in[word])
            for word, count in counts.items()
            if word in seen_in
        }

    def norm(values: dict[str, float]) -> float:
        return math.sqrt(sum(value * value for value in values.values()))

    wanted = vector(Counter(_tokens(query)))
    if not wanted:
        return None
    scored = []
    for book, document in zip(books, documents, strict=True):
        weights = vector(document)
        dot = sum(value * weights.get(word, 0) for word, value in wanted.items())
        scored.append((dot / (norm(wanted) * norm(weights)), book))
    score, book = max(scored, key=lambda item: item[0])
    return (book, score) if score > 0 else None
