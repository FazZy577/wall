"""Command-line entry point for one explicitly confirmed operational scan."""

from __future__ import annotations

import argparse
import asyncio
import logging
import sys
import traceback
from collections.abc import Iterator, Sequence
from contextlib import contextmanager, suppress
from datetime import UTC, datetime
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path
from typing import Final

from application.interfaces.listing_observation_recorder import ObservationStorageError
from application.interfaces.search_orchestrator import SearchOrchestrationResult
from application.interfaces.search_plan_generator import (
    GameSearchTarget,
    LotSearchSpec,
    SearchPlanGenerationRequest,
    SearchPlanGenerationResult,
    SearchPlanLimitExceededError,
    UnknownGameSearchTargetError,
)
from domain.entities.request_run import RunStatus, RunStatusReport
from domain.interfaces.request_pacer import IRequestPacer
from infrastructure.marketplaces.request_pacer import REQUEST_LOGGER
from infrastructure.marketplaces.wallapop.playwright_client import (
    WallapopPlaywrightError,
)
from presentation.cli.composition import open_operational_runtime
from presentation.cli.config import AppConfig
from presentation.cli.config_loader import AppConfigLoadError, load_app_config
from presentation.cli.cost_assumptions import CostAssumptions
from presentation.cli.json_report import (
    JsonReportWriteError,
    build_internal_error_report,
    build_json_report,
    preflight_json_report_destination,
    write_json_report,
)
from presentation.cli.terminal_report import render_terminal_report

__all__ = ("run_scan", "main")

_DISTRIBUTION_NAME = "wallapop-arbitrage"
_LOGGER = logging.getLogger(__name__)


def _distribution_version() -> str:
    try:
        return version(_DISTRIBUTION_NAME)
    except PackageNotFoundError:
        return "development"


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog=_DISTRIBUTION_NAME,
        description="Search for configured second-hand game opportunities.",
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"%(prog)s {_distribution_version()}",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)
    scan_parser = subparsers.add_parser(
        "scan",
        help="Run one explicitly configured live marketplace scan.",
    )
    scan_parser.add_argument(
        "--config",
        type=Path,
        required=True,
        help="Path to the TOML application configuration.",
    )
    scan_parser.add_argument(
        "--confirm-live",
        action="store_true",
        required=True,
        help="Confirm that this command may access the live marketplace.",
    )
    scan_parser.add_argument(
        "--verbose",
        action="store_true",
        help="Enable informational logging and verbose failure rendering.",
    )
    return parser


def _request_from_config(config: AppConfig) -> SearchPlanGenerationRequest:
    return SearchPlanGenerationRequest(
        targets=tuple(
            GameSearchTarget(target.canonical_name, target.platform)
            for target in config.search.targets
        ),
        latitude=config.location.latitude,
        longitude=config.location.longitude,
        max_results=config.search.max_results_per_query,
        max_queries=config.search.max_queries,
        strategy=config.search.strategy,
        discovery_platforms=config.search.discovery_platforms,
        lot_searches=tuple(
            LotSearchSpec(search.text, search.pages, search.platform)
            for search in config.search.lot_searches
        ),
    )


def _has_structured_failures(execution: SearchOrchestrationResult) -> bool:
    individual_failures = (
        execution.individual_result.failures
        if execution.individual_result is not None
        else ()
    )
    return bool(
        execution.query_failures
        or execution.item_failures
        or execution.routing_failures
        or individual_failures
        or any(
            result.failures or result.analysis_failure is not None
            for result in execution.lot_results
        )
    )


# ROB-1 exit codes of a stopped run (the report is partial). They take precedence
# over 0, 1 and 6. Others: 2 no --confirm-live, 3 configuration, 4 unknown target,
# 5 plan limit, 6 marketplace failure, 7 JSON report, 8 observation storage,
# 70 internal error, 130 cancelled.
EXIT_STOPPED_BLOCKED: Final = 9
EXIT_STOPPED_BUDGET: Final = 10
EXIT_STOPPED_ERROR: Final = 11
_EXIT_BY_STATUS: Final = {
    RunStatus.STOPPED_BLOCKED: EXIT_STOPPED_BLOCKED,
    RunStatus.STOPPED_BUDGET: EXIT_STOPPED_BUDGET,
    RunStatus.STOPPED_ERROR: EXIT_STOPPED_ERROR,
}


def _execution_exit_code(execution: SearchOrchestrationResult) -> int:
    if execution.run_status is not None and execution.run_status.partial:
        return _EXIT_BY_STATUS[execution.run_status.status]
    if not _has_structured_failures(execution):
        return 0

    successful_queries = execution.executed_queries - len(execution.query_failures)
    has_usable_result = bool(
        successful_queries > 0
        or execution.total_items_received > 0
        or execution.unique_candidates > 0
        or execution.individual_result is not None
        or execution.lot_results
    )
    all_queries_failed = bool(
        execution.executed_queries > 0
        and len(execution.query_failures) == execution.executed_queries
    )
    if all_queries_failed and not has_usable_result:
        return 6
    return 1


def _safe_error_text(error: BaseException, fallback: str) -> str:
    try:
        message = str(error)
    except Exception:
        return fallback
    normalized = " ".join(message.split())
    return normalized or fallback


def _write_stderr(message: str) -> None:
    sys.stderr.write(message.rstrip() + "\n")


def _unexpected_error(verbose: bool) -> int:
    _write_stderr("Internal error while running scan.")
    if verbose:
        _LOGGER.exception("Unexpected scan failure")
    return 70


# ROB-2: what a run leaves on disk besides the report.
ERROR_TRACE_NAME: Final = "error_trace.txt"
ERROR_REPORT_NAME: Final = "scan_error.json"
REQUEST_LOG_NAME: Final = "requests.log"


def _run_directory(config: AppConfig, config_path: Path) -> Path:
    """Beside the JSON report, or a fresh output/run-<UTC time> folder by the config."""
    if config.output.json_path is not None:
        return config.output.json_path.parent
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    return config_path.resolve(strict=False).parent / "output" / f"run-{stamp}"


def _write_terminal(text: str) -> None:
    """ROB-2: the terminal report can never fail the run nor change its exit code.

    The stream is switched to UTF-8 (unencodable text replaced) when it allows it;
    otherwise what its encoding cannot show is replaced. Any other failure is dropped:
    the JSON report was already written.
    """
    stream = sys.stdout
    try:
        reconfigure = getattr(stream, "reconfigure", None)
        if callable(reconfigure):
            with suppress(Exception):
                reconfigure(encoding="utf-8", errors="replace")
        try:
            stream.write(text)
        except UnicodeEncodeError:
            encoding = getattr(stream, "encoding", None) or "ascii"
            stream.write(text.encode(encoding, "replace").decode(encoding, "replace"))
        stream.flush()
    except Exception:
        with suppress(Exception):
            _write_stderr("Terminal report could not be written; the JSON report is unaffected.")


def _render_and_write_terminal(
    generation: SearchPlanGenerationResult,
    execution: SearchOrchestrationResult,
    *,
    verbose: bool,
    cost_assumptions: CostAssumptions,
) -> None:
    try:
        text = render_terminal_report(
            generation,
            execution,
            verbose=verbose,
            cost_assumptions=cost_assumptions,
        )
    except Exception:
        # The message may quote listing text: only say that it failed.
        with suppress(Exception):
            _write_stderr("Terminal report could not be rendered; the JSON report is unaffected.")
        return
    _write_terminal(text)


def _frame_file(filename: str) -> str:
    """Only the last part of a source path (no user folders)."""
    parts = Path(filename).parts
    return "/".join(parts[-3:]) if parts else "?"


def _trace_lines(error: BaseException) -> list[str]:
    """Exception types and code locations only.

    Never str(error), arguments or locals: an exception message can quote a listing
    title, a search or a credential. File names, line numbers and function names are
    the program's own.
    """
    lines: list[str] = []
    seen: set[int] = set()
    current: BaseException | None = error
    while current is not None and id(current) not in seen:
        seen.add(id(current))
        kind = type(current)
        lines.append(f"{kind.__module__}.{kind.__qualname__}")
        for frame in traceback.extract_tb(current.__traceback__):
            lines.append(f"  {_frame_file(frame.filename)}:{frame.lineno} in {frame.name}")
        current = current.__cause__ or (
            None if current.__suppress_context__ else current.__context__
        )
        if current is not None:
            lines.append("caused by / while handling:")
    return lines


def _write_error_trace(error: BaseException, run_dir: Path) -> Path | None:
    path = run_dir / ERROR_TRACE_NAME
    stamp = datetime.now(UTC).isoformat().replace("+00:00", "Z")
    body = "\n".join(
        ["Internal error while running scan (exit 70).", f"at={stamp}", *_trace_lines(error)]
    )
    try:
        run_dir.mkdir(parents=True, exist_ok=True)
        path.write_text(body + "\n", encoding="utf-8")
    except Exception:
        return None
    return path


def _pacer_status(pacer: IRequestPacer | None) -> RunStatusReport | None:
    if pacer is None:
        return None
    try:
        return RunStatusReport.from_stop(
            pacer.stop,
            requests_made=pacer.requests_made,
            requests_refused=pacer.requests_refused,
            request_budget=pacer.max_requests,
            searches_not_run=0,
            timings=pacer.timings,
        )
    except Exception:
        return None


def _write_error_report(
    config: AppConfig,
    run_dir: Path,
    run_status: RunStatusReport | None,
    error: BaseException,
    trace: Path | None,
    *,
    json_written: bool,
) -> Path | None:
    report = build_internal_error_report(run_status)
    report["error_type"] = type(error).__name__
    report["trace_path"] = None if trace is None else str(trace)
    targets: list[tuple[Path, bool]] = []
    # A full report already written is never replaced by the minimal one.
    if config.output.json_path is not None and not json_written:
        targets.append((config.output.json_path, config.output.overwrite))
    targets.append((run_dir / ERROR_REPORT_NAME, True))
    for path, overwrite in targets:
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            write_json_report(report, path, overwrite=overwrite)
        except Exception:
            continue
        return path
    return None


def _internal_error(
    error: BaseException,
    *,
    config: AppConfig,
    run_dir: Path,
    execution: SearchOrchestrationResult | None,
    pacer: IRequestPacer | None,
    json_written: bool,
    verbose: bool,
) -> int:
    """ROB-2: exit 70 always leaves a trace without listing data and a minimal JSON."""
    code = _unexpected_error(verbose)
    trace = _write_error_trace(error, run_dir)
    status = execution.run_status if execution is not None else None
    report = _write_error_report(
        config, run_dir, status or _pacer_status(pacer), error, trace, json_written=json_written
    )
    if trace is not None:
        _write_stderr(f"Error trace: {trace}")
    if report is not None:
        _write_stderr(f"Minimal JSON report: {report}")
    return code


class _LazyDirFileHandler(logging.FileHandler):
    """Creates the run folder only when the first request is logged."""

    def _open(self):  # type: ignore[no-untyped-def]
        Path(self.baseFilename).parent.mkdir(parents=True, exist_ok=True)
        return super()._open()


@contextmanager
def _request_log(run_dir: Path) -> Iterator[None]:
    """ROB-2: one line per request in <run folder>/requests.log."""
    logger = logging.getLogger(REQUEST_LOGGER)
    handler: logging.Handler | None
    try:
        handler = _LazyDirFileHandler(run_dir / REQUEST_LOG_NAME, encoding="utf-8", delay=True)
        handler.setFormatter(logging.Formatter("%(message)s"))
    except Exception:
        handler = None
    previous = (logger.level, logger.propagate)
    if handler is not None:
        logger.addHandler(handler)
        logger.setLevel(logging.INFO)
        logger.propagate = False
    try:
        yield
    finally:
        if handler is not None:
            logger.removeHandler(handler)
            with suppress(Exception):
                handler.close()
            logger.setLevel(previous[0])
            logger.propagate = previous[1]


async def run_scan(
    config_path: Path,
    *,
    confirm_live: bool,
    verbose: bool = False,
) -> int:
    """Run one configured scan and return its stable process exit code."""
    if not isinstance(config_path, Path):
        raise TypeError("config_path must be pathlib.Path")
    if type(confirm_live) is not bool:
        raise TypeError("confirm_live must be bool")
    if type(verbose) is not bool:
        raise TypeError("verbose must be bool")
    if not confirm_live:
        _write_stderr("Live scan requires explicit --confirm-live.")
        return 2

    try:
        config = load_app_config(config_path)
    except AppConfigLoadError as error:
        _write_stderr(
            f"Configuration error: {_safe_error_text(error, 'unable to load config')}"
        )
        return 3

    run_dir = _run_directory(config, config_path)
    execution: SearchOrchestrationResult | None = None
    pacer: IRequestPacer | None = None
    json_written = False
    try:
        if config.output.json_path is not None:
            preflight_json_report_destination(
                config.output.json_path,
                overwrite=config.output.overwrite,
            )
        request = _request_from_config(config)
        with _request_log(run_dir):
            async with open_operational_runtime(config) as runtime:
                pacer = getattr(runtime, "request_pacer", None)
                generation = runtime.plan_generator.generate(request)
                execution = await runtime.search_orchestrator.execute(generation.plan)

        cost_assumptions = CostAssumptions.from_economics(config.economics, config.pricing)
        # ROB-2: the JSON first (atomic); the terminal can no longer lose it.
        if config.output.json_path is not None:
            json_report = build_json_report(generation, execution, cost_assumptions)
            write_json_report(
                json_report,
                config.output.json_path,
                overwrite=config.output.overwrite,
            )
            json_written = True
        if config.output.terminal:
            _render_and_write_terminal(
                generation,
                execution,
                verbose=verbose,
                cost_assumptions=cost_assumptions,
            )
        return _execution_exit_code(execution)
    except ObservationStorageError as error:
        _write_stderr(f"Observation storage error: {error}")
        return 8
    except UnknownGameSearchTargetError as error:
        _write_stderr(
            f"Unknown game target: {_safe_error_text(error, 'target not found')}"
        )
        return 4
    except SearchPlanLimitExceededError as error:
        _write_stderr(
            f"Search plan limit exceeded: {_safe_error_text(error, 'plan too large')}"
        )
        return 5
    except JsonReportWriteError as error:
        _write_stderr(
            f"JSON report error: {_safe_error_text(error, 'unable to write report')}"
        )
        return 7
    except WallapopPlaywrightError as error:
        _write_stderr(
            f"Marketplace failure: {_safe_error_text(error, 'marketplace unavailable')}"
        )
        return 6
    except (asyncio.CancelledError, KeyboardInterrupt):
        _write_stderr("Scan cancelled.")
        return 130
    except Exception as error:  # plan generation errors included
        return _internal_error(
            error,
            config=config,
            run_dir=run_dir,
            execution=execution,
            pacer=pacer,
            json_written=json_written,
            verbose=verbose,
        )


def _configure_logging(verbose: bool) -> None:
    logging.basicConfig(
        level=logging.INFO if verbose else logging.WARNING,
        format="%(levelname)s | %(name)s | %(message)s",
        stream=sys.stderr,
        force=True,
    )


def main(argv: Sequence[str] | None = None) -> int:
    """Parse arguments and execute the selected command."""
    parser = _build_parser()
    arguments = parser.parse_args(argv)
    verbose = bool(arguments.verbose)
    _configure_logging(verbose)

    try:
        return asyncio.run(
            run_scan(
                arguments.config,
                confirm_live=arguments.confirm_live,
                verbose=verbose,
            )
        )
    except (asyncio.CancelledError, KeyboardInterrupt):
        _write_stderr("Scan cancelled.")
        return 130
    except Exception:
        return _unexpected_error(verbose)
