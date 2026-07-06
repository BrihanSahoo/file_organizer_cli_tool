"""Command-line interface for Brihan File Organizer."""

from __future__ import annotations

import argparse
import logging
import os
import sys
import tempfile
from collections.abc import Sequence
from logging.handlers import RotatingFileHandler
from pathlib import Path

from . import __version__
from .organizer import OrganizerConfig, OrganizeReport, organize

LOGGER_NAME = "brihan_file_organizer"

DEFAULT_EXCLUDED_DIRECTORIES = frozenset(
    {
        ".git",
        ".hg",
        ".svn",
        ".venv",
        "__pycache__",
        "node_modules",
        "venv",
    }
)


def default_log_path() -> Path:
    """Return a writable, operating-system-appropriate default log path."""

    if sys.platform == "win32":
        local_app_data = os.environ.get("LOCALAPPDATA")

        base = (
            Path(local_app_data)
            if local_app_data
            else Path.home() / "AppData" / "Local"
        )

        return (
            base
            / "BrihanFileOrganizer"
            / "Logs"
            / "file-organizer.log"
        )

    if sys.platform == "darwin":
        return (
            Path.home()
            / "Library"
            / "Logs"
            / "BrihanFileOrganizer"
            / "file-organizer.log"
        )

    xdg_state_home = os.environ.get("XDG_STATE_HOME")

    base = (
        Path(xdg_state_home).expanduser()
        if xdg_state_home
        else Path.home() / ".local" / "state"
    )

    return (
        base
        / "brihan-file-organizer"
        / "file-organizer.log"
    )


def configure_logging(
    requested_log_path: Path | None,
    *,
    verbose: bool,
) -> tuple[logging.Logger, Path]:
    """Configure rotating file logs and optional verbose console logs."""

    preferred_path = (
        requested_log_path.expanduser()
        if requested_log_path is not None
        else default_log_path()
    )

    fallback_path = (
        Path(tempfile.gettempdir())
        / "brihan-file-organizer"
        / "file-organizer.log"
    )

    logger = logging.getLogger(LOGGER_NAME)
    logger.setLevel(logging.DEBUG)
    logger.propagate = False

    for handler in logger.handlers[:]:
        handler.close()
        logger.removeHandler(handler)

    formatter = logging.Formatter(
        fmt="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )

    file_handler: RotatingFileHandler | None = None
    selected_path: Path | None = None
    last_error: OSError | None = None

    for candidate in dict.fromkeys(
        (preferred_path, fallback_path)
    ):
        try:
            candidate.parent.mkdir(
                parents=True,
                exist_ok=True,
            )

            file_handler = RotatingFileHandler(
                candidate,
                maxBytes=2_000_000,
                backupCount=5,
                encoding="utf-8",
                delay=True,
                errors="backslashreplace",
            )

            selected_path = candidate
            break

        except OSError as error:
            last_error = error

    if file_handler is None or selected_path is None:
        raise RuntimeError(
            f"Could not create a log file: {last_error}"
        ) from last_error

    file_handler.setLevel(logging.DEBUG)
    file_handler.setFormatter(formatter)
    logger.addHandler(file_handler)

    console_handler = logging.StreamHandler()
    console_handler.setLevel(
        logging.INFO if verbose else logging.WARNING
    )
    console_handler.setFormatter(
        logging.Formatter("%(levelname)s: %(message)s")
    )

    logger.addHandler(console_handler)

    return logger, selected_path


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="file-organizer",
        description=(
            "Organize files into category folders according to their "
            "extensions. The default mode is a dry run; pass --apply "
            "to move files."
        ),
    )

    parser.add_argument(
        "source",
        type=Path,
        help="File or directory to organize.",
    )

    parser.add_argument(
        "-d",
        "--destination",
        type=Path,
        help=(
            "Destination root for category folders. Defaults to the "
            "source directory, or the source file's parent directory."
        ),
    )

    parser.add_argument(
        "--apply",
        action="store_true",
        help=(
            "Actually move files. Without this flag, only preview "
            "operations."
        ),
    )

    parser.add_argument(
        "--no-recursive",
        action="store_false",
        dest="recursive",
        help=(
            "Only process files directly inside the source directory."
        ),
    )

    parser.set_defaults(recursive=True)

    parser.add_argument(
        "--conflict",
        choices=("rename", "skip", "error"),
        default="rename",
        help=(
            "What to do when a destination file already exists "
            "(default: rename)."
        ),
    )

    parser.add_argument(
        "--include-dotfiles",
        action="store_true",
        help=(
            "Include files and directories whose names begin with a dot."
        ),
    )

    parser.add_argument(
        "--exclude",
        action="append",
        default=[],
        metavar="DIRECTORY_NAME",
        help=(
            "Directory name to skip. Repeat this option for multiple "
            "names."
        ),
    )

    parser.add_argument(
        "--log-file",
        type=Path,
        help="Custom log-file path.",
    )

    parser.add_argument(
        "-v",
        "--verbose",
        action="store_true",
        help=(
            "Show each planned or completed action in the terminal."
        ),
    )

    parser.add_argument(
        "--version",
        action="version",
        version=f"%(prog)s {__version__}",
    )

    return parser


def _print_report(
    *,
    report: OrganizeReport,
    apply_changes: bool,
    log_path: Path,
) -> None:
    mode = "APPLY" if apply_changes else "DRY RUN"

    print(f"Mode:        {mode}")
    print(f"Discovered:  {report.discovered}")
    print(f"Planned:     {report.planned}")
    print(f"Moved:       {report.moved}")
    print(f"Skipped:     {report.skipped}")
    print(f"Failed:      {report.failed}")
    print(f"Scan errors: {report.scan_errors}")
    print(f"Log file:    {log_path}")

    if not apply_changes:
        print(
            "No files were moved. Re-run with --apply after "
            "reviewing the log."
        )


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    try:
        logger, log_path = configure_logging(
            args.log_file,
            verbose=args.verbose,
        )

    except RuntimeError as error:
        print(
            f"ERROR: {error}",
            file=sys.stderr,
        )

        return 1

    logger.info(
        "Starting file-organizer %s",
        __version__,
    )

    config = OrganizerConfig(
        source=args.source,
        destination=args.destination,
        recursive=args.recursive,
        apply_changes=args.apply,
        conflict_policy=args.conflict,
        include_dotfiles=args.include_dotfiles,
        excluded_directory_names=(
            DEFAULT_EXCLUDED_DIRECTORIES
            | frozenset(args.exclude)
        ),
        ignored_paths=(log_path,),
    )

    try:
        report = organize(config, logger)

    except KeyboardInterrupt:
        logger.warning(
            "Operation interrupted by the user."
        )

        print(
            "Operation interrupted.",
            file=sys.stderr,
        )

        return 130

    except (
        FileNotFoundError,
        NotADirectoryError,
        PermissionError,
        ValueError,
    ) as error:
        logger.error(
            "Invalid request: %s",
            error,
        )

        print(
            f"ERROR: {error}",
            file=sys.stderr,
        )

        print(
            f"Log file: {log_path}",
            file=sys.stderr,
        )

        return 2

    except Exception as error:
        logger.exception(
            "Unexpected failure: %s",
            error,
        )

        print(
            "ERROR: Unexpected failure. "
            f"Details were written to {log_path}",
            file=sys.stderr,
        )

        return 1

    _print_report(
        report=report,
        apply_changes=args.apply,
        log_path=log_path,
    )

    if report.failed > 0 or report.scan_errors > 0:
        return 1

    return 0