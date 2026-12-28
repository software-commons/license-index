"""Select a retained consumer test fixture only after checking withdrawal history."""

from functools import lru_cache
from hashlib import sha256
import json


@lru_cache(maxsize=1)
def _withdrawn_tip(root):
    reports = sorted((root / "sces/releases").glob("*/qualification.json"))
    advice = {p.stem: p for p in (root / "sces/advisories").glob("*.json")}
    if not reports and not advice:
        return None
    if not reports or {p.parent.name for p in reports} != advice.keys():
        raise AssertionError("incomplete advisory coverage")
    links, hashes = {}, {}
    for path in reports:
        name = path.relative_to(root).as_posix()
        raw = path.read_bytes()
        report = json.loads(raw)
        advisory = json.loads(advice[path.parent.name].read_bytes())
        hashes[name] = sha256(raw).hexdigest()
        if report["release"] != path.parent.name or advisory["report"] != {"path": name, "sha256": hashes[name]}:
            raise AssertionError("withdrawal and archived report differ")
        if not advisory["affected"]:
            raise AssertionError("withdrawal has no affected claims")
        links[name] = report.get("previous_report")
    tip, = links.keys() - {link["path"] for link in links.values() if link}
    current = tip
    while (link := links.pop(current)) is not None:
        current = link["path"]
        if current not in links or link["sha256"] != hashes[current]:
            raise AssertionError("broken withdrawal chain")
    if links:
        raise AssertionError("disconnected withdrawal chain")
    assessment = json.loads((root / "registry/coverage/current.json").read_bytes())["assessment"]
    if (assessment["qualification"]["selected_claims"] != 0
            or assessment["catalog"]["accepted_entities"] != 0):
        raise AssertionError("inactive coverage must not select archived knowledge")
    return tip


def withdrawn_report(root):
    """Use only for read-only repository tests. The active and empty cases return None."""
    selection = root / "sces/publication.json"
    if selection.exists() or selection.is_symlink():
        return None
    tip = _withdrawn_tip(root)
    return json.loads((root / tip).read_bytes()) if tip else None
