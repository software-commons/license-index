# Complete-profile research workflow

Research one exact publisher edition against all 33 versioned attribute
questions before drafting a qualification release. Acquire the controlling
publisher source once, retain its original bytes and digest, and record the
edition and contrary passages. Existing selected cells remain the baseline;
each missing cell needs a bounded source claim and an exact derived mapping.
Use `unresolved` when the source addresses only part of the whole question.
A textual absence does not create a permission.
Classify each source proposition by what it says before deriving an attribute
state. A conditional state can come from a permission, duty, or termination
consequence; the desired state alone cannot determine the source predicate.
Carry the exact trigger into both the source claim and mapping conditions.

Freeze a 33-row research matrix, then run an early independent challenge of
the full question meanings and source limits. Correct the matrix before
serializing claims. Assemble the candidate deterministically, with a manifest
of exact claim and dependency hashes. Keep each cohort small enough for a
reviewer to inspect the full source, all claim pairs and contrary sections.
The compact handoff points to the frozen records; it does not replace them.

Run these cheap checks before substantive verification:

```text
python tools/validate_full_profile_matrix.py MATRIX --repo REPO --source SOURCE
python tools/preflight_complete_profile.py PACKET --repo REPO --release BASE_RELEASE --candidate-id ID
python tools/preflight_profile_cohort.py PACKET --cohort N --source SOURCE
```

The matrix check compares the exact 33 questions/options and source digest.
The consumer preflight projects the proposed mappings onto the selected
baseline and requires one fact for every question; it also checks source
citation modality against its claim. The cohort preflight checks frozen record
hashes, source spans, premise edges, source roles, and scope applicability
without dumping records into the reviewer's context. These scripts are
mechanical screens, not SCES findings. They cannot establish that a permission
predicate actually represents a grant rather than a duty or consequence.

Separate Codex research and independent-review executions must each directly
inspect the complete source and challenge all relevant questions, conditions,
contrary provisions, and exact claim/dependency bytes. Preserve native run
identities, direct acquisition traces, limitations, and reproduced mappings.
Reuse a prior verification only when the claim **and every dependency byte**
are unchanged; redo an affected cohort when source edges change. Dispose
claims only after both phases support them.

Run pinned eligibility on the isolated complete packet, with its exact source,
artifacts and adoption record, before copying reviewed files into the branch.
The isolated check prevents a full repository scan for a faulty packet.
Copy and stage only byte-identical packet paths; bind the proposed selection
to their source commit. Run the pinned SCES release writer once for an
appropriately sized batch of complete profiles. Only a passing selected release
counts as production coverage. Keep protected integration and public release
as separate gates.

For the Apache 2.0 benchmark, early review corrected three of 33 proposed
attribute states, and direct source research caught the full modification
question before any verification was emitted. Four cohorts yielded 56 research
and 56 independent-review records. Native Codex ledgers measured 2,835,642
input tokens (2,549,365 cached; 286,277 uncached) and 17,357 output tokens
across 11 executions from first matrix research to complete review, over
25.5 minutes. Isolated pinned eligibility passed 56/56 claims in 2.0 seconds.
These are **review-complete packet** costs, excluding orchestration, Git, and
the final release writer; they are not selected profiles per hour. The earlier
two-profile BSD benchmark used 7.25 million input tokens over 93 minutes.
The Apache packet is not production coverage until a later pinned release
selects it.
