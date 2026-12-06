# Three preserved source representations

2026-12-06. This decision prepares three unresolved SPDX 3.29.0 references for separate source research and independent review. The reference scope is the exact pinned representation in each row. Admission depends on passing the source receipt audit and pinned SCES eligibility; this decision alone is not qualification.

| SPDX identifier | Candidate | Proposed entity | Exact source | Frozen text |
| --- | --- | --- | --- | --- |
| BitTorrent-1.1 | b363737d71c04b7fa7703eaadfb570c0 | e1bcba55fae345e5a74b0fa56299e57c | [BitTorrent issuer page archived in 2009](https://web.archive.org/web/20090609222926id_/http://www.bittorrent.com/legal/bittorrent-open-source-license), SHA-256 1dd206e6d7fb11a5d46b27b3cd970ceac208f3295150d047d3c483d8f70c99fb | SHA-256 69217aa11fdf55964628adbb1cfddec81d70d81343047ba00a509b34b7678742 |
| mailprio | 7c3c015f8f024e42a6acbf797c884135 | 2917a51f592946958375ad1dd96ca188 | [Debian sendmail 8.18.1-6 contrib/mailprio](https://sources.debian.org/data/main/s/sendmail/8.18.1-6/contrib/mailprio), SHA-256 a33be82f91fd48420fccdc932d5afa3423b28b9c90a9102813c17c4028486fc1 | SHA-256 d043a14b0f0584889194a46371243ca47ab9ccdcef0e719579939cb78f85da33 |
| SchemeReport | 3d2ede28543f4dcfbe85a99178af97c1 | 668de42f039f4d65bdc9437f42d23c19 | [Scheme standards corrected R6RS report page](https://standards.scheme.org/corrected-r6rs/r6rs-Z-H-1.html), SHA-256 c1fb20a8332b5895a4df07820b45e782130b14e048d4e3cb6519a30c6339dfd2 | SHA-256 625cb81833e80ddfd408112546f001a21ad85a23879ce30427e76cd40da25cf2 |

The source and the frozen text for each row were reacquired byte-for-byte. The initial FSF revision source could not enter the fixed-source connector because its URL uses a query string; the unqualified first review remains in retained custody. The replacement BitTorrent witness is a byte-stable 2009 capture of the original issuer page. Its main heading identifies v1.1 and the page includes Exhibit A; a v1.0 notice also appears within the historical page, so the exact edition and exhibit relationship require independent review. Other editions and current issuer terms remain distinct.

The Debian file is a complete 1996 shell archive. Its embedded mailprio source and README each carry Tony Sanders's notice. The frozen text corresponds to that notice, including the optional request to receive changes. This association does not assign the notice to other sendmail components.

The Scheme page identifies the Revised6 Report and includes the two-sentence permission for copying and adapting that report. The frozen text corresponds to the passage. The proposed historical reference concerns this report edition and does not license Scheme implementations or other reports.

Each proposed entity has historical Index state. That lifecycle designation does not claim current issuer recommendation. These are documentary identity and frozen identifier associations, with no conclusion about an unrelated work, text republication permission, compatibility, or public release.
