"""Read exact, bounded ranges from a private review spool without materializing a bundle."""
from codecs import getincrementaldecoder
from dataclasses import dataclass, field
from hashlib import sha256
import json
from mmap import mmap
import re
from typing import BinaryIO

from .records import require


EVIDENCE_PROOF_BATCH = 128
MAX_TRACE_BYTES = 32 * 1024 * 1024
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


_NONSPACE = re.compile(rb"\S")


def patch_body_inspected(diff, inspections):
    """Require a complete displayed record of the highest available priority.

    A compact JSON line can exceed the entire trace budget. Count its priority
    even when no displayed record is long enough to match it.
    """
    displayed = {line for output in inspections for line in output.encode("utf-8").split(b"\n") if line}
    if not displayed:
        return False
    return _has_patch_record(diff, max(map(len, displayed)), displayed)


def check_patch_capacity(diff, evidence_count=0):
    """Necessary lower bound only. Actual trace size is checked again at review."""
    batches = (evidence_count + EVIDENCE_PROOF_BATCH - 1) // EVIDENCE_PROOF_BATCH
    # Minimal event framing, the displayed patch witness and SCES proof lines.
    framing = (b'{"type":"thread.started"}\n{"type":"turn.started"}\n'
               b'{"type":"item.completed","item":{"type":"command_execution","aggregated_output":""}}\n'
               b'{"type":"item.completed","item":{"type":"agent_message","text":""}}\n'
               b'{"type":"turn.completed"}')
    reserved = len(framing) + 64 + sum(len(f"sces-proof {i} ") + 64 for i in range(batches))
    available = MAX_TRACE_BYTES - reserved
    # Even a control byte requires at most six JSON bytes.
    if diff.size * 6 > available:
        require(_has_patch_record(diff, available, None),
                "no complete priority patch record fits the review trace limit")


def _fits_json(view, start, stop, available):
    decoder = getincrementaldecoder("utf-8")()
    try:
        for offset in range(start, stop, _BLOCK):
            end = min(stop, offset + _BLOCK)
            text = decoder.decode(view[offset:end], final=end == stop)
            available -= len(json.dumps(text, ensure_ascii=False).encode("utf-8")) - 2
            if available < 0:
                return False
    except UnicodeDecodeError:
        return False
    return True


def _has_patch_record(diff, longest, displayed):
    section = "metadata"
    best = matched = 0
    with payload_view(diff) as view:
        for record in re.finditer(rb"[^\n]+", view):
            start, stop = record.span()
            head = bytes(view[start:min(stop, start + 20)])
            if head.startswith(b"diff --git "):
                section = "metadata"
                continue
            elif head.startswith(b"@@ "):
                section = "text"
                continue
            elif head == b"GIT binary patch":
                section = "binary"
                continue
            elif section == "text" and head.startswith((b"+", b"-")):
                priority = 4 if _NONSPACE.search(view, start + 1, stop) else 3
            elif section == "binary" and not head.startswith((b"literal ", b"delta ")):
                priority = 2
            elif section == "metadata" and head.startswith(
                    (b"old mode ", b"new mode ", b"new file mode ", b"deleted file mode ")):
                priority = 1
            else:
                continue
            best = max(best, priority)
            if (priority == best and stop - start <= longest
                    and (_fits_json(view, start, stop, longest) if displayed is None
                         else bytes(view[start:stop]) in displayed)):
                matched = priority
                if matched == 4:
                    return True
    return best > 0 and matched == best
