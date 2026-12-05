# Prospective documentary decisions for thirteen exact source representations

This internal decision table assigns prospective Index identities to the exact source responses below, subject to separate source-bound research, independent review, custody audit, and pinned SCES qualification. Each SHA-256 bounds a complete captured response. A source page can contain other terms; review must confirm the exact named instrument boundary.

| Prospective entity | SPDX 3.29.0 identifier | Display name | Kind | Exact source SHA-256 | Source |
| --- | --- | --- | --- | --- | --- |
| `764c30920b13477f9876f54f34eb9d47` | `AMPAS` | Academy of Motion Picture Arts and Sciences BSD | `license` | `sha256:526fc066bb17041b369afe48edde730c5b6614831354f8884178448a86fee448` | [AMPAS](https://fedoraproject.org/wiki/Licensing/BSD) |
| `093d2a330eb747e98ca3837199c618e1` | `BUSL-1.1` | Business Source License 1.1 | `license` | `sha256:fb8b230e0dbc7825d68c90e657ca7195941264e15c135f6b1c5a045c5afddf57` | [BUSL-1.1](https://raw.githubusercontent.com/mariadb-corporation/MaxScale/24.02/licenses/LICENSE2106.TXT) |
| `a6cd063495324890826cce1683ef9fc7` | `EPICS` | EPICS Open License | `license` | `sha256:92db1d40df189764e3e3b096c72490d2b2ac183a6e93b3c1000449983529f8f2` | [EPICS](https://epics.anl.gov/license/open.php) |
| `4247a99272334555a51e05f1e2135962` | `Elastic-2.0` | Elastic License 2.0 | `license` | `sha256:48255018b41fc0e965b1115af7e6779bc218bb8a6747d561da800d5022622aa2` | [Elastic-2.0](https://raw.githubusercontent.com/elastic/elasticsearch/main/licenses/ELASTIC-LICENSE-2.0.txt) |
| `d158175525494457910fd47f35009eb2` | `KiCad-libraries-exception` | KiCad Libraries Exception | `exception` | `sha256:285b027a721577d0bc0198f36e948c6c282ddaa4b58fef8ed826749576eb0aef` | [KiCad-libraries-exception](https://raw.githubusercontent.com/KiCad/kicad-footprints/master/LICENSE.md) |
| `433868678f674ea0acfb7428501eb269` | `Knuth-CTAN` | Knuth CTAN License | `license` | `sha256:dcee9b1b5b85464a18e972b490fee0466949f5d5926c1f1352430d17466eeb18` | [Knuth-CTAN](https://ctan.org/license/knuth) |
| `c581ca09121a46ecb422623b01fc7387` | `Linux-OpenIB` | Linux Kernel Variant of OpenIB.org license | `license` | `sha256:469ff8c9903a36c906ad3fe2ce4c7ad95c7598b66a80a9103d7e27aaaed0e415` | [Linux-OpenIB](https://raw.githubusercontent.com/torvalds/linux/master/drivers/infiniband/core/sa.h) |
| `24ab648022dc4ce08c13bd11f7eceb12` | `OpenSSL` | OpenSSL License | `license` | `sha256:c32913b33252e71190af2066f08115c69bc9fddadf3bf29296e20c835389841c` | [OpenSSL](https://raw.githubusercontent.com/openssl/openssl/OpenSSL_1_1_1-stable/LICENSE) |
| `776a6840a9d64289bc4b401c9f312d5f` | `PolyForm-Noncommercial-1.0.0` | PolyForm Noncommercial License 1.0.0 | `license` | `sha256:c0ea4a896d2c8c394b29f9427589996db826cd501c512279ff0ed3ef48fabbe5` | [PolyForm-Noncommercial-1.0.0](https://raw.githubusercontent.com/polyformproject/polyform-licenses/1.0.0/PolyForm-Noncommercial-1.0.0.md) |
| `5a98a2ce19594e2e9e40c28b0ff5cb44` | `PolyForm-Small-Business-1.0.0` | PolyForm Small Business License 1.0.0 | `license` | `sha256:03eea824bff13316b767424b3e8f49538b46e52d897aecc87d6344343364aa56` | [PolyForm-Small-Business-1.0.0](https://raw.githubusercontent.com/polyformproject/polyform-licenses/1.0.0/PolyForm-Small-Business-1.0.0.md) |
| `ad72cdcd2a9e4d55b8b9c2374af6ae38` | `SGMLUG-PM` | SGMLUG Parser Materials License | `license` | `sha256:546b19e991d6ceb1e81829c5f3b219e26b5091712f085f7da60d01a59c4e63c7` | [SGMLUG-PM](https://raw.githubusercontent.com/gentoo/gentoo/7d999af4a47bf55e53e54713d98d145f935935c1/licenses/SGMLUG) |
| `7889779526ba49eaa8fa059f9bd861ca` | `SGP4` | SGP4 Permission Notice | `license` | `sha256:7cb66e5e70347b43cea7fa90cfc9b3fd64887979f1d3d776c72c92540822f827` | [SGP4](https://celestrak.org/publications/AIAA/2006-6753/faq.php) |
| `76e370b038324861a5e2fb3de450f030` | `Zimbra-1.3` | Zimbra Public License v1.3 | `license` | `sha256:632965abca6e6f5051ada246299b5bfbe8a73bed49f72ee11703ee0720cac0b1` | [Zimbra-1.3](https://web.archive.org/web/20100302225219/http://www.zimbra.com/license/zimbra-public-license-1-3.html) |

## Scope limits

BUSL-1.1 is observed in a MaxScale 21.06 file whose stated change date has passed; this table does not assert current BUSL terms for that work. OpenSSL is a historical 1.1.1-branch representation, and Zimbra-1.3 is an HTTPS archival capture. Linux-OpenIB is a notice in one kernel source file with a GPL alternative. AMPAS is observed on a Fedora wiki page, not from the original issuer. SGP4 is a permission notice whose source says no conventional license is associated with the code. KiCad-libraries-exception is bounded to the exception and must retain its CC BY-SA 4.0 base relation.

These records do not establish current issuer guidance, terms for other works, legal effect, text equivalence, compatibility, or permission to publish a public release. A candidate remains unresolved until its own claims pass independent review and qualification.
