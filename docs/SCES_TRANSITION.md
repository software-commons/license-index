# License Index policy transition evidence

On 2026-12-27 UTC we checked conditions 2 and 5 of the
[compatibility decision](https://github.com/software-commons/.github/blob/71bd4a3e651253ede1e4506e4db6781043ff4837/docs/decisions/LICENSE_INDEX_SCES_COMPATIBILITY.md).
The decision merged in organization PR #8. The published `sces-v1.0.1`
tag resolves to that same commit, `71bd4a3e651253ede1e4506e4db6781043ff4837`.
Its bundle digest is `94833c2d5ffff7f2d9b3ba99dd74f2573e115f54491b04530429e21a433b200d`.
The previous `sces-v1.0` tag resolves to `ab26f278422772f2d9e5d4dd016407d14372a710`
with digest `14da3f31f697ab828d4a4560f060dbe511861020db54bea7bc531e20ea0855ce`.

## Public fixtures

The published policy and reviewed candidate `9544195de2241144e3221caa183414aba0dde7dc`
match under `evidence/v1`, `tools/sces` and both rehearsal scripts. Run the
following from the published policy checkout with Python 3.12.3, attrs
26.1.0, jsonschema 4.10.3 and pyrsistent 0.20.0. Supply complete local Git
repositories with HEAD at the indicated License Index commits. Each script
creates its own disposable checkout. Keep assertions enabled.

```sh
python -I -B tests/rehearse_license_index.py "$SINGLE"
python -I -B tests/rehearse_multipart.py "$MULTI"
```

| Fixture HEAD | Build (s) | Fresh verification (s) | Result against reviewed expectations |
| --- | ---: | ---: | --- |
| `a82e4082688871893fce804d1183fbd2589c660a` | 46.33 | 76.74 | 2,082 selected claims and 4,164 verifications matched |
| `d0026e9ac1176a86b11926f748d5d99de9709c24` | 328.14 | 344.46 | 37,860 selected claims and 75,744 verification summaries matched |

The single-file run preserved the claim bytes. Only the source commit,
selection digest, policy digest and input digest changed in the report.
The rebuild and independent verification bound them to the actual inputs.
The multipart run matched the 0.2.106 predecessor, ordered selection,
39,336 registered records, 41,075 dependencies and verification digest
`26d4dd440316d4b51facd7b92e95ed14bbdacc5f27cbc4426ce9509db77036c3`.
The two ordered payload digests matched both report and bytes.

1. `9e6c9bee75d6eb686ba72801d9cf98c9f75efae3912cafb08eb572be453b71b9`
2. `b2400035d39360d3249fe4a14c1d6a46b8c9ab0e8b22fa3a659c0542d76a9d7b`

Both processes for each fixture enforced the selected claims' and supporting
records' revalidation deadlines at actual UTC during 19:59:57–20:14:07.
No historical clock override was used. Timings reflect concurrent workloads.

## Paired retained-history comparison

The historical path in `tools/qualification.py` preserves the original
release contract. The following additional study checks migration with
the evidence fixed. Both sides use the protected predecessor
`654fbf12327d39c0380b8696a60a60b5d41539a5` as explicit base.
The retained cutoff `f1d8a62a9bc1201303b8ceb335fcb17737690802` is its
direct child. Its selection is byte-identical to the predecessor's.
The report at `sces/releases/bulk-protected-integration-0-2-71/qualification.json`
has SHA-256 `4a31780d61d8b1d89e2ac5bcd34feaaf4e8831d43f2639083aa0534c0b8b6bf6`
in that trusted base. Neither policy derives the base from the candidate.

To reproduce, use two disposable copies of the retained cutoff. Keep the
original adoption on the legacy side. On the other side commit only the
digest substitution in `sces/adoption.json`. Check that the complete tree
diff contains only that file. Both copies retain the same records, evidence
artifacts, releases and advisories. In each working copy update the cutoff
selection using this recipe with the corresponding source HEAD and the
predecessor path and digest above. Preserve the assessment timestamps.

```python
request = dict(selection, release="retained-comparison", dataset_version="0.2.71-study",
               source_commit=source, previous_report=dict(path=path, sha256=digest),
               scope="Disposable retained history comparison only.",
               limitations=["No production qualification or publication."])
raw = (json.dumps(request, sort_keys=True, ensure_ascii=False, separators=(",", ":")) + "\n").encode()
```

Write those bytes to `sces/publication.json`. With the runner from License
Index `b4546a207ea53424c319c5c9d12107aef809c7aa`, execute each build and
verification in separate processes. Use the matching policy checkout and
digest, the absolute consumer directory and the explicit base above.

```sh
for mode in --write-build --session-deadline; do
  python -I -B tools/sces_batched_git.py "$POLICY/tools/sces/validate.py" \
    "$CONSUMER" software-commons/license-index "$DIGEST" "$BASE" - "$mode" || exit 1
done
```

The old source was the cutoff. The disposable new source was
`9a61a96396efa44da17973b38a1914106d68403c`. Reproduction can assign a
different commit identity. To recreate this one use Git author and committer
`Disposable comparison <test@example.invalid>`, timestamp `1798402177 -0600`
and message `Local policy comparison only`. This timestamp identifies the
commit only. Leave the validation clock at current UTC. Check the parent
and exact tree delta.
Both reports linked the same base report. Both checks yielded 2,019
identical ordered claims, 4,038 matching verifications, payload SHA-256
`1a5e90b9a9f96849e4b52151ab5a52079e28e7aefbc4d7ca6302f555f616612b`
and earliest deadline 2027-02-23T00:00:00Z.

| Field | Legacy | Published |
| --- | --- | --- |
| Report SHA-256 | `e9805d1e28fdc2d0cb0d9c4ec7f9f3e137716ad0744e3b632404eaaaf6833494` | `3c4176cb8fc574d843fdd2fccef825505069ac2158b234257b8fd19165bd7c22` |
| Selection SHA-256 | `eb9e23dd416d3b2cd00b8984278e0ea59e812ad592840edeef9c43aca16519b4` | `f46ad836825d687357cbd1f162fded64fa7b43dcb58b7cc9fe4ea86776aa98b7` |
| Inputs SHA-256 | `8762b318e4feb96d8d495c61523cbc235cf2af06c0bc807792b01c520c8b2e15` | `736e03f929319c519c1eb4ed4bfddb427a3a4b2735d0c0b6c9b9efeebe8e0eb2` |

The only changed report fields were `policy_sha256`, `inputs_sha256`,
`source_commit` and `selection_sha256`. The adoption change altered the
policy and input identities. Its commit changed the selection's source
and therefore the selection hash. No claim changed eligibility in this
comparison. Keep both disposable builds outside published history.

## Production successor verification

We separately rebuilt `adaptive-license-index-0-2-107-rc2` with the published
policy on 2026-12-27. Use the same two commands and explicit base as above.
In a new disposable checkout at `b4546a207ea53424c319c5c9d12107aef809c7aa`
retain the submitted selection, all history and evidence. Omit only the
three generated files in the RC2 release directory before building.
The pinned source commit is `39ede20c12c5fc0c1ea915471788493593bf990f`.
Check the previous report link against the trusted 0.2.71 path and digest
above. Compare every generated byte with the submitted Git blobs.

A fresh process verified all 38,183 selected claims. The rebuilt report
and both ordered parts matched byte for byte.

| Output | SHA-256 |
| --- | --- |
| Selection | `6746ef3de35ad1e040e75875d441a68d55311715a735926b06033da72421796a` |
| Report | `06470c9bdf68a5e78630fba9c45e0ed3167475400087f808102131ae9e0ff43c` |
| Part 1 | `6572d2cd0087f2a16d92855893f6786bc1a6d2799485751b699f1f04fea65f18` |
| Part 2 | `d202e3ae355802274b67f010315ac1fc6d19375ff44cd612af040bb999feee3c` |

The earliest supporting deadline is **2027-01-02T23:59:59Z**.
Recheck actual eligibility before use. The paired comparison concerns
retained history only. It makes no claim that the old single-file policy
can publish RC2. No study creates new approval, extends a deadline,
replaces independent review or authorizes publication.
