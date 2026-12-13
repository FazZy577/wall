"""ROB-2: the JSON is written first and atomically, the terminal can never fail the run,
an internal error always leaves a trace without listing data, and links are real.

Offline: a paced fake marketplace, a fake clock, no network.
"""

import ast
import io
import json
import re
from collections.abc import AsyncIterator, Mapping, Sequence
from contextlib import asynccontextmanager
from copy import deepcopy
from pathlib import Path
from typing import Any

import pytest

import presentation.cli.main as cli_main
from domain.entities.request_run import RequestOutcome
from domain.interfaces.marketplace_search import IMarketplaceSearch
from infrastructure.marketplaces.request_pacer import RequestPacer
from presentation.cli.composition import build_operational_runtime
from presentation.cli.config import AppConfig
from tests.integration.test_cli_scan_offline import (
    _GTA_QUERY,
    _success_responses,
    _write_config,
)
from tests.unit.test_request_pacer_rob1 import FakeClock

pytestmark = pytest.mark.integration

ROOT = Path(__file__).resolve().parents[2]
TERMINAL_REPORT = ROOT / "src" / "presentation" / "cli" / "terminal_report.py"
SECRET = "Lote SECRETO de vendedor 612 345 678"
REQUEST_LINE = re.compile(
    r"^request=\d+ kind=(search|page|comparables) at=\S+Z pause=(-|\d+\.\d{2}s) "
    r"slept=(-|\d+\.\d{2}s) "  # ROB-3: the part of the pause the pacer slept
    r"duration=(-|\d+\.\d{2}s) outcome=(OK|BLOCKED_HTTP|BLOCKED_CHALLENGE|NO_RESPONSE|ERROR)$"
)


class _PacedOffline(IMarketplaceSearch):
    """Paced like the real client (acquire, request, record). The candidate search and
    the comparables search use the same words, so answers are given in call order."""

    def __init__(
        self, answers: Mapping[str, Sequence[Sequence[dict[str, Any]]]], pacer: RequestPacer
    ) -> None:
        self.answers = {key.casefold(): list(value) for key, value in answers.items()}
        self.pacer = pacer
        self.calls: list[str] = []

    async def search_listings(
        self, keywords: str, latitude: float, longitude: float, max_results: int
    ) -> list[dict[str, Any]]:
        del latitude, longitude
        await self.pacer.acquire(keywords)
        self.calls.append(keywords)
        queue = self.answers.get(" ".join(keywords.casefold().split()), [])
        listings = list(queue.pop(0)) if len(queue) > 1 else list(queue[0] if queue else [])
        self.pacer.record(RequestOutcome.OK, keywords)
        return deepcopy(listings)[:max_results]


def _responses(
    *, title: str = "GTA V PS4 juego individual \u2603", slug: bool = True
) -> dict[str, Sequence[Sequence[dict[str, Any]]]]:
    base = _success_responses()
    individual = dict(base[_GTA_QUERY][0])
    individual["title"] = title
    if slug:
        individual["web_slug"] = "gta-v-ps4-juego-individual-1000000042"
    else:
        del individual["web_slug"]
    comparables = list(base["grand theft auto v ps4"])
    return {"grand theft auto v ps4": ([individual], comparables)}


def _patch(
    monkeypatch: pytest.MonkeyPatch, responses: Mapping[str, Sequence[Sequence[dict[str, Any]]]]
) -> None:
    clock = FakeClock()
    pacer = RequestPacer(2.0, 0.0, 100, clock=clock, sleeper=clock.sleep)
    marketplace = _PacedOffline(responses, pacer)

    @asynccontextmanager
    async def open_runtime(config: AppConfig) -> AsyncIterator[Any]:
        yield build_operational_runtime(config, marketplace, pacer)

    monkeypatch.setattr(cli_main, "open_operational_runtime", open_runtime)


async def _scan(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    *,
    responses: Mapping[str, Sequence[Sequence[dict[str, Any]]]] | None = None,
    json_path: str | None = "scan.json",
) -> int:
    config_path = tmp_path / "config.toml"
    _write_config(config_path, json_path=json_path)
    _patch(monkeypatch, responses if responses is not None else _responses())
    return await cli_main.run_scan(config_path, confirm_live=True)


def _report(tmp_path: Path) -> dict[str, Any]:
    return json.loads((tmp_path / "scan.json").read_text(encoding="utf-8"))  # type: ignore[no-any-return]


def _assert_complete(report: dict[str, Any]) -> None:
    assert report.get("internal_error") is None
    assert len(report["individual_opportunities"]) == 1
    assert report["run_status"]["status"] == "COMPLETE"
    assert report["summary"]["unique_candidates"] == 1


@pytest.mark.asyncio
async def test_a_cp1251_terminal_cannot_lose_the_json(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    buffer = io.BytesIO()
    monkeypatch.setattr(cli_main.sys, "stdout", io.TextIOWrapper(buffer, encoding="cp1251"))
    code = await _scan(tmp_path, monkeypatch)
    assert code == 0
    _assert_complete(_report(tmp_path))
    cli_main.sys.stdout.flush()
    assert b"SEARCH EXECUTION" in buffer.getvalue()


class _StrictCp1251Stdout:
    """A stream that cannot be reconfigured and refuses characters outside cp1251."""

    encoding = "cp1251"

    def __init__(self) -> None:
        self.written: list[str] = []

    def write(self, text: str) -> int:
        text.encode("cp1251")  # strict: raises UnicodeEncodeError
        self.written.append(text)
        return len(text)

    def flush(self) -> None:
        pass


@pytest.mark.asyncio
async def test_without_reconfigure_the_terminal_replaces_what_it_cannot_encode(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    stdout = _StrictCp1251Stdout()
    monkeypatch.setattr(cli_main.sys, "stdout", stdout)
    code = await _scan(tmp_path, monkeypatch)
    assert code == 0
    _assert_complete(_report(tmp_path))
    text = "".join(stdout.written)
    assert "SEARCH EXECUTION" in text and "☃" not in text and "?" in text


class _BrokenStdout:
    encoding = "utf-8"

    def write(self, text: str) -> int:
        raise OSError("the console went away")

    def flush(self) -> None:
        raise OSError("the console went away")


@pytest.mark.asyncio
async def test_a_stdout_that_raises_never_changes_the_exit_code(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(cli_main.sys, "stdout", _BrokenStdout())
    code = await _scan(tmp_path, monkeypatch)
    assert code == 0
    _assert_complete(_report(tmp_path))


@pytest.mark.asyncio
async def test_a_terminal_report_that_fails_to_render_keeps_the_json_and_the_code(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def broken(*args: object, **kwargs: object) -> str:
        raise RuntimeError(SECRET)

    monkeypatch.setattr(cli_main, "render_terminal_report", broken)
    code = await _scan(tmp_path, monkeypatch)
    assert code == 0
    _assert_complete(_report(tmp_path))
    assert SECRET not in capsys.readouterr().err


@pytest.mark.asyncio
async def test_the_json_is_written_before_the_terminal(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    seen: list[bool] = []
    original = cli_main.render_terminal_report

    def spy(*args: Any, **kwargs: Any) -> str:
        seen.append((tmp_path / "scan.json").exists())
        return original(*args, **kwargs)

    monkeypatch.setattr(cli_main, "render_terminal_report", spy)
    assert await _scan(tmp_path, monkeypatch) == 0
    assert seen == [True]


@pytest.mark.asyncio
async def test_an_internal_error_after_the_searches_leaves_a_trace_and_a_minimal_json(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def broken(*args: object, **kwargs: object) -> dict[str, Any]:
        raise RuntimeError(SECRET)

    monkeypatch.setattr(cli_main, "build_json_report", broken)
    code = await _scan(tmp_path, monkeypatch)
    assert code == 70

    trace_path = tmp_path / "error_trace.txt"
    trace = trace_path.read_text(encoding="utf-8")
    assert "RuntimeError" in trace and "main.py" in trace
    for listing_text in (SECRET, "SECRETO", "612 345 678", "GTA V PS4", "juego individual"):
        assert listing_text not in trace

    report = _report(tmp_path)
    assert report["internal_error"] is True
    assert report["run_status"]["requests_made"] == 2
    assert report["run_status"]["status"] == "COMPLETE"
    assert "SECRETO" not in json.dumps(report)

    err = capsys.readouterr().err
    assert "Internal error while running scan." in err
    assert str(trace_path) in err
    assert "SECRETO" not in err


@pytest.mark.asyncio
async def test_without_a_json_path_the_trace_still_goes_to_an_output_folder(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def broken(*args: object, **kwargs: object) -> int:
        raise RuntimeError(SECRET)

    monkeypatch.setattr(cli_main, "_execution_exit_code", broken)
    assert await _scan(tmp_path, monkeypatch, json_path=None) == 70
    traces = list((tmp_path / "output").glob("*/error_trace.txt"))
    assert len(traces) == 1
    assert "SECRETO" not in traces[0].read_text(encoding="utf-8")
    minimal = json.loads((traces[0].parent / "scan_error.json").read_text(encoding="utf-8"))
    assert minimal["internal_error"] is True


@pytest.mark.asyncio
async def test_an_internal_error_never_overwrites_a_json_already_written(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def broken(*args: object, **kwargs: object) -> int:
        raise RuntimeError(SECRET)

    config_path = tmp_path / "config.toml"
    _write_config(config_path, json_path="scan.json")
    text = config_path.read_text(encoding="utf-8")
    config_path.write_text(text.replace("overwrite = false", "overwrite = true"), encoding="utf-8")
    _patch(monkeypatch, _responses())
    monkeypatch.setattr(cli_main, "_execution_exit_code", broken)
    assert await cli_main.run_scan(config_path, confirm_live=True) == 70
    _assert_complete(_report(tmp_path))
    minimal = json.loads((tmp_path / "scan_error.json").read_text(encoding="utf-8"))
    assert minimal["internal_error"] is True
    assert (tmp_path / "error_trace.txt").is_file()


@pytest.mark.asyncio
async def test_the_link_comes_from_web_slug(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    assert await _scan(tmp_path, monkeypatch) == 0
    url = "https://es.wallapop.com/item/gta-v-ps4-juego-individual-1000000042"
    assert _report(tmp_path)["individual_opportunities"][0]["url"] == url
    assert f"URL: {url}" in capsys.readouterr().out


@pytest.mark.asyncio
async def test_without_web_slug_the_link_is_not_available_and_never_built(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    assert await _scan(tmp_path, monkeypatch, responses=_responses(slug=False)) == 0
    individual = _report(tmp_path)["individual_opportunities"][0]
    assert individual["url"] is None
    out = capsys.readouterr().out
    assert "URL: no disponible (id cli-individual)" in out
    assert "/item/cli-individual" not in out
    assert "/item/cli-individual" not in (tmp_path / "scan.json").read_text(encoding="utf-8")


@pytest.mark.asyncio
async def test_listing_titles_in_the_reports_are_redacted(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    responses = _responses(title="GTA V PS4 juego individual llama al 612 345 678")
    assert await _scan(tmp_path, monkeypatch, responses=responses) == 0
    out = capsys.readouterr().out
    report_text = (tmp_path / "scan.json").read_text(encoding="utf-8")
    for text in (out, report_text):
        assert "612 345 678" not in text
        assert "llama al [TELEFONO]" in text


@pytest.mark.asyncio
async def test_each_request_is_logged_and_the_pauses_summarized(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    assert await _scan(tmp_path, monkeypatch) == 0
    lines = (tmp_path / "requests.log").read_text(encoding="utf-8").splitlines()
    assert len(lines) == 2  # the search and the comparables
    assert all(REQUEST_LINE.match(line) for line in lines), lines
    assert not any("Grand Theft" in line or "GTA" in line for line in lines)
    pauses = _report(tmp_path)["run_status"]["pauses"]
    assert pauses == {"min_s": 2.0, "mean_s": 2.0, "max_s": 2.0, "count": 1}
    assert (
        "Pauses between requests: min 2.00 s, mean 2.00 s, max 2.00 s (1)"
        in capsys.readouterr().out
    )


def test_the_fixed_text_of_the_terminal_report_is_ascii() -> None:
    tree = ast.parse(TERMINAL_REPORT.read_text(encoding="utf-8"))
    non_ascii = [
        node.value
        for node in ast.walk(tree)
        if isinstance(node, ast.Constant)
        and isinstance(node.value, str)
        and not node.value.isascii()
    ]
    assert non_ascii == []
