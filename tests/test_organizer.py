from pathlib import Path

import pytest

from brihan_file_organizer.organizer import (
    OrganizerConfig,
    define_folder,
    organize,
)


def test_define_folder_normalizes_extensions() -> None:
    assert define_folder(".JPEG") == "Images"
    assert define_folder("pdf") == "Documents"
    assert define_folder("") == "Others"


def test_dry_run_does_not_move_files(
    tmp_path: Path,
) -> None:
    source = tmp_path / "source"
    source.mkdir()

    image = source / "photo.jpg"
    image.write_bytes(b"image")

    report = organize(
        OrganizerConfig(source=source)
    )

    assert image.exists()
    assert not (
        source / "Images" / "photo.jpg"
    ).exists()

    assert report.discovered == 1
    assert report.planned == 1
    assert report.moved == 0


def test_apply_moves_nested_files(
    tmp_path: Path,
) -> None:
    source = tmp_path / "source"
    nested = source / "nested"
    nested.mkdir(parents=True)

    document = nested / "report.PDF"
    document.write_bytes(b"pdf")

    report = organize(
        OrganizerConfig(
            source=source,
            apply_changes=True,
        )
    )

    assert not document.exists()

    assert (
        source / "Documents" / "report.PDF"
    ).read_bytes() == b"pdf"

    assert report.moved == 1
    assert report.failed == 0


def test_conflict_rename_preserves_both_files(
    tmp_path: Path,
) -> None:
    source = tmp_path / "source"
    nested = source / "nested"
    image_folder = source / "Images"

    nested.mkdir(parents=True)
    image_folder.mkdir()

    existing = image_folder / "photo.jpg"
    incoming = nested / "photo.jpg"

    existing.write_bytes(b"old")
    incoming.write_bytes(b"new")

    report = organize(
        OrganizerConfig(
            source=source,
            apply_changes=True,
            conflict_policy="rename",
        )
    )

    assert existing.read_bytes() == b"old"

    assert (
        image_folder / "photo_1.jpg"
    ).read_bytes() == b"new"

    assert report.moved == 1


def test_existing_managed_folder_is_not_rescanned(
    tmp_path: Path,
) -> None:
    source = tmp_path / "source"
    image_folder = source / "Images"

    image_folder.mkdir(parents=True)

    already_organized = (
        image_folder / "existing.jpg"
    )
    incoming = source / "incoming.jpg"

    already_organized.write_bytes(b"existing")
    incoming.write_bytes(b"incoming")

    report = organize(
        OrganizerConfig(
            source=source,
            apply_changes=True,
        )
    )

    assert (
        already_organized.read_bytes()
        == b"existing"
    )

    assert (
        image_folder / "incoming.jpg"
    ).read_bytes() == b"incoming"

    assert report.discovered == 1


def test_single_file_source_is_supported(
    tmp_path: Path,
) -> None:
    source_file = tmp_path / "notes.txt"

    source_file.write_text(
        "hello",
        encoding="utf-8",
    )

    report = organize(
        OrganizerConfig(
            source=source_file,
            apply_changes=True,
        )
    )

    assert (
        tmp_path / "Documents" / "notes.txt"
    ).read_text(encoding="utf-8") == "hello"

    assert report.moved == 1


def test_compound_archive_extension(
    tmp_path: Path,
) -> None:
    source = tmp_path / "source"
    source.mkdir()

    archive = source / "backup.tar.gz"
    archive.write_bytes(b"archive")

    organize(
        OrganizerConfig(
            source=source,
            apply_changes=True,
        )
    )

    assert (
        source / "Archives" / "backup.tar.gz"
    ).exists()


def test_missing_source_raises(
    tmp_path: Path,
) -> None:
    with pytest.raises(FileNotFoundError):
        organize(
            OrganizerConfig(
                source=tmp_path / "missing"
            )
        )