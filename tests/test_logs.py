import pytest

from incident_response.cli import main
from incident_response.logs import alerts, parse, pattern


@pytest.mark.parametrize(
    ("first", "second"),
    [
        ("order 81 saved in 4 ms", "order 97 saved in 31 ms"),
        ("client 10.0.0.1:5432 left", "client 10.2.0.9:61 left"),
        ("login failed uid=0 user=root", "login failed uid=7 user=admin"),
        ("Failed password for root from 1.2.3.4", "Failed password for bob from 4.3.2.1"),
    ],
)
def test_equal_events_share_a_pattern(first, second):
    assert pattern(first) == pattern(second)


def test_different_events_stay_apart():
    assert pattern("order 81 saved") != pattern("order 81 deleted")


@pytest.mark.parametrize(
    ("raw", "service", "message"),
    [
        ("2026-01-10T03:00:04Z postgres LOG: ready", "postgres", "LOG: ready"),
        ("[pod/api-1/api] 2026-01-10T03:00:04.123456Z started", "api-1/api", "started"),
        ("2026-01-10T03:00:04+0500 host sshd[12]: closed", "sshd", "closed"),
        ("Dec 10 06:55:46 host sshd[24200]: closed", "sshd", "closed"),
        ("2015-07-29 17:41:44,747 - WARN  [a:1] - broken", "file", "WARN  [a:1] - broken"),
    ],
)
def test_common_formats_are_read(raw, service, message):
    (line,) = parse(raw, "file")
    assert (line.service, line.message) == (service, message)


def test_lines_without_a_time_are_skipped():
    assert parse("  at main.py line 4\n\nFoo 10 06:55:46 host a[1]: b") == []


def log(*messages):
    return parse(
        "\n".join(
            f"2026-01-10T03:{n // 60:02}:{n % 60:02}Z app {m}" for n, m in enumerate(messages)
        )
    )


def test_healthy_log_raises_nothing():
    assert alerts(log(*["INFO request served"] * 100)) == []


def test_new_problem_is_critical_and_known_noise_is_not_reported():
    lines = log(*["WARN retry 1", "INFO ok"] * 9, "FATAL no space left on device")
    (found,) = alerts(lines)
    assert (found.severity, found.kind) == ("critical", "new")
    assert "retry" not in str(found.evidence)


def test_problem_that_was_there_from_the_start_is_found_when_it_repeats():
    (found,) = alerts(log(*["ERROR payment refused"] * 40))
    assert (found.kind, found.evidence[0].count) == ("repeated", 40)


def test_a_word_inside_an_info_line_is_not_a_problem():
    assert alerts(log(*["INFO ok"] * 20, "INFO session timeout is 30")) == []


def test_command_reads_the_sample_and_reports_a_missing_file(capsys, tmp_path):
    assert main(["logs"]) == 0
    assert "critical, new problem on postgres" in capsys.readouterr().out
    assert main(["logs", str(tmp_path / "none.log")]) == 1
