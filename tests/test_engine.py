import pytest

from incident_response.correlate import correlate, upstream
from incident_response.detect import Anomaly, detect
from incident_response.evaluate import analyse, evaluate
from incident_response.simulate import database_outage

NORMAL = [100.0, 102.0, 98.0, 101.0, 99.0] * 12


def anomaly(service, start):
    return Anomaly(service, "latency_ms", start, 10)


def test_sustained_change_is_found_at_its_start():
    assert detect("api", "latency_ms", NORMAL + [200.0] * 5).start == len(NORMAL)


@pytest.mark.parametrize("tail", [[500.0], [500.0, 100.0, 500.0, 100.0], [101.0] * 9])
def test_spikes_and_normal_noise_are_ignored(tail):
    assert detect("api", "latency_ms", NORMAL + tail) is None


def test_drops_count_as_anomalies():
    assert detect("api", "requests", NORMAL + [10.0] * 4)


def test_flat_and_short_series_are_safe():
    assert detect("api", "errors", [0.0] * 60) is None
    assert detect("api", "errors", [1.0, 2.0]) is None


def test_dependency_beats_timing():
    topology = {"web": {"api"}, "api": {"db"}, "db": set()}
    # The database's metric arrives late, but both others depend on it.
    incidents = correlate([anomaly("web", 50), anomaly("api", 51), anomaly("db", 52)], topology)
    assert len(incidents) == 1
    assert incidents[0].causes[0].service == "db"


def test_unrelated_services_stay_separate():
    incidents = correlate([anomaly("a", 50), anomaly("b", 50)], {"a": set(), "b": set()})
    assert len(incidents) == 2


def test_same_service_far_apart_in_time_stays_separate():
    assert len(correlate([anomaly("a", 10), anomaly("a", 60)], {})) == 2


def test_dependency_cycles_do_not_hang():
    assert upstream("a", {"a": {"b"}, "b": {"a"}}) == {"b"}


def test_accuracy_does_not_regress():
    result = evaluate(200)
    assert result["root cause ranked first"] >= 0.6
    assert result["root cause ranked first"] > result["baseline: first to change"] + 0.1
    assert result["false alarms on healthy runs"] <= 0.02


def test_example_outage_is_one_incident_caused_by_the_database():
    alerts, incidents = analyse(database_outage())
    assert (alerts, len(incidents)) == (10, 1)
    assert incidents[0].causes[0].service == "postgres"
    assert min(incidents[0].anomalies, key=lambda a: a.start).service != "postgres"
