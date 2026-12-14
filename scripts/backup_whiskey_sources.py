#!/usr/bin/env python3
"""Create a local recovery archive and verify each file against its source."""
import argparse
from functools import partial
from hashlib import sha256
import json
import os
from pathlib import Path
import tarfile
from tempfile import TemporaryDirectory


def _inventory(root):
    inventory = {}
    for path in root.rglob("*"):
        if path.is_symlink():
            raise ValueError(f"Unexpected link under {root}: {path.relative_to(root)}")
        if path.is_file():
            status = path.stat()
            inventory[path.relative_to(root).as_posix()] = (status.st_size, status.st_mtime_ns)
    if not inventory:
        raise ValueError(f"No source files in {root}")
    return inventory


def _digest(handle):
    hasher = sha256()
    for block in iter(partial(handle.read, 1024 * 1024), b""):
        hasher.update(block)
    return hasher.digest()


def backup(root: Path, output: Path) -> dict:
    root = root.resolve()
    output = output.resolve()
    if not root.is_dir() or output.is_relative_to(root):
        raise ValueError("Archive destination must be outside an existing source directory")
    if output.exists():
        raise FileExistsError(f"Backup already exists: {output}")
    inventory = _inventory(root)
    with TemporaryDirectory(prefix=".backup-", dir=output.parent) as directory:
        stage = Path(directory) / "archive.tar.gz"
        with tarfile.open(stage, "w:gz", compresslevel=3) as archive:
            for name in sorted(inventory):
                archive.add(root / name, arcname=name, recursive=False)
        seen = set()
        manifest = sha256()
        with tarfile.open(stage, "r|gz") as archive:
            for member in archive:
                if not member.isfile() or member.name in seen or member.name not in inventory:
                    raise ValueError(f"Unexpected archived member {member.name!r}")
                with archive.extractfile(member) as data, (root / member.name).open("rb") as source:
                    actual = _digest(data)
                    if member.size != inventory[member.name][0] or actual != _digest(source):
                        raise ValueError(f"Archive differs from source for {member.name!r}")
                seen.add(member.name)
                manifest.update(member.name.encode("utf-8") + b"\0" + actual)
        if seen != set(inventory) or _inventory(root) != inventory:
            raise ValueError("Source inventory changed during backup")
        # A hard link gives publication no-overwrite semantics in the same filesystem.
        with stage.open("rb") as handle:
            archive_hash = _digest(handle).hex()
            os.fsync(handle.fileno())
        output.hardlink_to(stage)
        fd = os.open(output.parent, os.O_RDONLY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)
    return {"source": str(root), "archive": str(output), "files": len(seen),
            "verified_bytes": sum(size for size, _ in inventory.values()),
            "content_manifest_sha256": manifest.hexdigest(), "archive_sha256": archive_hash}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    try:
        result = backup(args.source, args.output)
    except (OSError, ValueError, tarfile.TarError) as exc:
        parser.exit(1, f"{exc}\n")
    print(json.dumps(result, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
