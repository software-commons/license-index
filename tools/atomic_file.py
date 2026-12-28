"""Publish immutable files and replace approved local targets without link traversal."""

from contextlib import ExitStack, contextmanager
import errno
from hashlib import sha256
import os
from pathlib import Path
import re
import secrets
import stat
import sys
from typing import NamedTuple
import unicodedata


class InstallError(ValueError):
    """An invalid expression, unsupported rendering, or unsafe install target."""


_UNSAFE_CATEGORIES = {"Cc", "Cf", "Cs", "Zl", "Zp"}
_JOINERS = {"\u200c", "\u200d"}
_UNSAFE_PATH_CHARACTERS = frozenset('<>:"/\\|?*')
_RESERVED_PATH_STEM = re.compile(
    r"(?:CON|PRN|AUX|NUL|CONIN\$|CONOUT\$|(?:COM|LPT)[1-9¹²³])",
    re.IGNORECASE,
)


def _unsafe_character(character):
    return unicodedata.category(character) in _UNSAFE_CATEGORIES and character not in _JOINERS


def validate_output_path(output):
    if not output.name or (output.anchor and not output.is_absolute()):
        raise InstallError("Supply a filename or a fully qualified output path")
    if output.anchor.startswith(("\\\\?\\", "\\\\.\\")):
        raise InstallError("Windows device paths are not valid license output paths")
    parts = output.parts[1:] if output.anchor else output.parts
    for name in parts:
        stem = name.partition(".")[0].rstrip(" ")
        if (
            name == ".."
            or name.endswith((" ", "."))
            or _RESERVED_PATH_STEM.fullmatch(stem)
            or any(character in _UNSAFE_PATH_CHARACTERS or _unsafe_character(character) for character in name)
        ):
            raise InstallError(f"Unsafe output path component {name!r}")
    return output.absolute()


def is_link(info):
    return stat.S_ISLNK(info.st_mode) or bool(
        getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
    )


def _check_target(get_stat, output, force, dry_run):
    try:
        info = get_stat()
    except FileNotFoundError:
        return
    if is_link(info) or not stat.S_ISREG(info.st_mode):
        raise InstallError(f"Output must be a regular file path: {output}")
    if not force and not dry_run:
        raise InstallError(f"Output already exists: {output}. Use --force to replace it.")
    return info


def _complete_file(descriptor, content):
    with os.fdopen(descriptor, "wb") as stream:
        stream.write(content)
        stream.flush()
        os.fsync(stream.fileno())


def open_posix_parent(path):
    # Walk no-follow directory handles so replacing a path component cannot
    # redirect a subsequent operation to a different directory.
    directory_flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    directory = os.open(path.anchor, directory_flags)
    try:
        for part in path.parts[1:-1]:
            child = os.open(part, directory_flags, dir_fd=directory)
            os.close(directory)
            directory = child
        return directory
    except BaseException:
        os.close(directory)
        raise


def _without_darwin_acl(directory):
    if sys.platform != "darwin":
        return True
    import ctypes

    # Extended ACLs can grant DELETE_CHILD independently of the BSD mode.
    libc = ctypes.CDLL("/usr/lib/libSystem.B.dylib", use_errno=True)
    get_acl = libc.acl_get_fd_np
    get_acl.argtypes = (ctypes.c_int, ctypes.c_uint)
    get_acl.restype = ctypes.c_void_p
    free_acl = libc.acl_free
    free_acl.argtypes = (ctypes.c_void_p,)
    free_acl.restype = ctypes.c_int
    ctypes.set_errno(0)
    acl = get_acl(directory, 0x00000100)  # ACL_TYPE_EXTENDED
    if acl:
        free_acl(acl)
        return False
    return ctypes.get_errno() in {errno.ENOENT, errno.ENOTSUP}


def _trusted_posix_staging_parent(directory, owner):
    info = os.fstat(directory)
    shared = info.st_mode & (stat.S_IWGRP | stat.S_IWOTH)
    return (info.st_uid in {0, owner} and (not shared or info.st_mode & stat.S_ISVTX)
            and _without_darwin_acl(directory))


def _posix_staging_parent(directory, output_parent, handles):
    owner = os.geteuid()
    if _trusted_posix_staging_parent(directory, owner):
        return directory, output_parent
    # A shared output directory may be a valid destination. Stage under a
    # protected parent on the same filesystem so publication remains atomic.
    device = os.fstat(directory).st_dev
    candidates = (os.environ.get("TMPDIR"), "/tmp", "/var/tmp", Path.home())
    for name in filter(None, candidates):
        try:
            path = Path(name).resolve(strict=True)
            staging_parent = open_posix_parent(path / "unused")
        except (OSError, RuntimeError):
            continue
        with ExitStack() as candidate:
            candidate.callback(os.close, staging_parent)
            if (os.fstat(staging_parent).st_dev == device
                    and _trusted_posix_staging_parent(staging_parent, owner)
                    and os.access(".", os.W_OK | os.X_OK, dir_fd=staging_parent)):
                handles.callback(candidate.pop_all().close)
                return staging_parent, path
    raise InstallError("No trusted same-filesystem staging directory is available for the shared output directory")


@contextmanager
def _private_posix_stage(parent):
    name = f".license-index-{secrets.token_hex(16)}.tmp"
    os.mkdir(name, mode=0o700, dir_fd=parent)
    try:
        directory = os.open(name, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=parent)
    except BaseException:
        os.rmdir(name, dir_fd=parent)
        raise
    with ExitStack() as handles:
        handles.callback(os.close, directory)
        identity = os.fstat(directory)
        try:
            if (identity.st_uid != os.geteuid() or identity.st_mode & 0o077
                    or not _without_darwin_acl(directory)):
                raise InstallError("The license staging directory is not private")
            yield directory, name
        finally:
            try:
                current = os.stat(name, dir_fd=parent, follow_symlinks=False)
                if os.path.samestat(identity, current) and _trusted_posix_staging_parent(parent, os.geteuid()):
                    os.rmdir(name, dir_fd=parent)
            except FileNotFoundError:
                pass
            except OSError as error:
                if error.errno not in {errno.ENOTEMPTY, errno.EEXIST}:
                    raise


def _exchange_posix(source_directory, source, target_directory, target):
    """Atomically exchange two names without deleting either entry."""
    import ctypes

    if sys.platform.startswith("linux"):
        name = "renameat2"
    elif sys.platform == "darwin":
        name = "renameatx_np"
    else:
        raise InstallError("Replacing a file requires an atomic exchange on this platform")
    exchange = getattr(ctypes.CDLL(None, use_errno=True), name, None)
    if exchange is None:
        raise InstallError("Replacing a file requires an atomic exchange on this platform")
    exchange.argtypes = (ctypes.c_int, ctypes.c_char_p, ctypes.c_int, ctypes.c_char_p, ctypes.c_uint)
    exchange.restype = ctypes.c_int
    # RENAME_EXCHANGE on Linux and RENAME_SWAP on macOS use the same flag.
    if exchange(source_directory, os.fsencode(source), target_directory, os.fsencode(target), 0x2):
        error = ctypes.get_errno()
        raise OSError(error, os.strerror(error))


def _posix_file_metadata(info):
    return info.st_size, info.st_mtime_ns, info.st_mode, info.st_uid, info.st_gid


def _posix_file_fingerprint(descriptor):
    before = os.fstat(descriptor)
    digest = sha256()
    offset = 0
    while offset < before.st_size:
        chunk = os.pread(descriptor, min(1024 * 1024, before.st_size - offset), offset)
        if not chunk:
            break
        digest.update(chunk)
        offset += len(chunk)
    after = os.fstat(descriptor)
    if (offset != before.st_size or _posix_file_metadata(before) != _posix_file_metadata(after)
            or before.st_ctime_ns != after.st_ctime_ns):
        raise InstallError("Output changed while checking its bytes")
    return before, digest.digest()


class _PinnedPosixTarget(NamedTuple):
    descriptor: int
    info: os.stat_result
    digest: bytes


def _posix_path_matches(path, directory, entry):
    try:
        parent = open_posix_parent(path)
        try:
            return (os.path.samestat(os.fstat(parent), os.fstat(directory))
                    and os.path.samestat(os.stat(path.name, dir_fd=parent, follow_symlinks=False), entry))
        finally:
            os.close(parent)
    except OSError:
        return False


def _posix_recovery_location(stage, expected, entry):
    if _posix_path_matches(expected, stage, entry):
        return expected
    try:
        if sys.platform.startswith("linux"):
            directory = Path(f"/proc/self/fd/{stage}").readlink()
        elif sys.platform == "darwin":
            import fcntl

            # F_GETPATH writes a NUL-terminated pathname into a MAXPATHLEN buffer.
            raw = fcntl.fcntl(stage, fcntl.F_GETPATH, bytes(1024))
            directory = Path(os.fsdecode(raw.split(b"\0", 1)[0]))
        else:
            return None
    except OSError:
        return None
    candidate = directory / expected.name
    if directory.is_absolute() and _posix_path_matches(candidate, stage, entry):
        return candidate


def _replace_posix_regular(stage, temporary, directory, output, previous, staged, recovery):
    try:
        _exchange_posix(stage, temporary, directory, output.name)
    except (InstallError, OSError):
        # A rejected atomic exchange leaves the staged file private.
        os.unlink(temporary, dir_fd=stage)
        raise
    try:
        displaced = os.stat(temporary, dir_fd=stage, follow_symlinks=False)
        if stat.S_ISREG(displaced.st_mode) and os.path.samestat(previous.info, displaced):
            latest, digest = _posix_file_fingerprint(previous.descriptor)
            # Exchange itself can update ctime. Compare the content and stable metadata.
            if _posix_file_metadata(latest) == _posix_file_metadata(previous.info) and digest == previous.digest:
                # A writer may still hold the previous file open. Preserve its directory entry.
                location = _posix_recovery_location(stage, recovery, displaced)
                if location is not None and _posix_path_matches(output, directory, staged):
                    return location
    except (InstallError, OSError):
        pass  # Treat an unstable or unreadable displaced file as changed.

    # A second exchange cannot be conditioned on the destination's inode.
    # Preserve the displaced entry and leave the current destination alone.
    try:
        entry = os.stat(temporary, dir_fd=stage, follow_symlinks=False)
        location = _posix_recovery_location(stage, recovery, entry)
    except OSError:
        location = None
    message = "Output changed during replacement."
    if location is not None:
        message += f" Preserved the displaced entry at {location}"
    else:
        message += f" Unable to verify a recovery path for staging directory {recovery.parent.name}."
    raise InstallError(message)


def _pin_posix_target(directory, name, output, handles):
    # Open without following a link or waiting on a concurrently substituted FIFO.
    try:
        descriptor = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=directory)
    except FileNotFoundError:
        return None
    except OSError as error:
        if error.errno == errno.ELOOP:
            raise InstallError(f"Output must be a regular file path: {output}") from error
        raise
    handles.callback(os.close, descriptor)
    _check_target(lambda: os.fstat(descriptor), output, force=True, dry_run=False)
    info, digest = _posix_file_fingerprint(descriptor)
    return _PinnedPosixTarget(descriptor, info, digest)


def _rollback_posix_pair(stage, directory, output, staged, recovery):
    """Only unlink a private entry. A concurrent replacement must survive."""
    try:
        if not _posix_path_matches(output, directory, staged):
            return
        # The public name can change after inspection. Move whatever is there
        # into our private directory, then check the actual displaced inode.
        os.rename(output.name, recovery.name, src_dir_fd=directory, dst_dir_fd=stage)
    except FileNotFoundError:
        return
    displaced = os.stat(recovery.name, dir_fd=stage, follow_symlinks=False)
    if os.path.samestat(displaced, staged):
        # Identical inode and bytes cannot rule out a writer holding an open
        # descriptor. Keep the complete first file out of the retry path.
        location = _posix_recovery_location(stage, recovery, displaced)
        return location or recovery
    try:
        os.link(recovery.name, output.name, src_dir_fd=stage, dst_dir_fd=directory,
                follow_symlinks=False)
    except OSError as error:
        location = _posix_recovery_location(stage, recovery, displaced)
        raise InstallError(f"Concurrent output retained at {location or recovery}") from error
    os.unlink(recovery.name, dir_fd=stage)


def _write_posix(output, content, force, dry_run, before_publish, after_publish=None):
    with ExitStack() as handles:
        directory = open_posix_parent(output)
        handles.callback(os.close, directory)

        def stat_target():
            return os.stat(output.name, dir_fd=directory, follow_symlinks=False)

        if dry_run:
            _check_target(stat_target, output, force, dry_run)
            return
        if force:
            previous = _pin_posix_target(directory, output.name, output, handles)
        else:
            _check_target(stat_target, output, force, dry_run=False)
            previous = None

        staging_parent, staging_path = _posix_staging_parent(directory, output.parent, handles)
        with _private_posix_stage(staging_parent) as (stage, stage_name):
            temporary = "license"
            descriptor = os.open(
                temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o666, dir_fd=stage
            )
            exchange_attempted = False
            try:
                stage_pin = None
                if previous is not None:
                    try:
                        stage_pin = os.dup(descriptor)
                    except BaseException:
                        os.close(descriptor)
                        raise
                    handles.callback(os.close, stage_pin)
                _complete_file(descriptor, content)
                if before_publish is not None:
                    before_publish(stat_target)
                if previous is not None:
                    current = _check_target(stat_target, output, force=True, dry_run=False)
                    if (current is None or not os.path.samestat(previous.info, current)
                            or _posix_file_metadata(previous.info) != _posix_file_metadata(current)
                            or previous.info.st_ctime_ns != current.st_ctime_ns):
                        raise InstallError(f"Output changed during replacement: {output}")
                    staged = os.fstat(stage_pin)
                    exchange_attempted = True
                    return _replace_posix_regular(stage, temporary, directory, output, previous, staged,
                                                  staging_path / stage_name / temporary)
                else:
                    staged = os.stat(temporary, dir_fd=stage, follow_symlinks=False)
                    os.link(
                        temporary,
                        output.name,
                        src_dir_fd=stage,
                        dst_dir_fd=directory,
                        follow_symlinks=False,
                    )
                    if not _posix_path_matches(output, directory, staged):
                        location = _posix_recovery_location(directory, output, staged)
                        message = f"Output changed during publication: {output}."
                        if location is not None:
                            message += f" The linked license is at {location}"
                        raise InstallError(message)
                    if after_publish is not None:
                        try:
                            after_publish()
                        except BaseException as error:
                            saved = _rollback_posix_pair(stage, directory, output, staged,
                                                         staging_path / stage_name / "rollback")
                            if saved is not None:
                                raise InstallError(f"{error}. First output retained at {saved}") from error
                            raise
            finally:
                if not exchange_attempted:
                    try:
                        os.unlink(temporary, dir_fd=stage)
                    except FileNotFoundError:
                        pass


def check_windows_parent(output):
    for parent in reversed(output.parents):
        info = parent.lstat()
        if is_link(info) or not stat.S_ISDIR(info.st_mode):
            raise InstallError(f"Output parent must be a regular directory path: {parent}")
    return info.st_dev, info.st_ino


class _WindowsInstall:
    """Documented Win32 handles for a pinned directory and its staged file."""

    _SHARE_READ = 0x00000001
    _LIST_DIRECTORY = 0x00000001
    _READ_ATTRIBUTES = 0x00000080
    _DELETE = 0x00010000
    _GENERIC_WRITE = 0x40000000
    _OPEN_REPARSE_POINT = 0x00200000
    _BACKUP_SEMANTICS = 0x02000000
    _CREATE_NEW = 1
    _OPEN_EXISTING = 3
    _RENAME_INFORMATION = 10
    _NAME_INFO = 2
    _DISPOSITION_INFO = 4
    _ATTRIBUTE_TAG_INFO = 9
    _DISK_FILE = 1
    _DUPLICATE_SAME_ACCESS = 0x00000002

    def __init__(self):
        import ctypes
        from ctypes import wintypes

        self._ctypes = ctypes
        self._types = wintypes
        self._invalid_handle = ctypes.c_void_p(-1).value
        native = ctypes.WinDLL("kernel32", use_last_error=True)
        nt = ctypes.WinDLL("ntdll")
        handle, word, pointer = wintypes.HANDLE, wintypes.DWORD, wintypes.LPVOID
        self._create_file = native.CreateFileW
        self._create_file.argtypes = (wintypes.LPCWSTR, word, word, pointer, word, word, handle)
        self._create_file.restype = handle
        self.close = native.CloseHandle
        self.close.argtypes = (handle,)
        self.close.restype = wintypes.BOOL
        self._get_info = native.GetFileInformationByHandleEx
        self._get_info.argtypes = (handle, ctypes.c_int, pointer, word)
        self._get_info.restype = wintypes.BOOL
        self._get_type = native.GetFileType
        self._get_type.argtypes = (handle,)
        self._get_type.restype = word
        self._set_info = native.SetFileInformationByHandle
        self._set_info.argtypes = (handle, ctypes.c_int, pointer, word)
        self._set_info.restype = wintypes.BOOL
        current_process = native.GetCurrentProcess
        current_process.argtypes = ()
        current_process.restype = handle
        self._process = current_process()
        self._duplicate = native.DuplicateHandle
        self._duplicate.argtypes = (handle, handle, handle, ctypes.POINTER(handle), word, wintypes.BOOL, word)
        self._duplicate.restype = wintypes.BOOL
        self._set_nt_info = nt.NtSetInformationFile
        self._set_nt_info.argtypes = (handle, pointer, pointer, word, ctypes.c_int)
        self._set_nt_info.restype = wintypes.LONG
        self._dos_error = nt.RtlNtStatusToDosError
        self._dos_error.argtypes = (wintypes.LONG,)
        self._dos_error.restype = word

    def _check(self, result):
        if not result:
            raise self._ctypes.WinError(self._ctypes.get_last_error())

    def _open(self, path, access, disposition, flags):
        handle = self._create_file(str(path), access, self._SHARE_READ, None, disposition, flags, None)
        self._check(handle if handle != self._invalid_handle else None)
        return handle

    def pin_directory(self, path, handles):
        handle = self._open(path, self._READ_ATTRIBUTES | self._LIST_DIRECTORY, self._OPEN_EXISTING,
                            self._BACKUP_SEMANTICS | self._OPEN_REPARSE_POINT)
        handles.callback(self.close, handle)
        info = (self._types.DWORD * 2)()
        self._check(self._get_info(handle, self._ATTRIBUTE_TAG_INFO, info, self._ctypes.sizeof(info)))
        attributes = info[0]
        if not attributes & stat.FILE_ATTRIBUTE_DIRECTORY or attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT:
            raise InstallError(f"Output parent must be a regular directory path: {path}")

    def pin_replacement(self, path, handles):
        try:
            handle = self._open(path, self._READ_ATTRIBUTES | self._DELETE, self._OPEN_EXISTING,
                                self._OPEN_REPARSE_POINT)
        except FileNotFoundError:
            return None
        handles.callback(self.close, handle)
        info = (self._types.DWORD * 2)()
        self._check(self._get_info(handle, self._ATTRIBUTE_TAG_INFO, info, self._ctypes.sizeof(info)))
        if (self._get_type(handle) != self._DISK_FILE
                or info[0] & (stat.FILE_ATTRIBUTE_DIRECTORY | stat.FILE_ATTRIBUTE_REPARSE_POINT)):
            raise InstallError(f"Output must be a regular file path: {path}")
        if info[0] & stat.FILE_ATTRIBUTE_READONLY:
            raise InstallError(f"Read-only output cannot be replaced: {path}")
        return handle

    def stage(self, path, handles):
        handle = self._open(path, self._GENERIC_WRITE | self._DELETE, self._CREATE_NEW, self._OPEN_REPARSE_POINT)
        handles.callback(self.close, handle)
        return handle

    def write(self, handle, content):
        import msvcrt

        duplicate = self._types.HANDLE()
        self._check(self._duplicate(self._process, handle, self._process, self._ctypes.byref(duplicate),
                                    0, False, self._DUPLICATE_SAME_ACCESS))
        try:
            descriptor = msvcrt.open_osfhandle(duplicate.value, os.O_WRONLY | os.O_BINARY)
        except BaseException:
            self.close(duplicate)
            raise
        _complete_file(descriptor, content)

    def rename(self, handle, name):
        ctypes, wintypes = self._ctypes, self._types

        class RenameInfo(ctypes.Structure):
            _fields_ = (("replace", wintypes.DWORD), ("directory", wintypes.HANDLE),
                        ("length", wintypes.DWORD), ("name", wintypes.WCHAR * 1))

        encoded = name.encode("utf-16-le")
        size = ctypes.sizeof(RenameInfo) + len(encoded) + 2
        buffer = ctypes.create_string_buffer(size)
        info = RenameInfo.from_buffer(buffer)
        info.length = len(encoded)
        ctypes.memmove(ctypes.addressof(buffer) + RenameInfo.name.offset, encoded, len(encoded))
        # Native FileRenameInformation with a simple name and a null RootDirectory
        # renames within the opened source file's directory. Zero rejects an occupied name.
        status = (ctypes.c_void_p * 2)()
        result = self._set_nt_info(handle, status, buffer, size, self._RENAME_INFORMATION)
        if result < 0:
            raise ctypes.WinError(self._dos_error(result))

    def publish(self, handle, name, force):
        if force:
            raise InstallError("Windows publication requires an unoccupied output path")
        self.rename(handle, name)

    def current_name(self, handle):
        ctypes = self._ctypes
        word = self._types.DWORD
        offset = ctypes.sizeof(word)
        buffer = ctypes.create_string_buffer(offset + 65536)
        self._check(self._get_info(handle, self._NAME_INFO, buffer, len(buffer)))
        length = word.from_buffer(buffer).value
        if not length or length % 2 or length > len(buffer) - offset:
            raise OSError(errno.EIO, "Invalid staged-file name returned by Windows")
        return buffer[offset:offset + length].decode("utf-16-le").rsplit("\\", 1)[-1]

    def discard_stage(self, handle, temporary_name):
        # An interruption can arrive just after rename succeeds. Verify the live handle name before deletion.
        ctypes = self._ctypes
        if self.current_name(handle).casefold() == temporary_name.casefold():
            delete = ctypes.c_ubyte(1)
            self._check(self._set_info(handle, self._DISPOSITION_INFO, ctypes.byref(delete), ctypes.sizeof(delete)))


def _finish_windows_replacement(native, previous, backup_name, output, published):
    if previous is None or native.current_name(previous).casefold() != backup_name.casefold():
        return
    try:
        if published:
            native.discard_stage(previous, backup_name)
        else:
            native.rename(previous, output.name)
    except OSError as error:
        location = output.parent / backup_name
        raise InstallError(f"Previous output was preserved at {location}: {error.strerror or error}") from error


def _write_windows(output, content, force, dry_run, before_publish, after_publish=None):
    native = _WindowsInstall()
    with ExitStack() as handles:
        # Deny write and delete sharing on each verified component before opening its child.
        for parent in reversed(output.parents):
            native.pin_directory(parent, handles)
        if dry_run:
            _check_target(output.lstat, output, force, dry_run)
            return
        if force:
            previous = native.pin_replacement(output, handles)
        else:
            _check_target(output.lstat, output, force, dry_run=False)
            previous = None

        temporary_name = f".license-index-{secrets.token_hex(16)}.tmp"
        if output.name.casefold() == temporary_name.casefold():
            temporary_name += ".stage"
        temporary = output.parent / temporary_name
        backup_name = f"{temporary_name}.previous"
        if backup_name.casefold() == output.name.casefold():
            backup_name += ".retained"
        handle = native.stage(temporary, handles)
        published = False
        try:
            native.write(handle, content)
            if before_publish is not None:
                before_publish(output.lstat)
            if previous is not None:
                native.rename(previous, backup_name)
            native.publish(handle, output.name, False)
            published = True
            if after_publish is not None:
                try:
                    after_publish()
                except BaseException:
                    native.discard_stage(handle, output.name)
                    raise
        finally:
            try:
                if previous is not None and not published:
                    published = native.current_name(handle).casefold() == output.name.casefold()
                _finish_windows_replacement(native, previous, backup_name, output, published)
            finally:
                if not published:
                    native.discard_stage(handle, temporary_name)


def preflight_new(output):
    output = validate_output_path(Path(output))
    write_license(output, b"", dry_run=True)
    _check_target(output.lstat, output, force=False, dry_run=False)


def write_pair(first, content, second, other):
    """Hold the first publication open until the second has succeeded."""
    writer = _write_windows if os.name == "nt" else _write_posix
    writer(validate_output_path(Path(first)), content, False, False, None,
           after_publish=lambda: write_license(Path(second), other))


def write_license(output: Path, content: bytes, *, force: bool = False, dry_run: bool = False,
                  before_publish=None, after_publish=None) -> Path | None:
    """Write the target. A new file can be rolled back if the final callback fails."""
    if after_publish is not None and (force or dry_run):
        raise InstallError("Final publication checks require a new file")
    output = validate_output_path(output)
    writer = _write_windows if os.name == "nt" else _write_posix
    try:
        if before_publish is not None:
            before_publish(output.lstat)
        if after_publish is not None:
            return writer(output, content, force, dry_run, before_publish, after_publish=after_publish)
        return writer(output, content, force, dry_run, before_publish)
    except FileExistsError as failure:
        if force:
            raise InstallError(f"Output changed during replacement: {output}") from failure
        raise InstallError(f"Output already exists: {output}. Use --force to replace it.") from failure
    except OSError as failure:
        if failure.errno in (errno.ELOOP, errno.ENOTDIR):
            raise InstallError("The output parent must be an existing directory without links") from failure
        raise InstallError(f"Could not write license to {output}: {failure.strerror or failure}") from failure
