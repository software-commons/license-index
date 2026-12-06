# Three pinned legacy edition decisions — 2026-12-06

The Index selects three exact historical documentary references from retained SPDX 3.29.0 candidates. Complete commit-pinned or archived source files and frozen SPDX text artifacts were reacquired twice with matching SHA-256 values. Review receives bounded excerpts after complete-file integrity checks.

| Candidate | Entity | Classification | Exact source bound |
| --- | --- | --- | --- |
| 9c6eb4dc800c4ff58635e05fb130424e freertos-exception-2.0 | 05c41597e478432bbcc6b90f846423c0 | exception, historical | [FreeRTOS V7.6.0 GPL exception copy](https://raw.githubusercontent.com/FreeRTOS/FreeRTOS/1718b630cad0071f10538f528ac17440ccc9e364/FreeRTOS/License/license.txt) in complete file bytes [495, 2297); complete file 20,688 bytes SHA-256 8e22a2878d1e2381f069831db695adb42880e0f0bb1bdd7837a5289882cb8131. Frozen text/freertos-exception-2.0.txt 1,687 bytes SHA-256 f8e6f210132c16bbb9eb4080473280134d418ae05f17bce1096bd3406aa6900e. |
| c701daad8326495e97e6edfad1e919d6 SGI-B-1.0 | db29fc91884d4bfe9d2e39c00f234837 | license, historical | [SGI Free Software License B v1.0 archived publisher document](https://web.archive.org/web/20130114073135id_/http://oss.sgi.com/projects/FreeB/SGIFreeSWLicB.1.0.html) in complete file bytes [0, 14404); complete file 14,404 bytes SHA-256 fd97581aeac972bba0a62443270054665be078d67fed0a3c4dcaeeb06c8497fb. Frozen text/SGI-B-1.0.txt 13,553 bytes SHA-256 fb7bdeebcec463ec8da4756f750b6544e382e0b011462325f852c705b87ee4ae. |
| d3aa1e7458e047a4821252be6e4e3659 LZMA-SDK-9.22 | 41350dd13acf4f3787fd1d7d74406652 | license, historical | [LZMA SDK 18.05 public domain notice copy](https://raw.githubusercontent.com/jljusten/LZMA-SDK/781863cdf592da3e97420f50de5dac056ad352a5/DOC/lzma-sdk.txt) in complete file bytes [1031, 1635); complete file 12,809 bytes SHA-256 82cf0c99d22ea0e7737fe27ccb06b6b1b4128dc1ad2cf0996e83b243ffa7f30e. Frozen text/LZMA-SDK-9.22.txt 582 bytes SHA-256 6e31b1f0c4ae78e10710525955b2356adec878c918e86d8ee796b2925223ab88. |

The FreeRTOS V7.6.0 publisher tag carries the historical GPL version 2 exception. Its selected exception has the same operative clauses as frozen SPDX text; the source writes "it's" where the frozen file writes "its" and uses different headings. This reference does not apply to later FreeRTOS versions or its present MIT licensing.

The SGI version 1.0 source is the raw archived publisher HTML, without Wayback replay chrome. Its markup and whitespace differ from the frozen plain text, while the version heading and substantive license clauses identify the same historical edition. The Index does not combine this edition with SGI-B-1.1 or SGI-B-2.0.

The LZMA SDK 18.05 documentation copy contains the same words as frozen LZMA-SDK-9.22 text in its selected LICENSE section, with different line endings. The SPDX identifier names versions 9.22 and beyond; this source supports only the exact 18.05 copy. The GitHub mirror does not establish current author custody or the terms for other versions or third-party components.

The historical lifecycle states are internal Index designations. Admission requires fresh research, independent challenge, original-log receipt custody, canonical binding, and pinned SCES qualification. No source text reuse, compatibility, unrelated-work licensing, or public release is authorized.
