import re

import pytest

pytest.importorskip("qdrant_client")
pytest.importorskip("fastapi")

from fastapi.testclient import TestClient
from qdrant_client import QdrantClient

from incident_response import assistant, report
from incident_response.knowledge import BadFile, Knowledge, Passage, split
from incident_response.studio import DATA, create_app

HEADERS = {"X-Studio": "1"}


KNOWN = ["memory", "killed", "signal", "disk", "image", "registry", "recovery", "password"]


class Words:
    """A tiny stand-in for the embedding model: one dimension per known word."""

    def query(self, text):
        found = re.findall(r"[a-z]+", text.lower())
        return [float(found.count(word)) for word in KNOWN] + [0.01]

    def passages(self, texts):
        return [self.query(text) for text in texts]


@pytest.fixture
def knowledge():
    return Knowledge(QdrantClient(":memory:"), Words())


@pytest.fixture
def client(knowledge, tmp_path, monkeypatch):
    monkeypatch.setenv("INCIDENT_STATE", str(tmp_path / "state.json"))
    model = lambda system, user: "PostgreSQL reached its memory limit."
    return TestClient(create_app(knowledge, model), headers=HEADERS)


def pdf():
    return DATA.joinpath("samples/postgres-memory-guide.pdf").read_bytes()


def test_pdf_passages_keep_their_page(knowledge):
    knowledge.add("guide.pdf", pdf())
    best = knowledge.search("killed by signal, memory recovery")[0]
    assert (best.file, best.page) == ("guide.pdf", 1)


def test_importing_again_replaces_the_old_version(knowledge):
    knowledge.add("a.md", b"memory " * 900)
    assert knowledge.files()["a.md"] > 1
    knowledge.add("a.md", b"disk")
    assert knowledge.files() == {"a.md": 1}
    assert knowledge.search("memory") == []


@pytest.mark.parametrize(
    ("name", "data"), [("a.exe", b"x"), ("a.pdf", b"not a pdf"), ("a.md", b"  ")]
)
def test_bad_file_changes_nothing(knowledge, name, data):
    with pytest.raises(BadFile):
        knowledge.add(name, data)
    assert knowledge.files() == {}


def test_split_loses_no_words():
    words = [f"w{n}" for n in range(900)]
    parts = split(" ".join(words))
    assert set(words) == {word for part in parts for word in part.split() if word in words}


def test_unknown_topic_does_not_ask_the_model(knowledge):
    knowledge.add("a.md", b"memory")

    def model(system, user):
        raise AssertionError("the model must not guess")

    assert assistant.answer("holiday plans?", knowledge, model)["answer"] == assistant.NOT_FOUND


SOURCES = [
    Passage("a.md", 1, "The container reached its memory limit.", 0.9),
    Passage("b.md", 4, "Raise the memory limit to 768 Mi. Limit connections with a pooler.", 0.8),
]


def test_the_system_adds_the_right_reference_when_the_model_is_wrong():
    text = "The container reached its memory limit [2]. Limit connections with a pooler. [1]"
    assert assistant.keep_supported(text, SOURCES) == (
        "The container reached its memory limit [1]. Limit connections with a pooler [2].",
        0,
    )


@pytest.mark.parametrize(
    "invented",
    [
        "Raise the memory limit to 999 Mi.",
        "Ask the database vendor for a licence.",
        "Reboot nodes.",
    ],
)
def test_sentences_without_support_are_removed(invented):
    assert assistant.keep_supported(invented, SOURCES) == ("", 1)


def test_model_never_sees_values_from_the_log(knowledge):
    knowledge.add("a.md", b"killed by signal")
    seen = []

    def model(system, user):
        seen.append(user)
        return ""

    text = "2026-01-10T03:00:00Z app INFO ok\n" * 8
    text += "2026-01-10T03:01:00Z app FATAL killed by signal 9 token=hunter2 at 10.1.2.3\n"
    report.build("x.log", text, knowledge, model)
    assert "killed by signal" in seen[0]
    assert "hunter2" not in seen[0]
    assert "10.1.2.3" not in seen[0]


def test_report_is_complete_without_the_model(knowledge):
    def model(system, user):
        raise assistant.Offline("the language model is not available")

    knowledge.add("guide.pdf", pdf())
    log = DATA.joinpath("samples/sample-outage.log").read_text(encoding="utf-8")
    result = report.build("sample.log", log, knowledge, model)
    assert result["alert"]["service"] == "postgres"
    assert "guide.pdf, page 1" in result["markdown"]
    assert "not available" in result["note"]


def test_import_several_files_then_analyse(client):
    files = [
        ("files", ("guide.pdf", pdf())),
        ("files", ("b.md", b"disk")),
        ("files", ("c.exe", b"")),
    ]
    loaded = client.post("/api/files", files=files).json()
    assert set(loaded["added"]) == {"guide.pdf", "b.md"}
    assert len(loaded["failed"]) == 1
    result = client.post("/api/logs/sample").json()
    assert result["alert"]["severity"] == "critical"
    assert re.fullmatch(r"PostgreSQL reached its memory limit \[\d\]\.", result["explanation"])
    assert client.delete("/api/files/b.md").json().keys() == {"guide.pdf"}


def test_studio_cannot_change_production(client):
    assert (
        client.post("/api/respond", json={"service": "production/postgres"}).json()["outcome"]
        == "engineer"
    )
    assert (
        client.post("/api/respond", json={"service": "staging/postgres"}).json()["outcome"]
        == "fixed"
    )
    assert client.post("/api/respond", json={"service": "nope"}).status_code == 400


def test_other_websites_are_refused(client):
    assert client.post("/api/samples", headers={"X-Studio": ""}).status_code == 403
    assert client.get("/api/files", headers={"Host": "evil.example"}).status_code == 400
    assert client.get("/").status_code == 200
