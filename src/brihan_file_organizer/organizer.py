"""Core file-discovery and organization logic."""

from __future__ import annotations

import logging
import os
import shutil
from collections.abc import Iterator, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

from .categories import FILE_CATEGORY, OTHER_CATEGORY

ConflictPolicy = Literal["rename", "skip", "error"]


@dataclass(frozen=True, slots=True)
class OrganizerConfig:
    """Configuration for one organizer run."""

    source: Path
    destination: Path | None = None
    recursive: bool = True
    apply_changes: bool = False
    conflict_policy: ConflictPolicy = "rename"
    include_dotfiles: bool = False
    excluded_directory_names: frozenset[str] = field(default_factory=frozenset)
    ignored_paths: tuple[Path, ...] = ()


@dataclass(slots=True)
class OrganizeReport:
    """Counters produced by one organizer run."""

    discovered: int = 0
    planned: int = 0
    moved: int = 0
    skipped: int = 0
    failed: int = 0
    scan_errors: int = 0


class CategoryConfigurationError(ValueError):
    """Raised when two categories claim the same extension."""


def _normalize_extension(extension: str) -> str:
    normalized = extension.strip().lower()

    if normalized and not normalized.startswith("."):
        normalized = f".{normalized}"

    return normalized


def build_extension_index(
    categories: Mapping[str, frozenset[str]] = FILE_CATEGORY,
) -> dict[str, str]:
    """Build an extension-to-category lookup and reject duplicates."""

    index: dict[str, str] = {}

    for category, extensions in categories.items():
        if not category.strip():
            raise CategoryConfigurationError("Category names cannot be empty.")

        for extension in extensions:
            normalized = _normalize_extension(extension)

            if not normalized:
                raise CategoryConfigurationError(
                    f"Category {category!r} contains an empty extension."
                )

            previous_category = index.get(normalized)

            if previous_category is not None and previous_category != category:
                raise CategoryConfigurationError(
                    f"Extension {normalized!r} is assigned to both "
                    f"{previous_category!r} and {category!r}."
                )

            index[normalized] = category

    return index


_EXTENSION_INDEX = build_extension_index()


def define_folder(file_extension: str) -> str:
    """Return the category for a single extension."""

    return _EXTENSION_INDEX.get(
        _normalize_extension(file_extension),
        OTHER_CATEGORY,
    )


def classify_file(file_path: Path) -> str:
    """Classify a file, preferring compound extensions such as .tar.gz."""

    suffixes = [suffix.lower() for suffix in file_path.suffixes]

    for start_index in range(len(suffixes)):
        candidate = "".join(suffixes[start_index:])
        category = _EXTENSION_INDEX.get(candidate)

        if category is not None:
            return category

    return OTHER_CATEGORY


def _canonical(path: Path) -> Path:
    return path.expanduser().resolve(strict=False)


def _same_path(first: Path, second: Path) -> bool:
    first_text = os.path.normcase(str(_canonical(first)))
    second_text = os.path.normcase(str(_canonical(second)))

    return first_text == second_text


def _is_inside(child: Path, parent: Path) -> bool:
    try:
        _canonical(child).relative_to(_canonical(parent))
    except ValueError:
        return False

    return True


def _is_dotfile(path: Path) -> bool:
    return path.name.startswith(".")


def _path_is_ignored(path: Path, ignored_paths: tuple[Path, ...]) -> bool:
    return any(_same_path(path, ignored_path) for ignored_path in ignored_paths)


def _normalized_name(name: str) -> str:
    return os.path.normcase(name)


def _iter_source_files(
    *,
    source: Path,
    destination_root: Path,
    config: OrganizerConfig,
    report: OrganizeReport,
    logger: logging.Logger,
) -> Iterator[Path]:
    """Yield files while pruning output directories and unsafe symlinks."""

    ignored_paths = tuple(_canonical(path) for path in config.ignored_paths)

    if source.is_file():
        if source.is_symlink():
            logger.warning("Skipping symbolic-link source: %s", source)
            report.skipped += 1
            return

        if not _path_is_ignored(source, ignored_paths):
            yield source

        return

    excluded_names = {
        _normalized_name(name) for name in config.excluded_directory_names
    }

    managed_directory_paths: set[Path] = set()

    if _same_path(source, destination_root):
        managed_names = set(FILE_CATEGORY) | {OTHER_CATEGORY}

        managed_directory_paths = {
            _canonical(destination_root / directory_name)
            for directory_name in managed_names
        }

    elif _is_inside(destination_root, source):
        managed_directory_paths = {_canonical(destination_root)}

    def handle_walk_error(error: OSError) -> None:
        report.scan_errors += 1
        failing_path = getattr(error, "filename", None) or source

        logger.error("Cannot scan %s: %s", failing_path, error)

    if not config.recursive:
        try:
            entries = source.iterdir()

            for entry in entries:
                if entry.is_symlink():
                    logger.debug("Skipping symbolic link: %s", entry)
                    report.skipped += 1
                    continue

                if not config.include_dotfiles and _is_dotfile(entry):
                    logger.debug("Skipping dotfile: %s", entry)
                    report.skipped += 1
                    continue

                if entry.is_file() and not _path_is_ignored(
                    entry,
                    ignored_paths,
                ):
                    yield entry

        except OSError as error:
            handle_walk_error(error)

        return

    for current_folder, folder_names, file_names in os.walk(
        source,
        topdown=True,
        followlinks=False,
        onerror=handle_walk_error,
    ):
        current_path = Path(current_folder)
        kept_folders: list[str] = []

        for folder_name in folder_names:
            candidate = current_path / folder_name
            candidate_canonical = _canonical(candidate)

            should_skip = (
                _normalized_name(folder_name) in excluded_names
                or (
                    not config.include_dotfiles
                    and folder_name.startswith(".")
                )
                or candidate.is_symlink()
                or candidate_canonical in managed_directory_paths
            )

            if should_skip:
                logger.debug("Pruning directory: %s", candidate)
                report.skipped += 1
            else:
                kept_folders.append(folder_name)

        # os.walk reads this list after yielding, so modify it in place.
        folder_names[:] = kept_folders

        for file_name in file_names:
            source_file = current_path / file_name

            if source_file.is_symlink():
                logger.debug("Skipping symbolic link: %s", source_file)
                report.skipped += 1
                continue

            if not config.include_dotfiles and file_name.startswith("."):
                logger.debug("Skipping dotfile: %s", source_file)
                report.skipped += 1
                continue

            if _path_is_ignored(source_file, ignored_paths):
                logger.debug("Skipping ignored path: %s", source_file)
                report.skipped += 1
                continue

            yield source_file


def _split_name_and_suffixes(path: Path) -> tuple[str, str]:
    suffix = "".join(path.suffixes)

    if not suffix:
        return path.name, ""

    return path.name[:-len(suffix)], suffix


def _renamed_destination(destination: Path) -> Path:
    base_name, suffix = _split_name_and_suffixes(destination)
    counter = 1

    while True:
        candidate = destination.with_name(
            f"{base_name}_{counter}{suffix}"
        )

        if not candidate.exists():
            return candidate

        counter += 1


def _resolve_conflict(
    *,
    source: Path,
    desired_destination: Path,
    policy: ConflictPolicy,
    logger: logging.Logger,
) -> Path | None:
    if _same_path(source, desired_destination):
        logger.info("Already organized, skipping: %s", source)
        return None

    if not desired_destination.exists():
        return desired_destination

    if policy == "rename":
        renamed = _renamed_destination(desired_destination)

        logger.info(
            "Destination exists; renamed target from %s to %s",
            desired_destination,
            renamed,
        )

        return renamed

    if policy == "skip":
        logger.warning(
            "Destination exists; skipping %s because %s already exists",
            source,
            desired_destination,
        )

        return None

    if policy == "error":
        raise FileExistsError(
            f"Destination already exists: {desired_destination}"
        )

    raise ValueError(f"Unsupported conflict policy: {policy}")


def _validate_and_resolve_paths(
    config: OrganizerConfig,
) -> tuple[Path, Path]:
    source_input = config.source.expanduser()

    if source_input.is_symlink():
        raise ValueError(
            "The source path itself cannot be a symbolic link."
        )

    if not source_input.exists():
        raise FileNotFoundError(
            f"Source path does not exist: {source_input}"
        )

    source = source_input.resolve(strict=True)

    if not source.is_file() and not source.is_dir():
        raise ValueError(
            f"Source is not a regular file or directory: {source}"
        )

    if config.destination is not None:
        destination_root = _canonical(config.destination)
    elif source.is_dir():
        destination_root = source
    else:
        destination_root = source.parent

    if destination_root.exists() and not destination_root.is_dir():
        raise NotADirectoryError(
            f"Destination is not a directory: {destination_root}"
        )

    return source, destination_root


def organize(
    config: OrganizerConfig,
    logger: logging.Logger | None = None,
) -> OrganizeReport:
    """Plan or apply organization operations and return a summary report."""

    active_logger = logger or logging.getLogger(__name__)
    source, destination_root = _validate_and_resolve_paths(config)
    report = OrganizeReport()

    active_logger.info("Source: %s", source)
    active_logger.info("Destination root: %s", destination_root)
    active_logger.info("Apply changes: %s", config.apply_changes)

    for source_file in _iter_source_files(
        source=source,
        destination_root=destination_root,
        config=config,
        report=report,
        logger=active_logger,
    ):
        report.discovered += 1

        category = classify_file(source_file)
        desired_destination = (
            destination_root / category / source_file.name
        )

        try:
            destination_file = _resolve_conflict(
                source=source_file,
                desired_destination=desired_destination,
                policy=config.conflict_policy,
                logger=active_logger,
            )

        except (FileExistsError, OSError, ValueError) as error:
            report.failed += 1

            active_logger.error(
                "Cannot plan move for %s: %s",
                source_file,
                error,
            )

            continue

        if destination_file is None:
            report.skipped += 1
            continue

        report.planned += 1

        if not config.apply_changes:
            active_logger.info(
                "DRY RUN: would move %s -> %s",
                source_file,
                destination_file,
            )

            continue

        try:
            destination_file.parent.mkdir(
                parents=True,
                exist_ok=True,
            )

            # Re-check immediately before moving.
            if destination_file.exists():
                destination_file = _resolve_conflict(
                    source=source_file,
                    desired_destination=destination_file,
                    policy=config.conflict_policy,
                    logger=active_logger,
                )

                if destination_file is None:
                    report.skipped += 1
                    continue

            shutil.move(
                str(source_file),
                str(destination_file),
            )

        except (OSError, shutil.Error) as error:
            report.failed += 1

            active_logger.exception(
                "Failed to move %s -> %s: %s",
                source_file,
                destination_file,
                error,
            )

            continue

        report.moved += 1

        active_logger.info(
            "Moved %s -> %s",
            source_file,
            destination_file,
        )

    return report