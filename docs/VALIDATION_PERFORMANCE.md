# Validation performance and equivalence

The December 2026 integrated census contains 840 resolved candidates and an active
selection of 2,019 qualified claims. These measurements use standard GitHub-hosted
runners on that tree. They compare the successful protected merge-group baseline
at `9a2862ca15dca30c9f86b15fdeb81a1370a6ee7a` with the successful PR #128
head run at `58c5c7ddce3a08a562c255e20d08d22ec553c7ac`. The runs are
[baseline Domain](https://github.com/software-commons/license-index/actions/runs/48181650599),
[baseline SCES](https://github.com/software-commons/license-index/actions/runs/48181651059),
[optimized Domain](https://github.com/software-commons/license-index/actions/runs/48223292631),
and [optimized SCES](https://github.com/software-commons/license-index/actions/runs/48223293147).

| Required job | Baseline | Optimized PR head |
| --- | ---: | ---: |
| Ubuntu tests, schema and scientific validation | 144m02s | 7m28s |
| Release staging and reproduction | 156m38s | 9m12s |
| Separate pinned SCES validation | 5m43s | 6m53s |
| Windows tests | 4m57s | 5m12s |
| macOS tests | 4m22s | 5m24s |

The optimized Domain workflow completed in 9m34s including the Registry aggregate.
Runner variability affects the small differences in the three unchanged jobs.
The Ubuntu scientific phase, including schema validation, took 5m51s in the
optimized run; its baseline scientific phase alone took 136m51s, after a separate
6m03s schema pass. The baseline staging job made a second 6m02s schema pass
and two candidate replicas each took about 150 minutes. Development and candidate
reproduction overlap in staging, so their individual times must not be added.

## Measured bottleneck and correction

The pinned SCES policy's history check reads every trusted `COMMIT:path` blob
through an individual `git show` process. The trusted predecessor has 20,998
SCES files, the integrated tree has 30,430, and the retained coverage history
crosses 21 distinct SCES trees. Repeated Git process startup dominated the
multi-hour Ubuntu and staging jobs. The policy and its digest remain unchanged.
The counts refer to the policy's four history prefixes; they exclude the
adoption and publication manifests. `tools/sces_batched_git.py` invokes that
exact pinned policy and supplies its
Git helper with one persistent `git cat-file --batch` reader for full-SHA blob
expressions. It returns the same bytes; missing objects and all other Git calls
use the original helper. A malformed or truncated batch response fails closed.

Ubuntu now runs domain schema validation against the result of its complete
scientific validation in the same process. Staging performs its own schema gate
against its complete qualified result. It qualifies once, then uses a fresh
catalog to collect the committed inputs again and independently creates and
compares two ZIPs and two release requests. Both collections recheck the
candidate commit and its exact input bytes. The separate SCES workflow and
its adopted policy remain required. Development packages are still built twice
and the extracted package is validated offline.

## Acceptance and rejection evidence

An independent fixture comparison obtained the same pinned-policy decisions
before and after batching for a qualified selection, an unresolved reference,
and an invalid historical timestamp. Tests compare exact batch and ordinary Git
blob bytes and reject missing and malformed expressions. Release staging tests
compare both replicas with the standalone build and reject changed committed
inputs and a failed schema gate before writing either ZIP. A full local branch
suite passed 350 tests, and the successful PR head ran 352 Ubuntu tests plus
Windows and macOS suites. Its independent SCES and required Registry checks
passed. A separate Codex technical rereview found no concrete blocking change
to these gates; the protected App and merge-group reviews remain separate.

The large-integration and comprehensive qualification time objectives are met
on the measured tree. The routine PR objective of under five minutes is still
unmet: the separately pinned SCES reusable workflow took 6m53s on this run.
Changing its organization-owned workflow or policy requires a separate governed
review. The Index cannot omit that check or claim the routine target is met.
