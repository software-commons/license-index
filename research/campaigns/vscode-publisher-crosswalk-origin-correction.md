# Visual Studio Code publisher crosswalk origin correction

Date: 2026-12-06. The first source proposal used archived response URLs as the origin values of the desktop and Server publisher crosswalks, while their discovery-origin digests bound the retained live Microsoft publisher routes. The Index's frozen-provenance validator rejected those two mismatched crosswalks.

Revision 2 uses https://code.visualstudio.com/license for the desktop candidate and https://code.visualstudio.com/license/server for the separate Server candidate as the exact retained crosswalk origins. Their publisher-representation revisions remain the SHA-256 digests of the complete dated archive captures documented in [the original source decision](../../docs/decisions/vscode-products-two-source-reference-2026-12-06.md). The claim statements distinguish the original routes from the archived responses. Both revisions received new research and separate fresh independent review. The two revision-1 claims are retained with superseded dispositions.

These historical documentary associations do not establish the terms for a particular build, platform, installation or later date, nor an independent text reuse right or public release authority.
