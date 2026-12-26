"""Assemble an exact, deterministic clause catalog from individual JSON records.

The versioned catalog file is a stable release header. Record files remain the
source of clause, rule, and equivalence entries; this module does not infer or
qualify their legal meaning.
"""

from __future__ import annotations

from hashlib import sha256
import os
from pathlib import Path
import re
import stat
from typing import Mapping

from .records import DataError, decode, encode, require


_BASE = "licensing/clauses"
_SECTIONS = {"records": "clauses", "rules": "rules", "equivalences": "equivalences"}
_SLUG = re.compile(r"[a-z][a-z0-9]*(?:-[a-z0-9]+)*\Z")
_HEX = re.compile(r"[0-9a-f]{64}\Z")
_ENTITY_ID = re.compile(r"[0-9a-f]{12}4[0-9a-f]{3}[89ab][0-9a-f]{15}\Z")
# These stems cannot be checked out on Windows, even with a .json extension.
_WINDOWS_DEVICE_STEMS = {"con", "prn", "aux", "nul"} | {
    f"{prefix}{number}" for prefix in ("com", "lpt") for number in range(10)}
_CLAUSE_FIELDS = {"id", "version", "order", "text", "text_sha256", "expresses",
                  "requires", "excludes", "variables", "qualifications",
                  "reuse_scope", "source", "entity_id", "applicability"}
_RULE_FIELDS = {"id", "version", "kind", "when", "message", "question_ids",
                "qualification", "profile_entity_id", "profile_key", "profile_version"}
_OPTIONAL_RULE_FIELDS = {"member_clause_ids", "package_extensions"}
_EQUIVALENCE_FIELDS = {"spec_sha256", "entity_id", "identifier", "text_route",
                       "qualification"}
_REQUIRED_FIELDS = {"records": _CLAUSE_FIELDS, "rules": _RULE_FIELDS,
                    "equivalences": _EQUIVALENCE_FIELDS}
_ALLOWED_FIELDS = {
    "records": _CLAUSE_FIELDS | {"variable_contracts", "supporting"},
    "rules": _RULE_FIELDS | _OPTIONAL_RULE_FIELDS,
    "equivalences": _EQUIVALENCE_FIELDS,
}


def _record_path(path: str) -> tuple[str, str]:
    require(isinstance(path, str) and path.startswith(_BASE + "/"),
            f"invalid clause record path: {path!r}")
    parts = path.split("/")
    require(len(parts) == 4 and parts[:2] == ["licensing", "clauses"]
            and parts[2] in _SECTIONS and parts[3].endswith(".json"),
            f"invalid clause record path: {path!r}")
    section, stem = parts[2], parts[3][:-5]
    if section == "equivalences":
        require(bool(re.fullmatch(r"[0-9a-f]{32}--[0-9a-f]{64}", stem)),
                f"invalid equivalence record filename: {path}")
    else:
        require(bool(_SLUG.fullmatch(stem)), f"invalid clause record filename: {path}")
        require(stem not in _WINDOWS_DEVICE_STEMS,
                f"Windows reserved clause record filename: {path}")
    return section, stem


def _header(header_bytes: bytes) -> dict:
    require(isinstance(header_bytes, bytes), "clause catalog header must be exact bytes")
    try:
        header = decode(header_bytes)
    except (ValueError, UnicodeError) as error:
        raise DataError(f"invalid clause catalog header: {error}") from error
    require(isinstance(header, dict)
            and header.keys() == {"schema_version", "knowledge_revision",
                                  "clauses", "rules", "equivalences"}
            and header["schema_version"] == "1.0.0"
            and isinstance(header["knowledge_revision"], str)
            and bool(header["knowledge_revision"].strip())
            and all(header[section] == [] for section in ("clauses", "rules", "equivalences")),
            "clause catalog header must contain only version, revision, and empty arrays")
    return header


def assemble_clause_catalog(header_bytes: bytes, records: Mapping[str, bytes]) -> dict:
    """Return the existing ClauseLibrary shape from exact, canonical record bytes."""
    result = _header(header_bytes)
    require(isinstance(records, Mapping), "clause records must be a path-to-bytes mapping")
    require(all(isinstance(path, str) for path in records),
            "clause record paths must be strings")
    seen_ids = set()
    for path in sorted(records):
        section, stem = _record_path(path)
        raw = records[path]
        require(isinstance(raw, bytes), f"{path}: clause record must be exact bytes")
        try:
            row = decode(raw)
        except (ValueError, UnicodeError) as error:
            raise DataError(f"{path}: invalid clause record: {error}") from error
        require(isinstance(row, dict)
                and _REQUIRED_FIELDS[section] <= row.keys() <= _ALLOWED_FIELDS[section]
                and encode(row) == raw,
                f"{path}: clause record must use supported fields and canonical JSON bytes")
        if section == "equivalences":
            require(isinstance(row["entity_id"], str) and _ENTITY_ID.fullmatch(row["entity_id"])
                    and isinstance(row["spec_sha256"], str) and _HEX.fullmatch(row["spec_sha256"])
                    and stem == f"{row['entity_id']}--{row['spec_sha256']}",
                    f"{path}: equivalence filename must bind entity and specification")
            identity = (section, stem)
        else:
            require(isinstance(row["id"], str) and _SLUG.fullmatch(row["id"])
                    and stem == row["id"],
                    f"{path}: record filename must equal its stable ID")
            require(row["id"] not in _WINDOWS_DEVICE_STEMS,
                    f"{path}: Windows reserved clause record ID")
            identity = row["id"]
        require(identity not in seen_ids, f"{path}: duplicate clause catalog ID")
        seen_ids.add(identity)
        result[_SECTIONS[section]].append(row)
    return result


def clause_records_digest(header_bytes: bytes, records: Mapping[str, bytes]) -> str:
    """Bind the header and ordered exact record bytes; retain the empty legacy hash."""
    assemble_clause_catalog(header_bytes, records)
    header_hash = sha256(header_bytes).hexdigest()
    if not records:
        return header_hash
    inventory = {"header_sha256": header_hash,
                 "records": [{"path": path, "sha256": sha256(records[path]).hexdigest()}
                             for path in sorted(records)]}
    return sha256(encode(inventory)).hexdigest()


def _windows_final_path(descriptor):
    """Resolve the opened file handle, independent of later path changes."""
    import ctypes
    from ctypes import wintypes
    import msvcrt

    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.GetFinalPathNameByHandleW.argtypes = (wintypes.HANDLE, wintypes.LPWSTR,
                                                 wintypes.DWORD, wintypes.DWORD)
    kernel.GetFinalPathNameByHandleW.restype = wintypes.DWORD
    handle = msvcrt.get_osfhandle(descriptor)
    length = kernel.GetFinalPathNameByHandleW(handle, None, 0, 0)
    if not length:
        raise OSError(ctypes.get_last_error(), "cannot resolve opened clause record")
    buffer = ctypes.create_unicode_buffer(length + 1)
    actual = kernel.GetFinalPathNameByHandleW(handle, buffer, len(buffer), 0)
    if not actual or actual >= len(buffer):
        raise OSError(ctypes.get_last_error(), "cannot resolve opened clause record")
    value = buffer.value
    prefix = chr(92) * 2 + "?" + chr(92)
    unc_prefix = prefix + "UNC" + chr(92)
    if value.startswith(unc_prefix):
        value = chr(92) * 2 + value[len(unc_prefix):]
    elif value.startswith(prefix):
        value = value[len(prefix):]
    return os.path.normcase(os.path.abspath(value))


def read_clause_record_bytes(root: Path) -> dict[str, bytes]:
    """Read only immediate JSON files from verified directory and file handles."""
    root = Path(root)
    # The caller may reach its trusted root through a stable parent junction
    # (for example a CI temporary directory). Pin that physical root once.
    physical_root = root.resolve(strict=True) if os.name == "nt" else root
    base = root / "licensing" / "clauses"

    def linked(path):
        # Python 3.11 on Windows has no Path.is_junction. Junctions and other
        # reparse points still carry this lstat attribute without following it.
        if path.is_symlink():
            return True
        try:
            attributes = getattr(path.lstat(), "st_file_attributes", 0)
        except FileNotFoundError:
            return False
        return bool(attributes & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400))

    def same_object(left, right):
        return (left.st_dev, left.st_ino) == (right.st_dev, right.st_ino)

    dir_flags = os.O_RDONLY | getattr(os, "O_DIRECTORY", 0) | getattr(os, "O_NOFOLLOW", 0)
    file_flags = (os.O_RDONLY | getattr(os, "O_BINARY", 0)
                  | getattr(os, "O_NONBLOCK", 0) | getattr(os, "O_NOFOLLOW", 0))
    has_dir_fd = os.open in os.supports_dir_fd
    result = {}
    for section in _SECTIONS:
        folder = base / section
        chain = (root, root / "licensing", base, folder)
        opened = []
        try:
            absent = False
            for depth, directory in enumerate(chain):
                require(not linked(directory), f"linked clause record directory: {directory}")
                try:
                    before = directory.lstat()
                except FileNotFoundError:
                    absent = True
                    break
                require(stat.S_ISDIR(before.st_mode),
                        f"clause record path is not a directory: {directory}")
                if has_dir_fd:
                    name = str(directory) if depth == 0 else directory.name
                    kwargs = {} if depth == 0 else {"dir_fd": opened[-1]}
                    descriptor = os.open(name, dir_flags, **kwargs)
                    opened.append(descriptor)
                    require(same_object(before, os.fstat(descriptor)),
                            f"clause record directory changed: {directory}")
            if absent:
                continue
            for item in folder.iterdir():
                require(not linked(item) and item.suffix == ".json",
                        f"unexpected clause record entry: {item}")
                before = item.lstat()
                require(stat.S_ISREG(before.st_mode),
                        f"unexpected clause record entry: {item}")
                record_path = item.relative_to(root).as_posix()
                _record_path(record_path)
                try:
                    kwargs = {"dir_fd": opened[-1]} if has_dir_fd else {}
                    name = item.name if has_dir_fd else str(item)
                    descriptor = os.open(name, file_flags, **kwargs)
                    try:
                        actual = os.fstat(descriptor)
                        require(stat.S_ISREG(actual.st_mode)
                                and same_object(before, actual),
                                f"{record_path}: clause record changed during read")
                        if os.name == "nt":
                            require(_windows_final_path(descriptor) ==
                                    os.path.normcase(os.path.abspath(
                                        physical_root / item.relative_to(root))),
                                    f"{record_path}: clause record escaped catalog directory")
                        if not has_dir_fd:
                            for directory in chain:
                                require(not linked(directory) and
                                        same_object(directory.lstat(), directory.stat()),
                                        f"clause record directory changed: {directory}")
                        with os.fdopen(descriptor, "rb") as stream:
                            descriptor = -1
                            result[record_path] = stream.read()
                    finally:
                        if descriptor >= 0:
                            os.close(descriptor)
                except OSError as error:
                    raise DataError(f"{record_path}: could not read clause record: {error}") from error
        except OSError as error:
            raise DataError(f"could not inspect clause record directory: {error}") from error
        finally:
            for descriptor in reversed(opened):
                os.close(descriptor)
    return {path: result[path] for path in sorted(result)}
