# Complete-profile research workflow

Research one exact publisher edition against all 33 versioned attribute
questions before drafting a qualification release. During research, acquire
the controlling publisher source, preserve its bytes where permitted and
record the digest, edition and contrary passages. The independent reviewer
must reopen or reacquire the exact material. Existing selected cells remain
the baseline.
Each missing cell needs a bounded source claim and an exact derived mapping.
Use `unresolved` when the source addresses only part of the whole question.
A textual absence does not create a permission.
Classify each source proposition by what it says before deriving an attribute
state. A conditional state can come from a permission, duty, or termination
consequence. The desired state alone cannot determine the source predicate.
Carry the exact trigger into both the source claim and mapping conditions.

Freeze a 33-row research matrix, then run an early independent challenge of
the full question meanings and source limits. Correct the matrix before
serializing claims. Assemble the candidate deterministically, with a manifest
of exact claim and dependency hashes. Keep each cohort small enough for a
reviewer to inspect the full source, all claim pairs and contrary sections.
Keep the frozen records available to the reviewer alongside the summary.

Run these checks from the repository root before substantive verification.

```text
python tools/validate_full_profile_matrix.py MATRIX --repo REPO --source SOURCE
python tools/preflight_complete_profile.py PACKET --repo REPO --release BASE_RELEASE --candidate-id ID
python tools/preflight_profile_cohort.py PACKET --cohort N --source SOURCE
```

The matrix check compares the exact 33 questions/options and source digest.
The consumer preflight projects the proposed mappings onto the selected
baseline and requires one fact for every question. It also checks source
citation modality against its claim. The cohort preflight checks frozen record
hashes, source spans, premise edges, source roles, and scope applicability
without dumping records into the reviewer's context. These scripts are
mechanical screens. Separate review must confirm whether each source
passage describes a grant, duty or consequence.

Separate Codex research and independent-review executions must each directly
inspect the complete source and challenge all relevant questions, conditions,
contrary provisions, and exact claim/dependency bytes. Preserve native run
identities, direct acquisition traces, limitations, and reproduced mappings.
Reuse a prior verification only when the claim **and every dependency byte**
are unchanged and the policy, scope and freshness requirements still hold.
Redo an affected cohort when source edges change. Record a qualifying
disposition only after both phases support it.

Run pinned eligibility on the isolated complete packet, with its exact source,
artifacts and adoption record, before copying reviewed files into the branch.
The isolated check prevents a full repository scan for a faulty packet.
Copy and stage only byte-identical packet paths. Bind the proposed selection
to their source commit. Run the pinned SCES release writer once for an
appropriately sized batch of complete profiles. Only a passing selected release
counts as production coverage. Keep protected integration and public release
as separate gates.
