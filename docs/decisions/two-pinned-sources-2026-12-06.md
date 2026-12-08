# Two pinned source decisions — 2026-12-06

The Index selects two exact documentary references from retained SPDX 3.29.0 candidates. Original representations and frozen SPDX text artifacts were acquired twice with matching SHA-256 digests. Review receives bounded excerpts after complete-file integrity checks.

| Candidate | Entity | Classification | Exact source bound |
| --- | --- | --- | --- |
| b7b13f5a1cdf495b8da63eb59879550b OCCT-exception-1.0 | 55985d2726f44b69a4aa73f7d27ac6e2 | exception, active | [OCCT LGPL exception document](https://raw.githubusercontent.com/Open-Cascade-SAS/OCCT/4dbfdcc448c0b3e565488afcd626c84483172db9/OCCT_LGPL_EXCEPTION.txt) in complete file bytes [0, 663); complete file 663 bytes SHA-256 04580a884ea6cea294402649ff7b5cbb167d47462d1340a4ed33e550db10a81b. Frozen text/OCCT-exception-1.0.txt 663 bytes SHA-256 6814878c4f9e653cca06d533c034ebc14b050c479ac4e90694a96ca5f3ed619e. |
| d5728939f1e441cbab8390cd66c70f8b xkeyboard-config-Zinoviev | 983788327f0e44ea8084afdbdca917f0 | license, historical | [libxkbcommon preserved Zinoviev notice](https://raw.githubusercontent.com/xkbcommon/libxkbcommon/15b2b4e47a350712c0ebd120a100c95a7c17e04e/LICENSE) in complete file bytes [13221, 13906); complete file 13,906 bytes SHA-256 4cf64b6d0a0688c5469e86c30220ccc3c19412d83606fae96b37f6004891edff. Frozen text/xkeyboard-config-Zinoviev.txt 685 bytes SHA-256 7a1b77840b6a7299c539aee677d500b68e332fce28466a90a7c43b25037dab04. |

The OCCT exception source is an official project document at an exact commit. The complete source and frozen SPDX text have identical normalized words, with whitespace differences. It defines an exception to GNU LGPL 2.1 for the stated OCCT object-code situation. The active state is an internal Index designation for this specific exception representation, not a claim about current project-wide licensing, all OCCT versions, or an independent license grant.

The libxkbcommon LICENSE file preserves the attributed Anton Zinoviev notice at the cited byte range. The selected notice and frozen SPDX text have identical normalized words. This is a repository copy of a historical notice, not direct original-publisher custody or a claim that the notice governs the whole libxkbcommon project. The historical state is an internal Index designation.

The separate OCCT-PL candidate remains unresolved: the available March 2013 OCCT 6.6.0 repository license differs from the frozen April 2013 OCCT-PL text in multiple regions. The Index does not collapse those edition representations.

Admission requires fresh research, independent challenge, original-log receipt custody, canonical binding, and pinned SCES qualification. No source text reuse, compatibility, unrelated-work licensing, or public release is authorized.
