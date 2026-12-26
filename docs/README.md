# Adopting the License Index development edition

Use this page to reproduce the combination checked in [License Index #168](https://github.com/software-commons/license-index/pull/168) and [License Tools #1](https://github.com/software-commons/license-tools/pull/1). It records development results for `0.2.107-rc1`. The proposed selection and its interpretation have no publication or recommendation approval.

For the RC2 development selection, follow the [current build instructions](../README.md#development). The hashes and commands below apply only to the archived RC1 combination.

## Choose a starting point

| Goal | Instructions |
| --- | --- |
| Read a local package with Commons Engine | [Data and operation guide](KNOWLEDGE.md) |
| Search, compare or resume an interview | [Command migration table](CLI.md) and [application guide](https://github.com/software-commons/license-tools/blob/37fc0ac426e8713ab2a019aa8c43dd61afa7523c/README.md) |
| Rebuild the data from a full history | [Prepare the checkouts and run both validators](../README.md#development) |
| Add or correct a finding | [Research status](RESEARCH_STATUS.md), [qualification](PROFILE_QUALIFICATION.md) and [maintenance](MAINTENANCE.md) |
| Reproduce a historical release | [Retained cutoff](CODEX_GATE.md#replaying-the-retained-cutoff) and [publication procedure](PUBLICATION.md) |

## Reproduce the historical RC1 combination

Use these exact Git objects. Retain the full Index history when checking evidence. The consumer can read the resulting data ZIP offline. The [application dependency file](https://github.com/software-commons/license-tools/blob/37fc0ac426e8713ab2a019aa8c43dd61afa7523c/docs/revisions.json) pins the interpreter and adapter. This page records the corresponding application revision to make replay possible without consulting a moving branch.

| Component | Revision |
| --- | --- |
| Organization contract and action checks | `352adb420c9ab828152de38b939b110aaab925ad` |
| Selected SCES policy | `71bd4a3e651253ede1e4506e4db6781043ff4837` |
| Historical SCES policy | `ab26f278422772f2d9e5d4dd016407d14372a710` |
| Commons Engine 1.2.0 | `952e8911911aaa45cebe2c49ef5007d22978e91f` |
| License Index adapter 1.0.0.dev6 | `6c8b962ff0a4b8f8f7bfa7f0138c6e8670fe2e55` |
| License Tools 1.0.0.dev6 | `37fc0ac426e8713ab2a019aa8c43dd61afa7523c` |
| Frozen source for the selected report | `95f35b16457f7a526da9a2d4df0488fc74ceeaa2` |

### Check the right object

| Input | Expected SHA-256 |
| --- | --- |
| Selected SCES report | `3ea279eda5b881c62fa635fb786fb3fd4c7f195c50b55e20d6d0f401366bbc20` |
| Canonical case set | `29713d0614625f126ec09ee019d4bdfbda5fe729ef70966bdede17c9a076f571` |
| Data ZIP as transferred | `bb1d94f4133273a15fcece2dcf265f8204a9feeda6eea1219daf2b204849da50` |
| Canonical document for the reader | `3a2bbd3dcac6b5b61944228c28f854a23e7b1be32787738f7064c67b73279818` |
| Portable application ZIP | `155d343e4043695d7b37820a5e4359391a320ba14a8a5590d56219f5fdee11b2` |

Obtain the expected identities through a trusted checkout. Verify the ZIP before use. Pass the canonical document digest to the reader. An unchanged license inventory can still have a new document digest when the package guides change. Never substitute a new digest merely to make verification pass.

After [installing the three wheels](https://github.com/software-commons/license-tools/blob/37fc0ac426e8713ab2a019aa8c43dd61afa7523c/README.md#install), run the following commands in the directory containing `knowledge.zip`. On Windows use the same commands in the active Python environment.

```sh
python -I -B -c "import hashlib, pathlib, sys; sys.exit(0 if hashlib.sha256(pathlib.Path('knowledge.zip').read_bytes()).hexdigest() == 'bb1d94f4133273a15fcece2dcf265f8204a9feeda6eea1219daf2b204849da50' else 'Unexpected data ZIP')"
python -I -B -m license_tools --dataset knowledge.zip --dataset-sha256 3a2bbd3dcac6b5b61944228c28f854a23e7b1be32787738f7064c67b73279818 interpret
```

Stop on a command failure. The descriptor should show `license-index`, `0.2.107-rc1`, 825 records and a null approval. The organization validator also checks the 28 common cases and 38,183 bindings. Validating an archive alone cannot establish that all material evidence is still current.

## Before adoption

Keep the source, policy, evidence report, data, interpreter, adapter, application and user inputs together for historical replay. When the selection, a premise, an interpretation rule or a tool changes, repeat the affected checks and retain the former identities.

For [protected integration](https://github.com/software-commons/license-index/pull/159), check the latest head and live test merge against the protected base. A PR head requires one parent. Recheck the complete comparison with the base after each update, including earlier merges. Use the [review procedure](CODEX_GATE.md) for the distinct admission and merge-group decisions. A local preflight, a development checksum or an isolated trial cannot grant either decision. Independent evidence acceptance and release authorization remain separate requirements.
