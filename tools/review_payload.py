"""Read exact, bounded ranges from a private review spool without materializing a bundle."""
from dataclasses import dataclass, field
from hashlib import sha256
from mmap import mmap
from typing import BinaryIO

from .records import require


_BLOCK = 1024 * 1024


@dataclass(frozen=True, slots=True)
class CapturedFile:
    """A file within a read-only mapping. Valid only during its capture context."""

    _source: mmap | bytes | bytearray = field(repr=False)
    offset: int
    size: int
    checksum: str

    def __post_init__(self):
        require(0 <= self.offset <= self.offset + self.size <= len(self._source),
                "invalid review file extent")

    def transfer(self, *, prefix=b"", destination: BinaryIO | None = None):
        """Check the original digest even when computing a separate prefixed digest."""
        original = sha256()
        result = sha256(prefix) if prefix else original
        stop = self.offset + self.size
        for start in range(self.offset, stop, _BLOCK):
            end = min(start + _BLOCK, stop)
            block = self._source[start:end]
            require(len(block) == end - start, "short review file read")
            original.update(block)
            if prefix:
                result.update(block)
            if destination is not None:
                require(destination.write(block) == len(block), "short review file write")
        require(original.hexdigest() == self.checksum, "review file digest mismatch")
        return result.hexdigest()


def payload_digest(data, prefix=b""):
    if isinstance(data, CapturedFile):
        return data.transfer(prefix=prefix)
    digest = sha256(prefix)
    digest.update(data)
    return digest.hexdigest()


def write_payload(destination, data):
    if isinstance(data, CapturedFile):
        data.transfer(destination=destination)
    else:
        require(destination.write(data) == len(data), "short review file write")


def reviewer_files(evidence):
    """Keep stable inert names and the issuer's exact path ordering."""
    names = {f"sces-{index:05}.data": path for index, path in enumerate(sorted(evidence), start=1)}
    return names, {name: evidence[path] for name, path in names.items()}

def payload_view(data):
    """Borrow exactly the specified extent. Use as a context manager."""
    if isinstance(data, CapturedFile):
        return memoryview(data._source)[data.offset:data.offset + data.size].toreadonly()
    return memoryview(data).toreadonly()
