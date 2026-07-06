# Brihan File Organizer

A safe, cross-platform command-line tool that organizes files into folders based
on their extensions.

## Safety defaults

- Runs in dry-run mode unless `--apply` is supplied.
- Never intentionally overwrites an existing file.
- Renames conflicts by default, for example `photo.jpg` to `photo_1.jpg`.
- Does not follow symbolic links.
- Skips its own category folders during recursive scans.
- Writes detailed rotating logs.

## Installation

For end users:

```bash
pipx install brihan-file-organizer