# Historical paths for the held 0.2.72 files

The [manifest](manifest.json) names two commits outside the active coverage ancestry.
Both are reachable from the archived Git tip `57c070106756d93843183f4cfe619bc16ec9b527`.
The [path proof](origins.json) contains the UTF-8 commit bodies and the ordered Git
trees along the five original paths. Each tree entry gives the raw octal mode,
UTF-8 name and object ID. Unrelated subtrees are represented only by their IDs.

To reproduce a path, hash the commit body with its Git object header, follow its
first-line tree ID and reconstruct each successive tree from the listed entries.
The final entry must be a regular file with the same Git ID as the retained bytes.
The manifest separately records the file length and SHA-256 digest.

This proof binds bytes to paths within the named commits. It does not establish
authorship, active qualification or approval of the held selection. The current
registry ledger has its own predecessor and frozen inputs.

## Offline verification

Run this Python 3 example from the repository root with assertions enabled.
It needs only the files in this directory and the standard library.

```python
import hashlib
import json
from pathlib import Path

if not __debug__:
    raise RuntimeError("Enable assertions")

folder = Path("research/qualification/held-adaptive-0-2-72")
proof = json.loads((folder / "origins.json").read_bytes())
rows = json.loads((folder / "manifest.json").read_bytes())["retained"]

def oid(kind, body):
    header = f"{kind} {len(body)}\0".encode("ascii")
    return hashlib.sha1(header + body).hexdigest()

assert proof["format"] == "git-sha1"
assert len(rows) == len({row["path"] for row in rows}) == 5
assert set(proof["commits"]) == {row["commit"] for row in rows}
visited = set()
for row in rows:
    commit = proof["commits"][row["commit"]].encode("utf-8")
    assert oid("commit", commit) == row["commit"]
    key, current = commit.split(b"\n", 1)[0].decode("ascii").split()
    assert key == "tree"
    mode = "40000"
    for name in row["original"].split("/"):
        assert mode == "40000" and name not in ("", ".", "..")
        entries = proof["trees"][current]
        visited.add(current)
        tree = b"".join(
            f"{m} {n}\0".encode("utf-8") + bytes.fromhex(child)
            for m, n, child in entries
        )
        assert oid("tree", tree) == current
        [(mode, current)] = [(m, child) for m, n, child in entries if n == name]
    path = Path(row["path"])
    assert path.parent == folder and path.resolve().parent == folder.resolve()
    data = path.read_bytes()
    assert mode == "100644" and oid("blob", data) == current == row["blob"]
    assert len(data) == row["bytes"]
    assert hashlib.sha256(data).hexdigest() == row["sha256"]
assert visited == set(proof["trees"])
print("Verified all five historical file paths")
```
