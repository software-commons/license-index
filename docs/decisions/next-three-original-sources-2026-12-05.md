# Three exact original-source references — 2026-12-05

This internal decision assigns an **active documentary reference** to each row, subject to exact-claim research, fresh independent challenge, original-log custody, canonical binding, and pinned SCES qualification. Each full source was acquired twice with identical bytes. The frozen SPDX 3.29.0 text is a separate source.

| Candidate | New UUIDv4 entity | Pinned source | Source SHA-256 | Bounded decision |
| --- | --- | --- | --- | --- |
| `9ac7d1c4d668440aa98f1af068ce2cac` `fwlw` | `8b1f90e9abc54118afcfba58617d3fa6` | [CTAN fwlw README](https://ctan.math.illinois.edu/macros/latex/contrib/fwlw/README), 562 bytes | `a19c75e720f1c181f41b96220e97ec54128d2533fcf073111fab191b8b9e2905` | The package README gives Donald Arseneau's intact-notice permission and contains the frozen SPDX wording. This reference is to that documented package notice, without extending it to unrelated packages. |
| `fa95ac4b8edc4aebaa8d70b886feae45` `mpi-permissive` | `2cfced3d78744ed69479edf4e5786a67` | [Open MPI v4.1.0 `msgq_interface.h`](https://raw.githubusercontent.com/open-mpi/ompi/v4.1.0/ompi/debuggers/msgq_interface.h), 24,946 bytes | `8d3a8865767e8317b4c11e676d0a024b01e7046bfeee9280d5c08c9e8b2856ca` | The upstream tagged source contains the frozen Etnus notice in its debugger-interface header. The separate Open MPI copyright header and other file terms are outside this notice identity. The exact bytes also matched the retained Debian 4.1.0-10 source copy. |
| `ef78463ab8eb4aea9176c8f851af0d3c` `Ferguson-Twofish` | `fcee990eec4446079b90eb548047a29a` | [ZRTPCPP pinned `twofish.c`](https://raw.githubusercontent.com/wernerd/ZRTPCPP/6b3cd8e6783642292bad0c21e3e5e5ce45ff3e03/cryptcommon/twofish.c), 66,980 bytes | `5715ddd857b8f5ec4e3d8416f18af852d308473637b80619c06c9ee0494bf260` | The pinned downstream source reproduces Niels Ferguson's version 0.3 grant, including the full frozen SPDX passage. Review delivery uses exact byte range `[0,8300)` from the full-file hash, covering the copyright, grant, and neighboring disclaimer. The original upstream release and other implementations remain unverified. |

The Index's active state is an internal lifecycle designation. These bounded references do not establish another work's licensing, text redistribution rights, compatibility, legal effect, or public release authority. Candidate dispositions remain unresolved until their exact claims and crosswalks pass the adopted qualification workflow.

## Qualification outcome

The two complete-source references, `fwlw` and `mpi-permissive`, passed the exact research and fresh independent review runs, original-log receipt audit, and pinned SCES checks. Their claims and canonical entities are recorded in this branch.

`Ferguson-Twofish` remains unresolved. The fixed-source acquisition delivered an excerpt with the full-file hash because the 66,980-byte source exceeded its complete-response limit. The repository receipt auditor requires retained complete source bytes for this acquisition mode, so the excerpt-only claim cannot pass the adopted custody gate. The failed three-candidate packet and both original execution logs are preserved in the local qualification archive. No Ferguson claim or entity from that packet is installed here.
