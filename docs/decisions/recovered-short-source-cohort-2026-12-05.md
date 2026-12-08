# Internal documentary decisions for five recovered source representations

Effective with this commit, the Index assigns the named active documentary identities to the exact source representations below. These rows supersede the earlier unselected source leads for the same five candidates in the high-overlap decision. Release selection still requires separate fresh research, independent challenge, complete source custody, and pinned SCES qualification. Each SHA-256 identifies the complete response.

| Entity | SPDX 3.29.0 identifier | Display name | Kind | Exact source SHA-256 | Source |
| --- | --- | --- | --- | --- | --- |
| `b93f45033b92592291e4776f7deb0e8c` | `Asterisk-exception` | Asterisk exception | `exception` | `sha256:5aa75598dfdba3f3378733ee8d9bbacc6474c239f7a70c897ab11f4331500d6f` | [source](https://raw.githubusercontent.com/asterisk/libss7/03e81bcd0d28ff25d4c77c78351ddadc82ff5c3f/ss7.c) |
| `e4b2cf7b56c752759ebbd5bd839c39d8` | `FBM` | Fuzzy Bitmap License | `license` | `sha256:21f6a45bc9ad6f41e99b52897680f503e3982845a1686721f2b516268414a429` | [source](https://raw.githubusercontent.com/ingowald/updated-xv/e38aadbcc5659052d6cbe35636eafc83975e7943/xvgifwr.c) |
| `59a9adbf3c6659208be9be5653f1a3dc` | `Brian-Gladman-2-Clause` | Brian Gladman 2-Clause License | `license` | `sha256:329cfb17fe46a779d4b927aec8e287a0fe99698098749b7b8b2bd27bab443c88` | [source](https://raw.githubusercontent.com/BrianGladman/aes/6c53847f1259d4dff0b240dba3916d9b766624c7/license.txt) |
| `1b1008f335555a639ba0574789aec2e4` | `OpenVision` | OpenVision License | `license` | `sha256:a2e2205469e6d3d0486c47f20dba96bb143f73be65250d8d7504cd02b4c5e179` | [source](https://raw.githubusercontent.com/krb5/krb5/13c770a0a3a63afda724495623286b04b0da7b12/NOTICE) |
| `fba8b084264051749931fb54189d5dbd` | `CMU-Mach-nodoc` | CMU    Mach - no notices-in-documentation variant | `license` | `sha256:b13f75a970bf146408d1e9c0ed9368aa6074c3182f19596af0362cd05445ebf9` | [source](https://raw.githubusercontent.com/krb5/krb5/983d5163722863a0dc0d46e3dfa1134940896ac4/NOTICE) |

The Asterisk exception is the explicit combined-work passage in the immutable libss7 source file. The FBM notice is the Michael Mauldin passage in the immutable xvgifwr.c project copy. These source files also contain code and other contextual statements; this decision is confined to each named passage.

Brian Gladman's own AES license file supplies the two-condition notice. Its copyright date differs from the frozen SPDX text artifact, so the Index correspondence does not assert exact text equivalence. The immutable krb5 1.8.6 NOTICE supplies the OpenVision passage, while the immutable krb5 1.9.5 NOTICE supplies the CMU Mach passage. These are separate historical source editions and their other notices do not define the named identities.

These exact-source decisions do not establish application to other works, current issuer guidance, cross-edition equivalence, compatibility, text reuse rights, legal effect, or public release authority. A candidate remains unresolved in a selected release until its own evidence and qualification gates pass.
