"""Regression tests for replay of two sibling proposals in one protected change."""
import unittest
from pathlib import Path
from unittest.mock import patch

from tools import distribution as d
from tools.records import DataError


class ProposalReplayTests(unittest.TestCase):
    def setUp(self):
        self.base = d._PROPOSAL_BASE
        self.first = d._PROPOSAL_FIRST
        self.last = d._PROPOSAL_SECOND
        self.source = d._PROPOSAL_SOURCE
        self.retained = "sces/releases/prior/qualification.json"
        base = {d.SCES_PUBLICATION: "old", self.retained: "original"}
        self.states = {self.base: base}
        for rev, edition in ((self.first, "rc1"), (self.last, "rc2")):
            folder = f"sces/releases/adaptive-license-index-0-2-107-{edition}/"
            self.states[rev] = {**base, d.SCES_PUBLICATION: edition}
            for name in ("claims-0001.json", "claims-0002.json", "qualification.json"):
                self.states[rev][folder + name] = name
        self.states[self.source] = self.states[self.first].copy()
        self.args = dict(base=self.base, fork=self.base, revision=self.last, parents=[self.source],
                         qualified=[self.base, self.first], baseline=self.first, inventories=self.states)

    def test_only_the_recorded_pair_replays_against_the_shared_base(self):
        self.assertEqual(d._proposal_replay_base(**self.args), self.base)
        for rev in (self.first, self.source, "f" * 40):
            self.assertEqual(d._proposal_replay_base(**dict(self.args, revision=rev)), self.first)

    def test_rejects_an_integrated_first_candidate_or_unverified_history(self):
        for delta in (dict(base=self.first), dict(fork=self.first), dict(parents=[self.source, self.first]),
                      dict(qualified=[self.base]), dict(baseline=self.base), dict(parents=[self.first])):
            with self.subTest(delta=delta), self.assertRaises(DataError):
                d._proposal_replay_base(**{**self.args, **delta})

    def test_rejects_missing_parts_extra_release_and_changed_protected_bytes(self):
        for rev in (self.first, self.last):
            for change in ("part", "extra", "overwrite", "drop", "stale"):
                states = {k: v.copy() for k, v in self.states.items()}
                state = states[rev]
                if change == "part":
                    del state[next(k for k in state if k.endswith("/claims-0002.json"))]
                elif change == "extra":
                    state["sces/releases/extra/qualification.json"] = "extra"
                elif change == "overwrite":
                    state[self.retained] = "changed"
                elif change == "drop":
                    del state[self.retained]
                else:
                    state[d.SCES_PUBLICATION] = "old"
                states[self.source] = states[self.first].copy()
                with self.subTest(rev=rev, change=change), self.assertRaises(DataError):
                    d._proposal_replay_base(**dict(self.args, inventories=states))

    def test_source_must_retain_first_report_bytes(self):
        self.states[self.source][d.SCES_PUBLICATION] = "replacement"
        with self.assertRaises(DataError):
            d._proposal_replay_base(**self.args)

    def _replay(self, calls, *, rejected=None, drop=False, alternate=False):
        later = "e" * 40
        second = "d" * 40 if alternate else self.last
        history = [self.base, self.first, self.source, second, later]
        self.states[second] = self.states[self.last]
        self.states[later] = self.states[second].copy()
        if drop:
            del self.states[later][next(k for k in self.states[later] if k.endswith("claims-0002.json"))]
        policy = Path("pinned-policy")

        def git(root, command, *args):
            if command == "rev-list":
                self.assertEqual(args[-1], self.base + ".." + later)
                return "".join(f"{child} {parent}\n" for parent, child in zip(history, history[1:])).encode()
            self.assertEqual(command, "merge-base")
            self.assertLessEqual(history.index(args[-2]), history.index(args[-1]))
            return b"" if args[0] == "--is-ancestor" else args[-2].encode()

        def validate(root, baseline, revision, bundle, cache, *, active, recorded, withdrawal):
            self.assertIs(bundle, policy)
            self.assertEqual((active, recorded, withdrawal), (True, False, False))
            calls.append((baseline, revision))
            if rejected == revision:
                raise DataError("rejected by policy")
            if revision == later and not self.states[baseline].keys() <= self.states[later].keys():
                raise DataError("later candidate dropped a required part")
            return [revision]

        with (patch.object(d, "_git", git),
              patch.object(d, "_git_blobs", lambda root, oid, *args: self.states[oid]),
              patch.object(d, "_replay_historical_claims", validate)):
            return d._checked_historical_claims(Path("."), self.base, later, policy, {})

    def test_both_must_pass_and_the_next_change_inherits_rc2(self):
        calls = []
        self.assertEqual(self._replay(calls), ["e" * 40])
        self.assertEqual(calls, [(self.base, self.first), (self.base, self.last), (self.last, "e" * 40)])
        with self.assertRaisesRegex(DataError, "dropped a required part"):
            self._replay([], drop=True)
        ordinary = []
        self._replay(ordinary, alternate=True)
        self.assertEqual(ordinary[1:], [(self.first, "d" * 40), ("d" * 40, "e" * 40)])

    def test_rejection_of_either_edition_stops_replay(self):
        for count, rejected in enumerate((self.first, self.last), 1):
            calls = []
            with self.subTest(rejected=rejected), self.assertRaisesRegex(DataError, "rejected by policy"):
                self._replay(calls, rejected=rejected)
            self.assertEqual(len(calls), count)
            self.assertEqual(calls[-1], (self.base, rejected))
