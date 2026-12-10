from __future__ import annotations

from pathlib import Path

from app.agent.tailer import PowerLogTailer


def test_tailer_reads_appended_lines_and_buffers_partial(tmp_path: Path) -> None:
    log = tmp_path / "Power.log"
    log.write_text("line one\nline two\n", encoding="utf-8")

    tailer = PowerLogTailer(log, offset=0)
    first = tailer.poll()
    assert first.error is None
    assert first.lines == ["line one", "line two"]
    assert first.offset == log.stat().st_size

    with log.open("a", encoding="utf-8") as handle:
        handle.write("partial")

    second = tailer.poll()
    assert second.lines == []
    assert second.offset > 0

    with log.open("a", encoding="utf-8") as handle:
        handle.write(" complete\nthird\n")

    third = tailer.poll()
    assert third.lines == ["partial complete", "third"]


def test_tailer_reports_missing_file(tmp_path: Path) -> None:
    tailer = PowerLogTailer(tmp_path / "missing.log")
    result = tailer.poll()
    assert result.error is not None
    assert result.lines == []


def test_tailer_detects_truncation_as_rotation(tmp_path: Path) -> None:
    log = tmp_path / "Power.log"
    log.write_text("a" * 200 + "\n" + "b" * 200 + "\n", encoding="utf-8")
    tailer = PowerLogTailer(log, offset=0)
    tailer.poll()
    old_size = tailer.offset
    assert old_size > 0

    log.write_text("fresh\n", encoding="utf-8")
    result = tailer.poll()
    assert result.rotated is True
    assert result.lines == ["fresh"]
    assert result.offset == log.stat().st_size


def test_tailer_respects_max_bytes_per_poll(tmp_path: Path) -> None:
    log = tmp_path / "Power.log"
    log.write_text("".join(f"line {index}\n" for index in range(100)), encoding="utf-8")
    tailer = PowerLogTailer(log, offset=0, max_bytes_per_poll=40)
    result = tailer.poll()
    assert result.lines
    assert result.offset < log.stat().st_size
