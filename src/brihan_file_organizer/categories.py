"""File-extension categories used by the organizer."""

from __future__ import annotations

# Keep extensions lowercase and include the leading dot.
# frozenset prevents accidental modification at runtime.
FILE_CATEGORY: dict[str, frozenset[str]] = {
    "Images": frozenset(
        {
            ".bmp",
            ".gif",
            ".heic",
            ".jpeg",
            ".jpg",
            ".png",
            ".svg",
            ".tif",
            ".tiff",
            ".webp",
        }
    ),
    "Documents": frozenset(
        {
            ".csv",
            ".doc",
            ".docx",
            ".md",
            ".ods",
            ".odt",
            ".pdf",
            ".ppt",
            ".pptx",
            ".rtf",
            ".txt",
            ".xls",
            ".xlsx",
        }
    ),
    "Archives": frozenset(
        {
            ".7z",
            ".bz2",
            ".gz",
            ".rar",
            ".tar",
            ".tar.bz2",
            ".tar.gz",
            ".tar.xz",
            ".xz",
            ".zip",
        }
    ),
    "Audio": frozenset(
        {
            ".aac",
            ".flac",
            ".m4a",
            ".mp3",
            ".ogg",
            ".wav",
        }
    ),
    "Videos": frozenset(
        {
            ".avi",
            ".m4v",
            ".mkv",
            ".mov",
            ".mp4",
            ".webm",
        }
    ),
}

OTHER_CATEGORY = "Others"