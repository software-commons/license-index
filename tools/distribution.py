"""Validate development inputs and build deterministic offline artifacts."""

from __future__ import annotations

from functools import cache, partial
from hashlib import sha256
from io import BytesIO
from pathlib import Path
import re
from tempfile import TemporaryDirectory
from urllib.request import Request, build_opener
from zipfile import ZIP_STORED, ZipFile, ZipInfo

from .atomic_file import write_license
from .coverage_context import COVERAGE, SNAPSHOTS, validate_coverage_context
from .qualification import _blob_hash, _exact_file, _git, _git_blobs, _qualified_historical, _validate_policy, check_history, qualified, qualified_session
from .reconcile import RELEASE, open_pinned_get
from .records import (
    COVERAGE_VERSION, COVERAGE_VERSIONS, DATA_COMMIT, DIMENSION_STATES, HEX_256, LEGACY_COVERAGE_VERSION,
    LGPL_V3_IDS, LGPL_V3_SUPPLEMENT, VERSION, Catalog, DataError,
    NoRedirects, checked_bytes, decode, encode, is_removed, local_path, read, require,
)

DATA_DIRECTORIES = ("sces", "registry", "research", "legal-texts", "licensing")
DISCOVERY_EXPORT = "catalog.json"
SCES_PUBLICATION = "sces/publication.json"
COVERAGE_SCES_SECTIONS = ("sces/records/claim", "sces/records/disposition", "sces/records/verification")
RECORDED_EVIDENCE_COUNTS = ("recorded_claim_revisions", "recorded_independently_reviewed_claims",
                            "recorded_invalidated_claim_revisions")
SOURCES = "research/sources"
SPDX_SOURCE = re.compile(
    rf"{SOURCES}/spdx-[0-9]+\.[0-9]+\.[0-9]+(?:-[0-9a-f]{{40}}|-sha256-[0-9a-f]{{64}})?\.json"
)
PACKAGED_TEXTS = "legal-texts/manifest.json"
PROFILES = "research/campaigns/profiles.json"
QUALIFICATION_SCOPE = "development-discovery"
LICENSING_CATALOGS = (
    "licensing/attributes/v1.json",
    "licensing/attribute-bindings/v1.json",
    "licensing/clauses/v1.json",
)
CC_REVISION = "91780e140892982eb3e0d530591ccbbca0d4690d"
CC_PUBLISHER_TREE = f"https://raw.githubusercontent.com/creativecommons/cc-legal-tools-data/{CC_REVISION}"
CC_RIGHTS = f"{CC_PUBLISHER_TREE}/README.md"
CC_RIGHTS_SHA256 = "76eac782e1d4ea9bdcd0b88686f315fe42076b70af238a44114e87f024fe096f"
CC_LEGAL_TEXTS = {
    "CC-BY-4.0": ("licenses/by/4.0/legalcode.txt", "9ba9550ad48438d0836ddab3da480b3b69ffa0aac7b7878b5a0039e7ab429411"),
    "CC-BY-NC-4.0": ("licenses/by-nc/4.0/legalcode.txt",
                     "41003d4a74749c0220e33dd415042164b5a1093ed401f36277234f772d22d3d0"),
    "CC-BY-NC-ND-4.0": ("licenses/by-nc-nd/4.0/legalcode.txt",
                        "38762e3777f4ec00a6f769062a7c3f704fb78ce08303ecff88558da4c49cf9ea"),
    "CC-BY-NC-SA-4.0": ("licenses/by-nc-sa/4.0/legalcode.txt",
                        "e66c269d4819aaab34b49ef5220c4ddab6756f21bb5180761a4eb8561f2b7bbd"),
    "CC-BY-ND-4.0": ("licenses/by-nd/4.0/legalcode.txt",
                     "9cc97638cf0185884ac800144b6246c7772f94ff2cc70686afa9574aaea4fa2b"),
    "CC-BY-SA-4.0": ("licenses/by-sa/4.0/legalcode.txt",
                     "28a9529c7d0bb4dc51f4bf5c116a3d16ef247a052f7591466768ddf563fd1cf5"),
    "CC0-1.0": ("publicdomain/zero/1.0/legalcode.txt", "a2010f343487d3f7618affe54f789f5487602331c0a8d03f49e9a7c547cf0499"),
}
CC_LEGACY_EDITIONS = {"CC-BY-4.0", "CC0-1.0"}
CC_LEGACY_RIGHTS = {"https://creativecommons.org/policies/", "https://creativecommons.org/policies/#cc-licensing-statement"}
POLYFORM_REVISION = "a2316cfa35d3947fdc5af4bcc1f321662bfd79d8"
POLYFORM_PUBLISHER_TREE = f"https://raw.githubusercontent.com/polyformproject/polyform-licenses/{POLYFORM_REVISION}"
POLYFORM_RIGHTS = f"{POLYFORM_PUBLISHER_TREE}/LICENSE.md"
POLYFORM_RIGHTS_SHA256 = "d04a8527e90a7f7fe36083fa1fd25db16b0e43c2244f4f6880f7a2c5d18c631e"
POLYFORM_LEGAL_TEXTS = {
    "PolyForm-Noncommercial-1.0.0": "c0ea4a896d2c8c394b29f9427589996db826cd501c512279ff0ed3ef48fabbe5",
    "PolyForm-Small-Business-1.0.0": "03eea824bff13316b767424b3e8f49538b46e52d897aecc87d6344343364aa56",
}
GNU_LICENSE_FTP = "https://ftp.gnu.org/pub/gnu/Licenses"
GNU_LICENSE_WEB = "https://www.gnu.org/licenses"
GNU_LEGAL_TEXTS = {
    "AGPL-3.0": (f"{GNU_LICENSE_FTP}/agpl-3.0.txt",
                 "0d96a4ff68ad6d4b6f1f30f713b18d5184912ba8dd389f86aa7710db079abcb0"),
    "GFDL-1.1": (f"{GNU_LICENSE_FTP}/fdl-1.1.txt",
                 "1040f0fffcf5a73398512aaa3f7cf89b7e4bb8feb13c661ad71184e015c7fcb6"),
    "GFDL-1.2": (f"{GNU_LICENSE_FTP}/fdl-1.2.txt",
                 "2652c22ba086f92e55ae4a9f9c890ad4766ffd7814a73d318e22a597edf857a4"),
    "GFDL-1.3": (f"{GNU_LICENSE_FTP}/fdl-1.3.txt",
                 "110535522396708cea37c72a802c5e7e81391139f5f7985631c93ef242b206a4"),
    "GPL-1.0": (f"{GNU_LICENSE_FTP}/gpl-1.0.txt",
                "49c007bafb5ad6dd9f9d4dae4d3ac0461975498150c05d684c551f0914ab486c"),
    "GPL-2.0": (f"{GNU_LICENSE_WEB}/gpl-2.0.txt",
                "edaef632cbb643e4e7a221717a6c441a4c1a7c918e6e4d56debc3d8739b233f6"),
    "GPL-3.0": (f"{GNU_LICENSE_WEB}/gpl-3.0.txt",
                "3972dc9744f6499f0f9b2dbf76696f2ae7ad8af9b23dde66d6af86c9dfb36986"),
    "LGPL-2.0": (f"{GNU_LICENSE_FTP}/lgpl-2.0.txt",
                 "cc535c21133c895b56b374c8a1dc1eb948d99003ed2b47372069456b62f42b24"),
    "LGPL-2.1": (f"{GNU_LICENSE_FTP}/lgpl-2.1.txt",
                 "20e50fe7aae3e56378ebf0417d9de904f55a0e61e4df315333e632a4d3555d95"),
    "LGPL-3.0": (f"{GNU_LICENSE_FTP}/lgpl-3.0.txt",
                 "e3a994d82e644b03a792a930f574002658412f62407f5fee083f2555c5f23118"),
}
GNU_VERSION_SUFFIXES = ("only", "or-later")
GFDL_SUFFIXES = (*GNU_VERSION_SUFFIXES, "invariants-only", "invariants-or-later",
                 "no-invariants-only", "no-invariants-or-later")
APACHE_REVISION = "01b1be9fbc5cd93b6794f5653a58b9b863807f84"
GCC_REVISION = "04696df09633baf97cdbbdd6e9929b9d472161d3"
PLAINTEXT_PUBLISHER_TEXTS = {
    "OLDAP-2.2": ("https://git.openldap.org/openldap/openldap/-/raw/470b0c18ec67621c85881b2733057fecf4a1acc3/LICENSE",
                   "96622374c76b2395985c6ad34eceb454838e1136e3cd9b17c4cf21e64b025dcc"),
    "OLDAP-2.2.1": ("https://git.openldap.org/openldap/openldap/-/raw/4bc786f34b50aa301be6f5600f58a980070f481e/LICENSE",
                   "a14dd75afc8da54d55a57b96ff312fcd0c6b768ad30753eb2e375aa76fb436e8"),
    "OLDAP-2.2.2": ("https://git.openldap.org/openldap/openldap/-/raw/df2cc1e21eb7c160695f5b7cffd6296c151ba188/LICENSE",
                   "490ba323c52ec8212e4ef8fd1ab2b4152ee52b2a1c0f2cc7189e8792e085873f"),
    "OLDAP-2.3": ("https://git.openldap.org/openldap/openldap/-/raw/d32cf54a32d581ab475d23c810b0a7fbaf8d63c3/LICENSE",
                   "0e16df660c5b5611d19de271016d74a9d139350f17a8ca1a2ff8216fbefdb206"),
    "OLDAP-2.4": ("https://git.openldap.org/openldap/openldap/-/raw/cd1284c4a91a8a380d904eee68d1583f989ed386/LICENSE",
                   "c8a4734c89fce651f37011c1bb042e167ce9d14f19cc17b1dcf95be1603127b6"),
    "OLDAP-2.5": ("https://git.openldap.org/openldap/openldap/-/raw/6852b9d90022e8593c98205413380536b1b5a7cf/LICENSE",
                   "2fd8fa2d5899df92273228c5ea27b78cd1f94e92d53485f7670b7b0a258129b3"),
    "OLDAP-2.6": ("https://git.openldap.org/openldap/openldap/-/raw/1cae062821881f41b73012ba816434897abf4205/LICENSE",
                   "4eb0933caf2a7b558f378b77c11b924aa1c52feaf3f777c74941223753c138fe"),
    "OLDAP-2.7": ("https://git.openldap.org/openldap/openldap/-/raw/47c2415c1df81556eeb39be6cad458ef87c534a2/LICENSE",
                   "84508133efdc8d3c8894fd93cb3d51046a7c78134be3879ef4fbb4c740317953"),
    "OLDAP-2.8": ("https://git.openldap.org/openldap/openldap/-/raw/22fe35c6b4098e3ad166469f9574c79832c42952/LICENSE",
                   "310fe25c858a9515fc8c8d7d1f24a67c9496f84a91e0a0e41ea9975b1371e569"),
    **{f"{edition}-{variant}": pins for edition, pins in GNU_LEGAL_TEXTS.items()
       for variant in (GFDL_SUFFIXES if edition.startswith("GFDL-") else GNU_VERSION_SUFFIXES)},
    "Apache-2.0": (
        f"https://raw.githubusercontent.com/apache/www-site/{APACHE_REVISION}/content/licenses/LICENSE-2.0.txt",
        "cfc7749b96f63bd31c3c42b5c471bf756814053e847c10f3eb003417bc523d30",
    ),
    "EPL-1.0": ("https://www.eclipse.org/org/documents/epl-1.0/EPL-1.0.txt",
                "04132df1d27e9f0062df1503f88af2cc4ce4e7c75d0fe6eea5eda636bb2920bb"),
    "EPL-2.0": ("https://www.eclipse.org/org/documents/epl-2.0/EPL-2.0.txt",
                "0becf16567beb77fa252b7664631dd177c8f9a1889e48995b45379c7130e5303"),
    "GCC-exception-3.1": (f"https://raw.githubusercontent.com/gcc-mirror/gcc/{GCC_REVISION}/COPYING.RUNTIME",
                          "9d6b43ce4d8de0c878bf16b54d8e7a10d9bd42b75178153e3af6a815bdc90f74"),
    "LPPL-1.0": (
        "https://www.latex-project.org/lppl/lppl-1-0.txt",
        "00bbedeceb3ac41b4eed14a89229c7ccb37c3efbb7f269467de3473be3173d47",
    ),
    "LPPL-1.1": (
        "https://www.latex-project.org/lppl/lppl-1-1.txt",
        "82b8d8ae7e4f104cd74208782d2a3b51ebcd99bdc4edac9e150ba5d9a6186f93",
    ),
    "LPPL-1.2": (
        "https://www.latex-project.org/lppl/lppl-1-2.txt",
        "62046a75f3ff47f8917e1cf690090b1ea020714937dce4247e715ed83a7f0aa8",
    ),
    "LPPL-1.3a": (
        "https://www.latex-project.org/lppl/lppl-1-3a.txt",
        "06403f8c2fd53f994c4a424a8eaa65175062afc96422671f60374f4baf16091a",
    ),
    "LPPL-1.3c": (
        "https://www.latex-project.org/lppl/lppl-1-3c.txt",
        "c1ae6e179a6d28bbd5c483fbacc744acc75e922d598281dc3390aab26126e163",
    ),
}
PLAINTEXT_REVISIONS = {
    "Apache-2.0": APACHE_REVISION,
    "GCC-exception-3.1": GCC_REVISION,
    "OLDAP-2.2": "470b0c18ec67621c85881b2733057fecf4a1acc3",
    "OLDAP-2.2.1": "4bc786f34b50aa301be6f5600f58a980070f481e",
    "OLDAP-2.2.2": "df2cc1e21eb7c160695f5b7cffd6296c151ba188",
    "OLDAP-2.3": "d32cf54a32d581ab475d23c810b0a7fbaf8d63c3",
    "OLDAP-2.4": "cd1284c4a91a8a380d904eee68d1583f989ed386",
    "OLDAP-2.5": "6852b9d90022e8593c98205413380536b1b5a7cf",
    "OLDAP-2.6": "1cae062821881f41b73012ba816434897abf4205",
    "OLDAP-2.7": "47c2415c1df81556eeb39be6cad458ef87c534a2",
    "OLDAP-2.8": "22fe35c6b4098e3ad166469f9574c79832c42952",
}
PLAINTEXT_RIGHTS_REFERENCES = {
    "OLDAP-2.2": "https://raw.githubusercontent.com/openldap/openldap/470b0c18ec67621c85881b2733057fecf4a1acc3/LICENSE",
    "OLDAP-2.2.1": "https://raw.githubusercontent.com/openldap/openldap/4bc786f34b50aa301be6f5600f58a980070f481e/LICENSE",
    "OLDAP-2.2.2": "https://raw.githubusercontent.com/openldap/openldap/df2cc1e21eb7c160695f5b7cffd6296c151ba188/LICENSE",
    "OLDAP-2.3": "https://raw.githubusercontent.com/openldap/openldap/d32cf54a32d581ab475d23c810b0a7fbaf8d63c3/LICENSE",
    "OLDAP-2.4": "https://raw.githubusercontent.com/openldap/openldap/cd1284c4a91a8a380d904eee68d1583f989ed386/LICENSE",
    "OLDAP-2.5": "https://raw.githubusercontent.com/openldap/openldap/6852b9d90022e8593c98205413380536b1b5a7cf/LICENSE",
    "OLDAP-2.6": "https://raw.githubusercontent.com/openldap/openldap/1cae062821881f41b73012ba816434897abf4205/LICENSE",
    "OLDAP-2.7": "https://raw.githubusercontent.com/openldap/openldap/47c2415c1df81556eeb39be6cad458ef87c534a2/LICENSE",
    "OLDAP-2.8": "https://raw.githubusercontent.com/openldap/openldap/22fe35c6b4098e3ad166469f9574c79832c42952/LICENSE",
    **{f"GPL-2.0-{variant}": f"{GNU_LICENSE_WEB}/old-licenses/gpl-2.0.en.html" for variant in GNU_VERSION_SUFFIXES},
    **{f"GPL-3.0-{variant}": f"{GNU_LICENSE_WEB}/gpl-3.0.en.html" for variant in GNU_VERSION_SUFFIXES},
    "Apache-2.0": "https://www.apache.org/foundation/license-faq.html#mod-license",
    "GCC-exception-3.1": f"https://github.com/gcc-mirror/gcc/blob/{GCC_REVISION}/COPYING.RUNTIME#L5-L8",
}
PUBLISHER_TEXT_REPRESENTATIONS = {
    **dict.fromkeys(POLYFORM_LEGAL_TEXTS, "publisher source Markdown"),
    **dict.fromkeys(LGPL_V3_IDS, "publisher plain text supplement"),
    "GCC-exception-3.1": "publisher release plain text",
}
# A version election can differ even where the publisher text bytes are shared.
GNU_APPLICATION_SHA256 = {
    "AGPL-3.0-only": "a622710b2c6f5e32a06c847aa1981ce2f4672a45a68301a60f3f3e0a5a0f8d13",
    "AGPL-3.0-or-later": "4eaadf3ce2656c6de585d4437241c395458b6d11cc2d630ec005f9a0eff6608b",
    "GFDL-1.1-invariants-only": "c5f25585e0c390c25d7be9355a1af52e387931ebce4579433b0007ad1d688d26",
    "GFDL-1.1-invariants-or-later": "e583bfd5a076cde0a2fba53d1609091ef1b116d4f77275cf052deb6b85711cae",
    "GFDL-1.1-no-invariants-only": "84a25013dd51d1e789159a0edf36c31e92089fa244873f09ae7a872e3f6dff7b",
    "GFDL-1.1-no-invariants-or-later": "60c3f3b5e475cf5b9e57864f1daa147fdc52274262638c69db0a495c11b91f33",
    "GFDL-1.1-only": "8287bf8c0063186242aec20a10a188577b13f240b54d48ca019b4ba36b3685c9",
    "GFDL-1.1-or-later": "cbe3c88f2f05a1594f4e79c6e94560a5b072fd895933c927e05b229edbc2dee0",
    "GFDL-1.2-invariants-only": "afc5f2e77d338b626368ebd077f13ad8ae49d41769fa8d7a89bb7a6724f46845",
    "GFDL-1.2-invariants-or-later": "ed51e1dd92ab41283a2f226d11f6f7cb75da739bc3430021a3dffa89652099ff",
    "GFDL-1.2-no-invariants-only": "414cd2510d0c4b75381c3a7ea7841e38135c694deef8b3d738d2a246fbcd725d",
    "GFDL-1.2-no-invariants-or-later": "381cc88c6865af36938a87d25382cec61607bbe2e82c88380f562747929ed17b",
    "GFDL-1.2-only": "dd9a92eb59253ea66726a6bf75d1305deb919f00e4c21b879a7ea750ed8d7164",
    "GFDL-1.2-or-later": "d475790910b5dcb3f747681ea103757d3615fc4cd2f73efca0d2903426a6a858",
    "GFDL-1.3-invariants-only": "eb0a864cabb2f1f5d9d7b7b1fd33043ac8d5497aa27980933bd5779a33fd27e0",
    "GFDL-1.3-invariants-or-later": "86a30dbc676d60cc259ac449f18b3cc563e51dc2571c0f71deb7131259f79415",
    "GFDL-1.3-no-invariants-only": "f6e208e0e8044b0ce9e085425f949e3a9c0faa44ba13453e5a0467cea6147211",
    "GFDL-1.3-no-invariants-or-later": "7313fa74b7735039822208d6a8f90221beee952dca4c02e10f5be8c1c6e4e8c7",
    "GFDL-1.3-only": "0098cbc559b7b10c754192c920ee9f9d8148181909957a85d056925f7ef650f4",
    "GFDL-1.3-or-later": "45fb1b69f06c1b9f24f502fd6e6e5f1a4af73ca638d6b339946d2baa052adf95",
    "GPL-1.0-only": "ed06bc5a06a287c8f56e93ee0b7df9f6cb71230dcb90b7472c46c44aaf859226",
    "GPL-1.0-or-later": "a263a0945a785e42ffcbad87de5b9c71645c56e4b438048aae91f97acb060b98",
    "GPL-2.0-only": "70cbf5dff312b2af4df9b6cf34781f8b4c3f1df78ec9f2c6856d620b445aa123",
    "GPL-2.0-or-later": "2c9928d8cc3ce2389117af24b36f9bfe05fde9b5ddf04fa1cce001a61bd5c06e",
    "GPL-3.0-only": "8d245f516775644079119547037710d3e1040f94c811da7042e50d7c76909365",
    "GPL-3.0-or-later": "7fe192215109d413bb64380bf7dc395efd0790f56824b329842837450bccb0b9",
    "LGPL-2.0-only": "ba64a5773a2e98b15a3190cfa7dd899c853bc5b3c20bd9da6c13097bfc329d32",
    "LGPL-2.0-or-later": "f83982f228b9ca8eff8d761bfdf6300b2070725773caa2d2308e77825a76e919",
    "LGPL-2.1-only": "83c5f1154492188ffb9589a79e19123fd96421007f66da6773fb7b5b2d34607b",
    "LGPL-2.1-or-later": "f739bc888130dc2efc97315f1e501d6522ce928dbabbf04116eb536ae14a909f",
    "LGPL-3.0-only": "e498bd07d6a206d8708866d3a77cc654216e5f84f07f3badfd0422295f956bd2",
    "LGPL-3.0-or-later": "a8640e3a5d65c3d0862d19c2e4081f0aa6bec5aba0d3e401b0cef74b0ef3aeba",
}
GNU_ARCHIVED_APPLICATION_SHA256 = {
    "GPL-2.0-only": "629b5a82fa04c93a955aa8c2a38aabc29d45ca882c6031152d39da38deefb51d",
    "GPL-3.0-only": "629b5a82fa04c93a955aa8c2a38aabc29d45ca882c6031152d39da38deefb51d",
}
RIGHTS_DOCUMENTS = {CC_RIGHTS: "cc-rights-exact.md", POLYFORM_RIGHTS: "polyform-rights-exact.md"}
RIGHTS_BY_IDENTIFIER = {
    **dict.fromkeys(CC_LEGAL_TEXTS, CC_RIGHTS),
    **dict.fromkeys(POLYFORM_LEGAL_TEXTS, POLYFORM_RIGHTS),
}
RIGHTS_MAX_BYTES = 64 * 1024
BUNDLE_SUPPORT = {
    "docs/KNOWLEDGE.md", "knowledge/cases.json",
    "LICENSE", "README.md", "license-index", "license-index.cmd", COVERAGE,
    "docs/ADAPTIVE_LICENSING.md", "docs/CLI.md", "docs/CODEX_GATE.md", "docs/GOVERNANCE_REVIEW.md", "docs/MAINTENANCE.md",
    "docs/PROFILE_QUALIFICATION.md", "docs/PUBLICATION.md", "docs/RESEARCH_STATUS.md", "docs/SCOPE.md",
    "research/sources/predecessor-assessment.md", "schemas/domain/registry-v1.schema.json",
    "schemas/domain/licensing-snapshot-v1.schema.json",
    "schemas/domain/licensing-snapshot-manifest-v1.schema.json",
    "schemas/domain/generated-license-spec-v1.schema.json",
    "schemas/domain/generated-license-provenance-v1.schema.json",
    "schemas/domain/generated-license-review-v1.schema.json",
    "tools/__init__.py", "tools/coverage_context.py", "tools/distribution.py", "tools/index.py", "tools/atomic_file.py",
    "tools/qualification.py", "tools/reconcile.py", "tools/records.py", "tools/review_plan.py",
    "tools/sces_batched_git.py",
    "tools/run_isolated.py", "tools/schema_check.py", "tools/spdx_replay.py",
    "tools/licensing_framework.py", "tools/criteria.py", "tools/composition.py",
    "tools/clause_library.py", "tools/clause_records.py", "tools/knowledge.py",
    "tools/vocabulary.py", "tools/interpretation-v1.json", "tools/assessment.py", "tools/generated_schema.py",
    "tools/product.py", "tools/operations-v1.json", "tools/draft_comparison.py", "tools/terms.py", "tools/guidance.py",
    "licensing/attributes/v1.json", "licensing/attribute-bindings/v1.json",
    "licensing/clauses/v1.json",
}
# Files introduced with the adaptive engines have no counterpart in a
# pre-engine distribution. Preserve the previous producer's support member set
# when rebundling that validated legacy archive.
ADAPTIVE_BUNDLE_SUPPORT = set(LICENSING_CATALOGS) | {
    "docs/KNOWLEDGE.md", "knowledge/cases.json",
    "docs/ADAPTIVE_LICENSING.md",
    "schemas/domain/generated-license-spec-v1.schema.json",
    "schemas/domain/generated-license-provenance-v1.schema.json",
    "schemas/domain/generated-license-review-v1.schema.json",
    "schemas/domain/licensing-snapshot-v1.schema.json",
    "schemas/domain/licensing-snapshot-manifest-v1.schema.json",
    "tools/clause_library.py", "tools/clause_records.py",
    "tools/vocabulary.py", "tools/interpretation-v1.json", "tools/assessment.py", "tools/generated_schema.py", "tools/composition.py",
    "tools/product.py", "tools/operations-v1.json", "tools/draft_comparison.py", "tools/terms.py", "tools/guidance.py",
    "tools/knowledge.py", "tools/licensing_framework.py",
    "tools/criteria.py",
}
assert ADAPTIVE_BUNDLE_SUPPORT <= BUNDLE_SUPPORT

ARCHIVED_REPORT = "selection/qualification.json"
ARCHIVED_LICENSING_PROJECTION = (
    ARCHIVED_REPORT,
    "licensing/qualified-snapshot-v1.json",
    "licensing/selected-claims-v1.json",
    "licensing/qualified-entities-v1.json",
    "licensing/qualified-snapshot-manifest-v1.json",
)


def descriptor(value):
    require(isinstance(value["path"], str) and HEX_256.fullmatch(value["sha256"])
            and type(value["bytes"]) is int and value["bytes"] > 0, "invalid artifact descriptor")


def validate_source(catalog, source):
    require(DATA_COMMIT.fullmatch(source["data_commit"]) and DATA_COMMIT.fullmatch(source["xml_commit"]),
            "invalid SPDX source commit")
    for value in source["manifests"].values():
        descriptor(value)
    expected = source["population"]
    catalog_counts = catalog.coverage(schema_version=LEGACY_COVERAGE_VERSION)["catalog"]
    for field in ("licenses", "exceptions", "deprecated_licenses", "deprecated_exceptions"):
        require(expected[field] == catalog_counts[f"spdx_{field}"], f"SPDX population mismatch: {field}")
    for key in ("text", "template"):
        count = sum(key not in row["origin"]["artifacts"] for row in catalog.active_spdx)
        require(expected[f"missing_{key}"] == count, f"SPDX missing {key} count mismatch")
    for row in catalog.active_spdx:
        origin = row["origin"]
        require("detail" in origin["artifacts"], f"missing SPDX detail: {origin['identifier']}")
        for value in origin["artifacts"].values():
            descriptor(value)
        metadata = origin["metadata"]
        field = "licenseId" if origin["list_kind"] == "license" else "licenseExceptionId"
        require((metadata[field], metadata["name"], metadata["isDeprecatedLicenseId"]) ==
                (origin["identifier"], origin["name"], origin["deprecated"]),
                f"SPDX identity drift: {origin['identifier']}")

    # Exported discovery records retain artifact origins even after an identifier is removed
    # or its origin moves to history. These pins do not affect the current population.
    origin_pins = set()
    for row in catalog.candidates.values():
        origins = [row["origin"]]
        origins.extend(note.get("origin") for note in row.get("history", ()))
        for origin in origins:
            if isinstance(origin, dict) and origin.get("kind") == "spdx":
                origin_pins.add((origin["release"], origin["source"]))
    retained_paths = set()
    for release, commit in sorted(origin_pins - {(source.get("release"), source["data_commit"])}):
        require(RELEASE.fullmatch(release) and DATA_COMMIT.fullmatch(commit), "invalid retained SPDX source pin")
        for suffix in ("", f"-{commit}"):
            name = f"{SOURCES}/spdx-{release}{suffix}.json"
            prior = catalog._optional(name)
            if (prior.get("release"), prior.get("data_commit")) == (release, commit):
                retained_paths.add(name)
                break
        else:
            raise DataError(f"unregistered retained SPDX source pin: {release} at {commit}")
    return retained_paths


def read_rights_document(url, *, root=None):
    require(url in RIGHTS_DOCUMENTS, "unapproved publisher rights locator")
    if root is not None:
        path = local_path(root, RIGHTS_DOCUMENTS[url])
        require(path.is_file() and path.resolve() == path, f"missing or linked rights document: {path}")
        with path.open("rb") as body:
            data = body.read(RIGHTS_MAX_BYTES + 1)
    else:
        request = Request(url, headers={"User-Agent": "software-commons-license-index"}, method="GET")
        with open_pinned_get(build_opener(NoRedirects()), request, timeout=20) as body:
            require(body.status == 200 and body.geturl() == url, "unexpected publisher rights response")
            data = body.read(RIGHTS_MAX_BYTES + 1)
    require(0 < len(data) <= RIGHTS_MAX_BYTES, "publisher rights document has invalid size")
    return data


def validate_publisher_package(identifier, package, *, archived=False):
    """Check the exact edition and provenance, returning a rights-document pin when retained."""
    expected_url = RIGHTS_BY_IDENTIFIER.get(identifier)
    require(identifier in PLAINTEXT_PUBLISHER_TEXTS or expected_url is not None,
            f"no admitted publisher text binding for {identifier}")
    representation = PUBLISHER_TEXT_REPRESENTATIONS.get(identifier, "publisher plain text")
    require(package.get("representation") == representation,
            f"unexpected admitted publisher text representation for {identifier}")
    url, digest = package.get("rights"), package.get("rights_sha256")
    if identifier in PLAINTEXT_PUBLISHER_TEXTS:
        source, text_digest = PLAINTEXT_PUBLISHER_TEXTS[identifier]
        revision = PLAINTEXT_REVISIONS.get(identifier, "edition plus SHA-256")
        require(package.get("sha256") == text_digest,
                f"unexpected admitted publisher text digest for {identifier}")
        require(package.get("source") == source and package.get("revision") == revision,
                f"unapproved publisher text locator for {identifier}")
        require(url == PLAINTEXT_RIGHTS_REFERENCES.get(identifier, source),
                f"unapproved publisher rights locator for {identifier}")
        require(digest is None, f"invalid rights digest for {identifier}")
        if identifier in GNU_APPLICATION_SHA256 and package.get("install"):
            application = package.get("application")
            require(isinstance(application, str), f"missing publisher application guidance for {identifier}")
            measured = sha256(application.encode("utf-8")).hexdigest()
            require(measured == GNU_APPLICATION_SHA256[identifier]
                    or (archived and measured == GNU_ARCHIVED_APPLICATION_SHA256.get(identifier)),
                    f"unexpected publisher application guidance for {identifier}")
        return None

    if identifier in CC_LEGAL_TEXTS:
        publisher_path, text_digest = CC_LEGAL_TEXTS[identifier]
        require(package["sha256"] == text_digest, f"unexpected admitted publisher text digest for {identifier}")
        if archived and identifier in CC_LEGACY_EDITIONS and "rights_sha256" not in package:
            # Bind the exact legacy edition already in Git to the same publisher statement without rewriting it.
            require(url in CC_LEGACY_RIGHTS and package["source"] == f"https://creativecommons.org/{publisher_path}",
                    f"unverified archival publisher reference for {identifier}")
            url, digest = CC_RIGHTS, CC_RIGHTS_SHA256
        else:
            require(package["source"] == f"{CC_PUBLISHER_TREE}/docs/{publisher_path}" and package["revision"] == CC_REVISION,
                    f"unapproved publisher text locator for {identifier}")
            require(digest == CC_RIGHTS_SHA256, f"invalid rights digest for {identifier}")
    elif identifier in POLYFORM_LEGAL_TEXTS:
        require(package["sha256"] == POLYFORM_LEGAL_TEXTS[identifier],
                f"unexpected admitted publisher text digest for {identifier}")
        require(package["source"] == f"{POLYFORM_PUBLISHER_TREE}/{identifier}.md"
                and package.get("revision") == POLYFORM_REVISION,
                f"unapproved publisher text locator for {identifier}")
        require(digest == POLYFORM_RIGHTS_SHA256, f"invalid rights digest for {identifier}")
    require(url == expected_url, f"unapproved publisher rights locator for {identifier}")
    require(isinstance(digest, str) and HEX_256.fullmatch(digest), f"invalid rights digest for {identifier}")
    return url, digest


def _validate_text_rights(identifier, package, rights_reader, *, archived):
    proof = validate_publisher_package(identifier, package, archived=archived)
    if proof is not None and rights_reader is not None:
        url, digest = proof
        require(sha256(rights_reader(url)).hexdigest() == digest, f"publisher rights SHA-256 mismatch for {identifier}")


def validate_texts(catalog, read_bytes=None, *, rights_reader=None, archived=False):
    for identifier, package in catalog.packaged.items():
        row = catalog.spdx_exact(identifier)
        require(row is not None, f"missing exact SPDX text binding: {identifier}")
        origin = row["origin"]
        descriptor(package)
        path = local_path(catalog.root, package["path"])
        content = checked_bytes(path.read_bytes() if read_bytes is None else read_bytes(package["path"]), package)
        content.decode("utf-8")
        require(package["source"].startswith("https://") and package["rights"].startswith("https://"),
                f"missing publication provenance for {identifier}")
        _validate_text_rights(identifier, package, rights_reader, archived=archived)
        recipe = package.get("install")
        require(recipe in {None, "unchanged", LGPL_V3_SUPPLEMENT}, f"unexpected bundle treatment: {identifier}")
        if recipe:
            require(origin["list_kind"] == "license" and not origin["deprecated"]
                    and not is_removed(row) and package.get("application"),
                    f"invalid installation target: {identifier}")
            lgplv3 = identifier in LGPL_V3_IDS
            require((recipe == LGPL_V3_SUPPLEMENT) == lgplv3, f"incorrect GPLv3 companion requirement: {identifier}")
            if lgplv3:
                require(catalog.packaged.get("GPL-3.0-only", {}).get("install") == "unchanged",
                        "LGPLv3 installation requires the bundled unchanged GPLv3 text")


def validate_profiles(catalog):
    for identifier, profile in catalog.profiles.items():
        require(catalog.profile_subject(identifier) is not None,
                f"missing exact profile subject for {identifier}")
        require(profile["summary"] and profile["dimensions"] and profile["scenarios"],
                f"incomplete provisional profile for {identifier}")
        for value in profile["dimensions"].values():
            require(value["state"] in DIMENSION_STATES, f"invalid research state for {identifier}")
            require(value["sources"] or value["state"] in {"unresolved", "inapplicable"},
                    f"asserted dimension lacks an evidence locator for {identifier}")
        for value in profile["scenarios"]:
            require(value["sources"], f"scenario lacks an evidence locator for {identifier}")
        for value in [*profile["dimensions"].values(), *profile["scenarios"]]:
            require(value["text"], f"empty finding for {identifier}")
            for citation in value["sources"]:
                require(citation["url"].startswith("https://") and citation["locator"],
                        f"invalid evidence locator for {identifier}")


def _current_snapshot(catalog):
    current = _exact_file(catalog.root / COVERAGE)
    saved = decode(current)
    require(saved.get("schema_version") == COVERAGE_VERSION,
            f"current coverage must use schema {COVERAGE_VERSION}")
    name = saved["snapshot"]
    snapshot = local_path(catalog.root, name)
    require(name.startswith(f"{SNAPSHOTS}/") and snapshot.suffix == ".json"
            and snapshot.relative_to(catalog.root).as_posix() == name,
            "current coverage must name a JSON archive under registry/coverage/snapshots")
    require(_exact_file(snapshot) == current,
            "current coverage differs from its immutable snapshot")
    if saved["schema_version"] == "4.0.0":
        validate_coverage_context(catalog.root, saved)
    return saved


def _is_evidence_omitting_bundle(catalog, base, policy):
    root = catalog.root
    return (base is None and policy is None and (root / DISCOVERY_EXPORT).is_file()
            and not any((root / name).exists() or (root / name).is_symlink()
                        for name in (".git", ".github", "sces/adoption.json", "sces/records",
                                     SCES_PUBLICATION, "sces/releases", "registry/entities")))


def _has_active_selection(catalog):
    path = catalog.root / SCES_PUBLICATION
    return path.exists() or path.is_symlink()


# Frozen RC2 registry snapshot, independently of any digest in catalog.json.
_RC2_COVERAGE = "62c675aeb20383b8a7c14edadda1ff4c77a2c1cd933524fbef4d7610a6930b27"


# The extracted standalone adapter can share a directory with its inputs.
# Pin the reviewed edition even when the local and supplied paths coincide.
_RC2_SCHEMAS = {
    "schemas/domain/generated-license-provenance-v1.schema.json":
        "9bf2be642162bd12147c3d4ac1739bb3b6720a4edefe431d039ac597beae873d",
    "schemas/domain/generated-license-review-v1.schema.json":
        "7246c1e16c89df0d26121c97fa50848a2c39de1e16ca5adb916d099ee484f0d7",
    "schemas/domain/generated-license-spec-v1.schema.json":
        "01410a7d7653b86e787889d4c0233de7b297219f294032d22907740badb47391",
    "schemas/domain/licensing-snapshot-manifest-v1.schema.json":
        "6ad0c9be4ff601f50ae81b9d99286c5c8e0750e7678ddfaecc0fc7088a32df4c",
    "schemas/domain/licensing-snapshot-v1.schema.json":
        "1cc95c8c44f27186f8c844df077f93334950d852dc887fb6d7b25ee44508a75f",
    "schemas/domain/registry-v1.schema.json":
        "8f7d254b3ad8f02fc9932bdff6b557c804b1bcf66a8790dd8fb7fc09303092a7",
}
_RC2_CASES = "29713d0614625f126ec09ee019d4bdfbda5fe729ef70966bdede17c9a076f571"


def _check_rc2_cases(raw):
    """Bind the reviewed expectations independently of sibling attachment hashes."""
    from .qualification import _canonical

    require(isinstance(raw, bytes), "missing RC2 conformance cases")
    try:
        actual = sha256(_canonical(decode(raw))).hexdigest()
    except (ValueError, RecursionError) as exc:
        raise DataError("invalid RC2 conformance cases") from exc
    require(actual == _RC2_CASES, "RC2 conformance cases differ from the reviewed expectations")


def _check_rc2_support(members):
    from .records import SCHEMA_ROOT

    _check_rc2_cases(members.get("knowledge/cases.json"))
    require({name for name in members if name.startswith("schemas/")} == _RC2_SCHEMAS.keys(),
            "RC2 schema inventory differs from the reviewed edition")
    for name, expected in _RC2_SCHEMAS.items():
        raw = members[name]
        require(sha256(raw).hexdigest() == expected and raw == _exact_file(SCHEMA_ROOT / name),
                f"RC2 schema differs from the reviewed edition: {name}")


# Digest the complete launcher and tool set together so files from different
# producers cannot be mixed. Only the current producer's own fixed-width
# digest field is zeroed, after comparing it with this reader's trusted pin.
_RC2_PROGRAMS = "a3c3fdf9d6554329fe653b2fbd314e4fb9838163ee5f1396f4088b5c62e81ebb"
_PROGRAMS_0_2_71 = "f881db52a70526e53021051375c71309f8efddb2d11d4bb8dd089d69c18f036c"
_LAUNCHERS = {"license-index", "license-index.cmd"}


def _program_digest(members, *, normalize=False):
    inventory = {}
    for name, raw in members.items():
        if name not in _LAUNCHERS and not name.startswith("tools/"):
            continue
        if normalize and name == "tools/distribution.py":
            field = f'_RC2_PROGRAMS = "{_RC2_PROGRAMS}"'.encode()
            require(raw.count(field) == 1, "RC2 producer pin differs")
            raw = raw.replace(field, b'_RC2_PROGRAMS = "' + b"0" * 64 + b'"')
        inventory[name] = sha256(raw).hexdigest()
    return sha256(encode(inventory)).hexdigest()


def _check_rc2_programs(members):
    require(_program_digest(members, normalize=True) == _RC2_PROGRAMS,
            "RC2 development programs differ from the reviewed producer")


def _check_rc2_directory(root):
    """Check the extracted files even when the interpreter uses installed schemas."""
    directory = root / "schemas"
    require(directory.is_dir() and directory.resolve() == directory, "missing or linked RC2 schema directory")
    names = {path.relative_to(root).as_posix() for path in directory.rglob("*")
             if path.is_file() or path.is_symlink()}
    require(names == _RC2_SCHEMAS.keys(), "RC2 schema inventory differs from the reviewed edition")
    _check_rc2_support({name: _exact_file(local_path(root, name))
                        for name in names | {"knowledge/cases.json"}})
    _check_extracted_programs(root)


def _check_extracted_programs(root):
    # A data-only projection carries neither launcher nor bundled modules.
    programs = root / "tools"
    if not any((root / name).exists() or (root / name).is_symlink()
               for name in _LAUNCHERS | {"tools"}):
        return
    require(programs.is_dir() and programs.resolve() == programs, "missing or linked RC2 program directory")
    # The reviewed producer has a flat module set. Reject directories too,
    # including new packages that could be imported instead of a module.
    actual = {f"tools/{path.name}" for path in programs.iterdir()}
    expected = {name for name in BUNDLE_SUPPORT if name.startswith("tools/")}
    require(actual == expected, "RC2 program inventory differs from the reviewed producer")
    _check_rc2_programs({name: _exact_file(local_path(root, name)) for name in actual | _LAUNCHERS})


def _check_report_coverage(snapshot, report):
    from .qualification import _RC2_RELEASE

    if report["release"] != _RC2_RELEASE:
        return
    recorded = snapshot["assessment"]["qualification"]
    # Historical reviews include claims outside the active selection. Only
    # the selected inventory and the registered count agree one for one.
    reviewed = recorded.get("recorded_independently_reviewed_claims")
    require(type(reviewed) is int and len(report["verifications"]) // 2 <= reviewed
            and recorded.get("recorded_claim_revisions") == report["coverage"]["registered"]
            and recorded.get("selected_claims") == report["coverage"]["selected"]
            and sha256(encode(snapshot)).hexdigest() == _RC2_COVERAGE,
            "offline coverage differs from the pinned RC2 selection")


def _checked_discovery_bytes(catalog):
    raw = _exact_file(catalog.root / DISCOVERY_EXPORT)
    expected = discovery_export(catalog)
    # Preserve the exact catalog emitted by the earlier 0.2.71 and RC2 producers.
    if sha256(raw).hexdigest() in {
        "9d90f330a17aff5d03d8e6d8d84b405dce089a56042fa6e404b79cbddcb367f5",
        "35709cfcf36c3868bb5c96f4c4fb1c515fce1f90a3793601c5357f2b6fe8d63b",
    }:
        expected["software_version"] = "0.1.0.dev0"
    require(raw == encode(expected),
            "offline catalog export differs from the complete discovery data and coverage snapshot digest")
    return raw


def _apply_bundle_evidence(catalog, assessment, snapshot):
    _checked_discovery_bytes(catalog)
    recorded = snapshot["assessment"]["qualification"]
    counts = {key: recorded.get(key) for key in RECORDED_EVIDENCE_COUNTS}
    require(all(type(value) is int and value >= 0 for value in counts.values())
            and counts["recorded_independently_reviewed_claims"] + counts["recorded_invalidated_claim_revisions"]
            <= counts["recorded_claim_revisions"], "invalid recorded evidence counts in offline coverage")
    # Discovery-only commands can read these totals before loading claims.
    from .qualification import _RC2_REPORT
    path = catalog.root / ARCHIVED_REPORT
    rc2_report = path.exists() and sha256(_exact_file(path)).hexdigest() == _RC2_REPORT
    if rc2_report or snapshot.get("snapshot") == f"{SNAPSHOTS}/2026-12-26-rc2-controlled-revalidation.json":
        _check_rc2_directory(catalog.root)
        require(rc2_report and sha256(encode(snapshot)).hexdigest() == _RC2_COVERAGE,
                "offline coverage differs from the pinned RC2 selection")
    assessment["qualification"].update(counts)


def _bundle_recorded_selection(snapshot):
    assessment = snapshot["assessment"]
    qualification = assessment["qualification"]
    accepted = assessment["catalog"].get("accepted_entities")
    selected = qualification.get("selected_claims")
    status = qualification.get("status")
    require(type(accepted) is int and type(selected) is int
            and (status == "development" and accepted == selected == 0
                 or status == "qualified-selection" and 0 < accepted <= selected <= qualification["recorded_claim_revisions"]),
            "invalid recorded selection counts in offline coverage")
    return {"accepted_entities": accepted, "selected_claims": selected, "status": status}


def check_archive_selection(catalog, claims, entities, *, report=None):
    """Reconcile a distribution's licensing inventory with recorded coverage."""
    require(not (catalog.root / "sces/advisories").exists(),
            "a source checkout with SCES advisories cannot use an offline licensing projection")
    from .qualification import _RC2_RELEASE
    if report is not None and report["release"] == _RC2_RELEASE:
        _check_rc2_directory(catalog.root)
    if not any((catalog.root / name).exists() for name in (DISCOVERY_EXPORT, COVERAGE)):
        return  # Standalone licensing projection without a discovery ledger.
    saved = _current_snapshot(catalog)
    if report is not None:
        _check_report_coverage(saved, report)
    recorded = _bundle_recorded_selection(saved)
    require(recorded["status"] == "qualified-selection"
            and isinstance(claims, list) and len(claims) == recorded["selected_claims"],
            "offline selected claim count differs from recorded coverage")
    # qualified_export filters the registry to selected identity claims.
    require(len(entities) <= recorded["accepted_entities"],
            "offline qualified entities exceed recorded coverage")


def coverage_assessment(catalog, qualified_claims=(), *, base=None, policy=None):
    """Report recorded evidence separately from policy-validated active selection."""
    require(policy is not None or not _has_active_selection(catalog),
            "active SCES publication requires --policy with the pinned bundle")
    assessment = catalog.coverage(qualified_claims)
    if not qualified_claims and _is_evidence_omitting_bundle(catalog, base, policy):
        saved = _current_snapshot(catalog)
        _apply_bundle_evidence(catalog, assessment, saved)
        assessment["qualification"].update(
            recorded_evidence_basis="distribution-snapshot",
            selection_basis="unverified-distribution-snapshot",
            recorded_selection=_bundle_recorded_selection(saved),
        )
    return assessment


def validate_discovery(catalog, *, base=None, policy=None, spdx_archive=None, fetch_spdx_archive=False,
                       rights_reader=None):
    claims = qualified(catalog, policy, base=base)[1] if _has_active_selection(catalog) else ()
    return _validate_discovery(catalog, claims, base=base, policy=policy, spdx_archive=spdx_archive,
                               fetch_spdx_archive=fetch_spdx_archive, rights_reader=rights_reader)


def _validate_discovery(catalog, checked_claims, *, base=None, policy=None, spdx_archive=None,
                        fetch_spdx_archive=False, rights_reader=None):
    saved = _current_snapshot(catalog)
    source = read(local_path(catalog.root, saved["source_manifest"]))
    retained_sources = validate_source(catalog, source)
    validate_texts(catalog, rights_reader=rights_reader)
    validate_profiles(catalog)
    expected = catalog.coverage(checked_claims, schema_version=saved["schema_version"])
    if _is_evidence_omitting_bundle(catalog, base, policy):
        _apply_bundle_evidence(catalog, expected, saved)
        recorded = _bundle_recorded_selection(saved)
        expected["catalog"]["accepted_entities"] = recorded["accepted_entities"]
        expected["qualification"].update(selected_claims=recorded["selected_claims"], status=recorded["status"])
    require(encode(saved["assessment"]) == encode(expected),
            "discovery coverage snapshot differs from the live ledger")
    if spdx_archive is not None or fetch_spdx_archive:
        from .spdx_replay import replay, replay_download
        if spdx_archive is not None:
            replay(catalog, source, spdx_archive, base)
        else:
            replay_download(catalog, source, base)
    return saved, retained_sources


class _HistoricalCatalog(Catalog):
    """Replay current discovery logic over immutable JSON from one Git tree."""

    def __init__(self, root, rows, sces_rows):
        self._rows = rows
        self._historical_sces = sces_rows
        super().__init__(root)

    def _optional(self, relative):
        return self._rows.get(relative, {})

    def _sharded_rows(self, kind):
        prefix = f"registry/{kind}/"
        return ((name, row) for name, row in self._rows.items()
                if name.startswith(prefix) and name.endswith(".json"))

    def _sces_rows(self, kind):
        prefix = f"sces/records/{kind}/"
        return ((name, raw) for name, raw in self._historical_sces.items()
                if name.startswith(prefix) and name.endswith(".json") and "/" not in name[len(prefix):])


def _read_git_blobs(root, paths, cache):
    missing = sorted(set(paths.values()) - cache.keys())
    if missing:
        request = "".join(f"{oid}\n" for oid in missing).encode("ascii")
        with BytesIO(_git(root, "cat-file", "--batch", input_data=request)) as stream:
            for oid in missing:
                header = stream.readline().split()
                require(len(header) == 3 and header[:2] == [oid.encode("ascii"), b"blob"]
                        and header[2].isdigit(), f"missing or invalid historical Git blob: {oid}")
                payload = stream.read(int(header[2]))
                require(len(payload) == int(header[2]) and stream.read(1) == b"\n",
                        f"truncated historical Git blob: {oid}")
                cache[oid] = payload
            require(not stream.read(1), "unexpected data after historical Git blobs")
    return {path: cache[oid] for path, oid in paths.items()}


def _historical_spdx_base(root, base, commit, verified):
    ancestors = _git(root, "rev-list", "--topo-order", f"{commit}^@", f"^{base}").decode().splitlines()
    previous = next((ancestor for ancestor in ancestors if ancestor in verified), None)
    if previous is not None:
        return previous
    return _git(root, "merge-base", base, commit).decode().strip()


# The foundation's first snapshot was a draft until the header count was corrected.
_FOUNDATION_DRAFT_COMMITS = {
    "0401697e3e641a6611380d213c1ac67be6422d7c",
    "fc28454a9c689ca9583ce1c6d02ce5b4a4e15673",
}
_FOUNDATION_SNAPSHOT = f"{SNAPSHOTS}/2026-11-22-spdx-3.29.0.json"
_FOUNDATION_DRAFT_BLOB = "894aa11bc1193640994d8a840b0bed42fd635367"
_FOUNDATION_RECORDED_BLOB = "f4de218b0cdaf2c98e57da63cfc2b5302171f303"
# The first scope-aware checkpoint fixes the end of the legacy coverage formats.
_COVERAGE_V4_ADOPTION = "b9d2a140337d441730ece18a1c65aa8e213d661b"

# This original cutoff named a release absent from its own frozen Git tree.
_INVALIDATED_COVERAGE_RECORD = 'research/qualification/retained-pr127-integration-history-20261207/invalidated-bulk-source-73-0-2-70.json'
_INVALIDATED_MERGE_RECORD = 'research/qualification/retained-pr127-integration-history-20261207/invalidated-libpng-source-merge.json'
_INVALIDATED_MERGE_SHA256 = '3ebf75006a8dae2433fcc7d54d354073e3dcf7b25ef863dc7d2ad9753200ab11'
_INVALIDATED_COVERAGE = {'archive': 'research/qualification/retained-pr127-integration-history-20261207/snapshots/2026-12-06-bulk-source-73-0-2-70.json',
 'correction_blob': 'c588b8da846ddf45456ecaddb72cf8cc4a9b1ec4',
 'correction_commit': '8c93d43bd2d4de49a727663acc1614827f3288b0',
 'correction_snapshot': 'registry/coverage/snapshots/2026-12-06-bulk-protected-integration-0-2-70.json',
 'missing': ['sces/releases/bulk-source-73-0-2-70/claims.json',
             'sces/releases/bulk-source-73-0-2-70/qualification.json'],
 'origin': 'f0a743c6d0996791cd6f0dc820f844c87db88208',
 'release': 'bulk-source-73-0-2-70',
 'snapshot': 'registry/coverage/snapshots/2026-12-06-bulk-source-73-0-2-70.json',
 'snapshot_blob': 'd1bc82bba883f615b5e06a4b68d6f690178d350f',
 'snapshot_sha256': 'e918ca823ed553adfd705c3b2b799a6f4f77d13a5b822867fbb37486f817a68e',
 'status': 'invalidated-unqualified-cutoff',
 'version': 1}


def _incoming_snapshot_origins(root, base, head, tracked, prior):
    revisions = _git(root, "rev-list", "--topo-order", "--reverse", "--parents",
                     f"{base}..{head}").decode().splitlines()
    coverage_by_commit = {}
    prior_by_commit = {base: prior}
    origins = {}
    for revision in revisions:
        commit, *parents = revision.split()
        blobs = _git_blobs(root, commit, COVERAGE, SNAPSHOTS)
        if prior:
            current_prior = {name: blobs[name] for name in prior.keys() & blobs.keys()}
            prior_by_commit[commit] = current_prior
            if current_prior != prior:
                for parent in parents:
                    if parent not in prior_by_commit:
                        prior_by_commit[parent] = _git_blobs(root, parent, SNAPSHOTS)
                for name, oid in prior.items():
                    current = current_prior.get(name)
                    if current == oid:
                        continue
                    parent_blobs = {prior_by_commit[parent].get(name) for parent in parents} or {None}
                    # A side branch can retain its older parent state before inheriting the trusted bytes.
                    require(oid not in parent_blobs and current in parent_blobs,
                            f"{name}: prior coverage snapshot was modified or removed in incoming history at {commit}")
        present = blobs.keys() - prior.keys() - {COVERAGE}
        if (commit in _FOUNDATION_DRAFT_COMMITS
                and blobs.get(_FOUNDATION_SNAPSHOT) == _FOUNDATION_DRAFT_BLOB
                and tracked.get(_FOUNDATION_SNAPSHOT) == _FOUNDATION_RECORDED_BLOB):
            present.discard(_FOUNDATION_SNAPSHOT)
        inherited = set().union(*(coverage_by_commit.get(parent, ()) for parent in parents))
        removed = inherited - present
        require(not removed, f"{commit}: incoming coverage snapshots were removed: {', '.join(sorted(removed))}")
        for name in sorted(present):
            require(name in tracked, f"{name}: incoming coverage snapshot is missing at the candidate tip")
            require(blobs[name] == tracked[name], f"{name}: incoming snapshot bytes changed in history at {commit}")
        for name in sorted(present - inherited):
            require(name not in origins, f"{name}: incoming coverage snapshot has multiple original commits")
            require(blobs.get(COVERAGE) == tracked[name],
                    f"{name}: incoming snapshot was not the exact current ledger when recorded at {commit}")
            origins[name] = commit
        coverage_by_commit[commit] = present
    missing = tracked.keys() - prior.keys() - origins.keys()
    require(not missing, f"coverage snapshots lack an original recorded cutoff: {', '.join(sorted(missing))}")
    return origins


def _check_invalidated_coverage(root, name, commit, tracked, origins, cache):
    record = decode(_exact_file(root / _INVALIDATED_COVERAGE_RECORD))
    require(record == _INVALIDATED_COVERAGE and name == record["snapshot"] and commit == record["origin"],
            f"{name}: invalidated cutoff lacks its exact historical erratum")
    raw = _read_git_blobs(root, {name: tracked[name]}, cache)[name]
    require(tracked[name] == record["snapshot_blob"] and sha256(raw).hexdigest() == record["snapshot_sha256"],
            f"{name}: invalidated cutoff bytes differ from the frozen snapshot")
    require(_exact_file(root / record["archive"]) == raw,
            f"{name}: invalidated cutoff archive differs from the frozen snapshot")
    original = _git_blobs(root, commit, COVERAGE, name, SCES_PUBLICATION, *record["missing"])
    require(original.get(COVERAGE) == tracked[name] and original.get(name) == tracked[name]
            and SCES_PUBLICATION in original and not any(path in original for path in record["missing"]),
            f"{name}: original cutoff does not have the documented missing release files")
    publication = decode(_read_git_blobs(root, {SCES_PUBLICATION: original[SCES_PUBLICATION]}, cache)[SCES_PUBLICATION])
    require(publication["release"] == record["release"], f"{name}: original release reference differs")
    correction = record["correction_commit"]
    _git(root, "merge-base", "--is-ancestor", commit, correction)
    require(origins.get(record["correction_snapshot"]) == correction
            and _git_blobs(root, correction, record["correction_snapshot"]).get(record["correction_snapshot"])
            == record["correction_blob"]
            and set(_git_blobs(root, correction, *record["missing"])) == set(record["missing"]),
            f"{name}: corrected qualified cutoff is missing")


def _replay_historical_claims(root, baseline, commit, policy, cache, *, active=True, recorded=False, withdrawal=False):
    key = ("historical-qualification", baseline, commit, active, recorded, withdrawal)
    if key in cache:
        return cache[key]
    algorithm = _git(root, "rev-parse", "--show-object-format").decode("ascii").strip()
    object_store = Path(_git(root, "rev-parse", "--path-format=absolute", "--git-path", "objects")
                        .decode("utf-8").strip()).resolve(strict=True)
    alternate = object_store.as_posix()
    require(object_store.is_dir() and "\n" not in alternate and "\r" not in alternate,
            "invalid historical Git object store")
    retained = ("licensing",) if not active and (recorded or withdrawal) else ()
    inventory = _git_blobs(root, commit, "sces", "registry/candidates", "registry/entities", *retained)
    blobs = _read_git_blobs(root, inventory, cache)

    # The pinned validator sees a private, data-only checkout with the exact original HEAD.
    with TemporaryDirectory(prefix="license-index-history-") as directory:
        view = Path(directory).resolve()
        _git(view, "init", "--quiet", "--template=", f"--object-format={algorithm}")
        info = view / ".git/objects/info"
        (info / "alternates").write_bytes(f"{alternate}\n".encode("utf-8"))
        (view / ".git/HEAD").write_bytes(f"{commit}\n".encode("ascii"))
        for name, raw in blobs.items():
            path = local_path(view, name)
            require(path.relative_to(view).as_posix() == name and _blob_hash(raw, algorithm) == inventory[name],
                    f"{commit}: invalid historical SCES data blob: {name}")
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open("xb") as stream:
                stream.write(raw)
        if not active and not recorded and not withdrawal:
            # A development source may add provisional identities, but it may not
            # rewrite any trusted canonical identity or claim a coverage cutoff.
            prior = _git_blobs(root, baseline, "registry/entities")
            current = _git_blobs(root, commit, "registry/entities")
            require(all(current.get(name) == oid for name, oid in prior.items()),
                    f"{commit}: advised development withdrawal changed trusted canonical bytes")
            require(not (view / "sces/publication.json").exists(),
                    f"{commit}: advised development withdrawal retained a publication")
            timestamp = _git(root, "show", "-s", "--format=%ct", commit).decode("ascii").strip()
            require(timestamp.isdecimal(), f"{commit}: invalid historical Git commit time")
            _validate_policy(view, policy, baseline, historical_timestamp=int(timestamp))
            cache[key] = ()
            return ()
        if withdrawal:
            require(_git_blobs(root, commit, "registry/entities") ==
                    _git_blobs(root, baseline, "registry/entities"),
                    f"{commit}: withdrawal must retain exact trusted canonical entity bytes")
        report, claims = _qualified_historical(Catalog(view), policy, base=baseline, commit=commit)
        if active:
            require(report and claims, f"{commit}: historical SCES release transition was not qualified")
        else:
            require(report is None and not claims, f"{commit}: inactive historical SCES state has a publication")
        cache[key] = claims
        return claims


# Both proposed editions are children of the protected 0.2.71 selection.
# SCES forbids adding an unadopted sibling to the protected release inventory.
# Keep the first candidate in Git and replay both at their own commit times.
_PROPOSAL_BASE = "654fbf12327d39c0380b8696a60a60b5d41539a5"
_PROPOSAL_FIRST = "cf2cad8cfe21b9ff182a0cdb89753b3092c153df"
_PROPOSAL_SOURCE = "39ede20c12c5fc0c1ea915471788493593bf990f"
_PROPOSAL_SECOND = "2c799de14a0f19098ea72118cd0a7e56c116f852"


def _proposal_replay_base(base, fork, revision, parents, qualified, baseline, inventories):
    """Resolve the recorded sibling proposals only inside their original incoming range."""
    if revision != _PROPOSAL_SECOND:
        return baseline
    require(base == fork == _PROPOSAL_BASE and parents == [_PROPOSAL_SOURCE]
            and baseline == _PROPOSAL_FIRST and qualified == [fork, _PROPOSAL_FIRST],
            "unexpected candidate replay lineage")
    inherited = inventories[fork]
    require(SCES_PUBLICATION in inherited and inventories[_PROPOSAL_SOURCE] == inventories[baseline],
            "unexpected candidate source release state")
    for candidate, suffix in ((baseline, "rc1"), (revision, "rc2")):
        state = inventories[candidate]
        prefix = f"sces/releases/adaptive-license-index-0-2-107-{suffix}/"
        expected = {prefix + name for name in ("claims-0001.json", "claims-0002.json", "qualification.json")}
        require(state.keys() == inherited.keys() | expected
                and state[SCES_PUBLICATION] != inherited[SCES_PUBLICATION]
                and all(state[path] == oid for path, oid in inherited.items() if path != SCES_PUBLICATION),
                "candidate replay must preserve the complete protected release inventory")
    return fork


def _checked_historical_claims(root, base, commit, policy, cache):
    require(policy is not None, "historical SCES selection requires --policy with the pinned bundle")
    # The protected base may advance after this snapshot was recorded on a side
    # branch. Only the shared ancestor is a trusted baseline for that branch.
    forks = _git(root, "merge-base", "--all", base, commit).decode("ascii").splitlines()
    require(len(forks) == 1, f"{commit}: historical SCES branch needs one shared protected baseline")
    fork = forks[0]
    _git(root, "merge-base", "--is-ancestor", fork, commit)
    revisions = _git(root, "rev-list", "--topo-order", "--reverse", "--parents",
                     f"{fork}..{commit}").decode("ascii").splitlines()
    require(revisions, f"{commit}: historical SCES selection is not incoming")
    # Incoming snapshots often share a long history. Reuse only the regular-file
    # inventory for an exact Git commit within this validation invocation.
    # Recompute each fork, parent comparison and replay plan independently.
    release_trees = cache.setdefault(("release-inventories", root.resolve()), {})
    if fork not in release_trees:
        release_trees[fork] = _git_blobs(root, fork, "sces/releases", SCES_PUBLICATION)
    qualified = [fork]
    claims = None
    pending_correction = None

    def publication_lineage(blobs, *, invalidated_current=False):
        publication = decode(_read_git_blobs(root, {SCES_PUBLICATION: blobs[SCES_PUBLICATION]}, cache)[SCES_PUBLICATION])
        release = publication["release"]
        lineage = []
        while release:
            require(release not in lineage, "cyclic historical SCES release predecessor")
            lineage.append(release)
            path = f"sces/releases/{release}/qualification.json"
            if path not in blobs:
                require(invalidated_current and len(lineage) == 1,
                        f"{revision}: {path}: historical SCES predecessor report missing")
                prior = publication.get("previous_report")
            else:
                report = decode(_read_git_blobs(root, {path: blobs[path]}, cache)[path])
                prior = report.get("previous_report")
            if prior is None:
                break
            match = re.fullmatch(r"sces/releases/([a-z0-9-]+)/qualification\.json", prior["path"])
            require(match is not None, f"{path}: invalid historical SCES predecessor path")
            release = match[1]
        return publication, lineage

    for entry in revisions:
        revision, *parents = entry.split()
        if revision not in release_trees:
            release_trees[revision] = _git_blobs(root, revision, "sces/releases", SCES_PUBLICATION)
        current = release_trees[revision]
        parent_trees = []
        for parent in parents:
            if parent not in release_trees:
                release_trees[parent] = _git_blobs(root, parent, "sces/releases", SCES_PUBLICATION)
            parent_trees.append(release_trees[parent])
        # A merge must be checked against every parent whose release state it
        # changes. Matching one parent cannot excuse a withdrawal from another.
        changed_parents = [parent for parent, previous in zip(parents, parent_trees)
                           if current != previous]
        changed = bool(changed_parents)
        correcting_merge = pending_correction is not None and revision == pending_correction["qualification_commit"]
        if not changed and revision != commit and not correcting_merge:
            continue
        if revision == "0ed7fcb140b28f94f0ecbca94108b6260d0e45bd":
            raw = _exact_file(root / _INVALIDATED_MERGE_RECORD)
            require(sha256(raw).hexdigest() == _INVALIDATED_MERGE_SHA256,
                    f"{revision}: invalidated integration merge erratum changed")
            record = decode(raw)
            require(record["status"] == "invalidated-integration-merge" and record["version"] == 1
                    and record["origin"] == revision and record["parents"] == parents
                    and _git(root, "rev-parse", f"{parents[0]}^{{tree}}").decode("ascii").strip()
                    == record["precursor_tree"]
                    and _git(root, "rev-parse", f"{revision}^{{tree}}").decode("ascii").strip() == record["origin_tree"]
                    and current.get(SCES_PUBLICATION) == record["publication_blob"]
                    and _git(root, "rev-parse", f"{revision}:sces/releases").decode("ascii").strip()
                    == record["release_tree"] and current != parent_trees[0] and current == parent_trees[1],
                    f"{revision}: invalidated integration merge differs from the frozen erratum")
            correction = record["correction_commit"]
            successor = record["qualification_commit"]
            require(_git(root, "show", "-s", "--format=%P", correction).decode("ascii").split() == [revision]
                    and _git(root, "rev-parse", f"{correction}^{{tree}}").decode("ascii").strip()
                    == record["correction_tree"]
                    and _git(root, "diff", "--name-only", "--no-renames", revision, correction).decode("utf-8").splitlines()
                    == [record["source_paths"][1]]
                    and _git(root, "show", "-s", "--format=%P", successor).decode("ascii").split() == [correction]
                    and _git(root, "rev-parse", f"{successor}^{{tree}}").decode("ascii").strip()
                    == record["qualification_tree"],
                    f"{revision}: historical source correction is not its exact successor")
            for point, expected in ((revision, record["origin_source_blobs"]),
                                    (parents[0], record["origin_source_blobs"]),
                                    (correction, record["correction_source_blobs"])):
                require([_git_blobs(root, point, path).get(path) for path in record["source_paths"]] == expected,
                        f"{point}: historical libpng source bytes differ")
            sources = [_read_git_blobs(root, {path: oid}, cache)[path]
                       for path, oid in zip(record["source_paths"], record["origin_source_blobs"])]
            first, second = (decode(source) for source in sources)
            def identity(source):
                return tuple(source[field] for field in ("publisher", "title", "release", "locator"))

            require(first["id"] != second["id"] and identity(first) == identity(second),
                    f"{revision}: documented duplicate SCES source identity is absent")
            corrected = _read_git_blobs(root, {record["source_paths"][1]: record["correction_source_blobs"][1]}, cache)
            require(identity(first) != identity(decode(corrected[record["source_paths"][1]])),
                    f"{correction}: libpng source identity was not corrected")
            snapshots = set(_git_blobs(root, revision, SNAPSHOTS))
            inherited = set().union(*(set(_git_blobs(root, parent, SNAPSHOTS)) for parent in parents))
            inherited_publication = decode(_read_git_blobs(root, {SCES_PUBLICATION: current[SCES_PUBLICATION]}, cache)[SCES_PUBLICATION])
            require(snapshots <= inherited and snapshots == set(_git_blobs(root, correction, SNAPSHOTS))
                    and inherited_publication["source_commit"] == record["inherited_release_source"]
                    and _git(root, "rev-parse", f"{record['inherited_release_source']}:registry/entities")
                    .decode("ascii").strip() == record["inherited_source_entities_tree"]
                    and _git(root, "rev-parse", f"{correction}:registry/entities").decode("ascii").strip()
                    == record["correction_entities_tree"]
                    and record["inherited_source_entities_tree"] != record["correction_entities_tree"],
                    f"{revision}: invalidated merge or source correction claimed a qualified cutoff")
            _git(root, "merge-base", "--is-ancestor", successor, commit)
            pending_correction = record
            continue
        if revision == _INVALIDATED_COVERAGE["origin"]:
            record = decode(_exact_file(root / _INVALIDATED_COVERAGE_RECORD))
            require(record == _INVALIDATED_COVERAGE
                    and _git_blobs(root, revision, record["snapshot"]).get(record["snapshot"])
                    == record["snapshot_blob"]
                    and SCES_PUBLICATION in current
                    and not any(path in current for path in record["missing"]),
                    f"{revision}: invalidated SCES transition differs from the frozen erratum")
            original = _read_git_blobs(root, {SCES_PUBLICATION: current[SCES_PUBLICATION]}, cache)
            require(decode(original[SCES_PUBLICATION])["release"] == record["release"],
                    f"{revision}: invalidated SCES release reference differs")
            _git(root, "merge-base", "--is-ancestor", record["correction_commit"], commit)
            # This commit recorded a cutoff before its named release files existed.
            # Its exact successor must still replay and qualify the release below.
            continue
        inactive = "sces/publication.json" not in current
        replayed = None
        if correcting_merge:
            record = pending_correction
            require(parents == [record["correction_commit"]]
                    and current.get(SCES_PUBLICATION) == record["qualification_publication_blob"]
                    and _git(root, "rev-parse", f"{revision}:sces/releases").decode("ascii").strip()
                    == record["qualification_release_tree"]
                    and _git(root, "rev-parse", f"{revision}:registry/entities").decode("ascii").strip()
                    == record["correction_entities_tree"]
                    and _git_blobs(root, revision, record["qualification_snapshot"]).get(record["qualification_snapshot"])
                    == record["qualification_snapshot_blob"]
                    and record["qualification_snapshot"] not in _git_blobs(root, parents[0], SNAPSHOTS)
                    and decode(_read_git_blobs(root, {SCES_PUBLICATION: current[SCES_PUBLICATION]}, cache)[SCES_PUBLICATION])
                    ["source_commit"] == record["correction_commit"],
                    f"{revision}: corrected merge's first source-consistent release differs")
            relevant_parents = pending_correction["parents"]
            pending_correction = None
        else:
            relevant_parents = parents
        if inactive:
            replay_parents = (relevant_parents if correcting_merge else changed_parents) or parents[:1]
        elif len(relevant_parents) == 1:
            replay_parents = relevant_parents
        else:
            # SCES has one previous_report chain. Qualify the full merged tree
            # against its selected predecessor, and authenticate every other
            # parent's retained release in that same chain. An inactive merge
            # above instead checks withdrawal from each active parent.
            matching = [parent for parent in relevant_parents if release_trees[parent] == current]
            selected = decode(_read_git_blobs(root, {SCES_PUBLICATION: current[SCES_PUBLICATION]}, cache)
                              [SCES_PUBLICATION])
            selected_report = f"sces/releases/{selected['release']}/qualification.json"
            if matching and not correcting_merge and revision != commit and selected_report not in current:
                # The retained 0.2.70 cutoff was explicitly invalidated: its
                # release files never existed. A merge inheriting that exact
                # publication introduces no new selection or coverage cutoff.
                record = _INVALIDATED_COVERAGE
                require(selected["release"] == record["release"]
                        and current[SCES_PUBLICATION] == _git_blobs(root, record["origin"], SCES_PUBLICATION)
                        [SCES_PUBLICATION]
                        and not any(path in current for path in record["missing"]),
                        f"{revision}: undocumented missing SCES release report")
                _git(root, "merge-base", "--is-ancestor", record["correction_commit"], commit)
                _, lineage = publication_lineage(current, invalidated_current=True)
                for parent in relevant_parents:
                    state = release_trees[parent]
                    require(all(current.get(path) == oid for path, oid in state.items()
                                if path.startswith("sces/releases/")),
                            f"{revision}: merged SCES history dropped a parent's release bytes")
                    if SCES_PUBLICATION in state and state[SCES_PUBLICATION] != current[SCES_PUBLICATION]:
                        prior = decode(_read_git_blobs(root, {SCES_PUBLICATION: state[SCES_PUBLICATION]}, cache)
                                       [SCES_PUBLICATION])
                        require(prior["release"] in lineage,
                                f"{revision}: invalidated selection did not retain its active predecessor")
                continue
            publication, lineage = publication_lineage(current)
            parent_publications = {}
            for parent in relevant_parents:
                state = release_trees[parent]
                require(all(current.get(path) == oid for path, oid in state.items()
                            if path.startswith("sces/releases/")),
                        f"{revision}: merged SCES history dropped a parent's release bytes")
                if SCES_PUBLICATION in state:
                    selected = decode(_read_git_blobs(root, {SCES_PUBLICATION: state[SCES_PUBLICATION]}, cache)
                                      [SCES_PUBLICATION])
                    parent_publications[parent] = selected
                    require(selected["release"] in lineage,
                            f"{revision}: a parent's active release is outside the selected SCES chain")
            if matching:
                # The merge retained an already qualified selection. Incoming
                # provisional entities are not part of its frozen source and
                # must wait for a later recorded release to be qualified.
                if not correcting_merge and revision != commit:
                    continue
                replay_parents = matching[:1]
            else:
                predecessor = publication.get("previous_report", {}).get("path")
                replay_parents = [parent for parent, selected in parent_publications.items()
                                  if predecessor == f"sces/releases/{selected['release']}/qualification.json"]
                if predecessor is None:
                    inactive_parents = [parent for parent in relevant_parents
                                        if parent not in parent_publications]
                    require(inactive_parents and all(release_trees[parent] == release_trees[inactive_parents[0]]
                                                     for parent in inactive_parents),
                            f"{revision}: merged initial SCES release has conflicting inactive parents")
                    replay_parents = inactive_parents[:1]
                require(len(replay_parents) == 1,
                        f"{revision}: merged active SCES release has no unique qualified predecessor")
        for parent in replay_parents:
            ancestors = [trusted for trusted in reversed(qualified)
                         if trusted in _git(root, "merge-base", "--all", trusted, parent).decode("ascii").splitlines()]
            require(ancestors, f"{revision}: no qualified historical SCES predecessor")
            baseline = ancestors[0]
            if baseline not in release_trees:
                release_trees[baseline] = _git_blobs(root, baseline, "sces/releases", SCES_PUBLICATION)
            if release_trees[baseline] != release_trees[parent]:
                # The exact invalidated 0.2.70 selection had no release files.
                # Its report was first recorded at this retained correction;
                # qualify that report from the last valid predecessor instead.
                record = _INVALIDATED_COVERAGE
                require(revision == "1ea2ad6d0ee877ef596088e054065327a9d9cf68"
                        and parent == "2180869bb2b2ab98ba0ecd50fa2b57b966c1e650"
                        and release_trees[parent].get(SCES_PUBLICATION) ==
                        _git_blobs(root, record["origin"], SCES_PUBLICATION)[SCES_PUBLICATION]
                        and all(path not in release_trees[parent] and path in current
                                for path in record["missing"])
                        and current.get(SCES_PUBLICATION) == release_trees[parent][SCES_PUBLICATION]
                        and SCES_PUBLICATION in release_trees[baseline],
                        f"{revision}: parent release state lacks a qualified historical baseline")
                frozen = decode(_read_git_blobs(
                    root, {SCES_PUBLICATION: release_trees[baseline][SCES_PUBLICATION]}, cache)[SCES_PUBLICATION])
                selected = decode(_read_git_blobs(
                    root, {SCES_PUBLICATION: current[SCES_PUBLICATION]}, cache)[SCES_PUBLICATION])
                require(selected["release"] == record["release"]
                        and selected.get("previous_report", {}).get("path") ==
                        f"sces/releases/{frozen['release']}/qualification.json",
                        f"{revision}: corrected 0.2.70 release lacks its qualified predecessor")
            baseline = _proposal_replay_base(base, fork, revision, parents, qualified, baseline, release_trees)
            parent_claims = _replay_historical_claims(
                root, baseline, revision, policy, cache,
                active=not inactive, recorded=inactive and revision == commit,
                withdrawal=inactive and SCES_PUBLICATION in release_trees[parent])
            require(replayed is None or replayed == parent_claims,
                    f"{revision}: historical SCES merge parents disagree on qualified claims")
            replayed = parent_claims
        claims = replayed
        if changed or correcting_merge:
            qualified.append(revision)
    require(pending_correction is None, f"{commit}: invalidated integration merge was not corrected")
    require(claims is not None, f"{commit}: historical SCES selection was not replayed")
    return claims


def validate_incoming_snapshots(root, base, *, rights_reader=None, replay_spdx=None, policy=None):
    head = _git(root, "rev-parse", "--verify", "HEAD").decode().strip()
    prior = _git_blobs(root, base, SNAPSHOTS)
    _git(root, "merge-base", "--is-ancestor", base, head)
    legacy_origins = None
    if COVERAGE_VERSION == "4.0.0":
        _git(root, "merge-base", "--is-ancestor", _COVERAGE_V4_ADOPTION, head)
        legacy_origins = set(_git(root, "rev-list", _COVERAGE_V4_ADOPTION).decode("ascii").splitlines())
    tracked = _git_blobs(root, head, COVERAGE, SNAPSHOTS)
    current_oid = tracked.pop(COVERAGE, None)
    algorithm = _git(root, "rev-parse", "--show-object-format").decode().strip()
    current = _exact_file(root / COVERAGE)
    require(_blob_hash(current, algorithm) == current_oid, "current coverage differs from the committed ledger")
    selected = decode(current)["snapshot"]
    require(tracked.get(selected) == current_oid, "current coverage does not name an exact committed archive")
    worktree = {path.relative_to(root).as_posix() for path in (root / SNAPSHOTS).rglob("*.json")}
    require(worktree == tracked.keys(), "coverage snapshots must be committed JSON files")
    snapshots = _incoming_snapshot_origins(root, base, head, tracked, prior)
    if not snapshots:
        return
    tracked_sources = _git_blobs(root, head, SOURCES)
    for name in snapshots:
        require(_blob_hash(_exact_file(root / name), algorithm) == tracked[name],
                f"{name}: incoming coverage differs from the committed snapshot")

    cache = {}
    verified = set()
    for name, commit in snapshots.items():
        archived = decode(_read_git_blobs(root, {name: tracked[name]}, cache)[name])
        require(archived["snapshot"] == name, f"{name}: invalid snapshot self-reference")
        version = archived.get("schema_version")
        require(version in COVERAGE_VERSIONS, f"{name}: unsupported coverage schema")
        if version == "4.0.0":
            validate_coverage_context(root, archived, origin=commit)
        elif legacy_origins is not None:
            require(commit in legacy_origins, f"{name}: legacy coverage snapshot was recorded after v4 adoption")
        source = archived["source_manifest"]
        inputs = _git_blobs(root, commit, SOURCES, "registry/candidates", "registry/entities", PACKAGED_TEXTS,
                            PROFILES, SCES_PUBLICATION)
        require(isinstance(source, str) and source.startswith(f"{SOURCES}/") and source in inputs,
                f"{name}: source manifest missing from historical Git tree {commit}")
        require(tracked_sources.get(source) == inputs[source],
                f"{name}: historical source manifest was dropped or changed at the candidate tip")
        data = _read_git_blobs(root, {path: oid for path, oid in inputs.items()
                                     if path != SCES_PUBLICATION and (path == source or SPDX_SOURCE.fullmatch(path)
                                         or not path.startswith(f"{SOURCES}/"))}, cache)
        rows = {path: decode(payload) for path, payload in data.items()}
        sces_rows = {}
        if version != LEGACY_COVERAGE_VERSION:
            evidence = _git_blobs(root, commit, *COVERAGE_SCES_SECTIONS)
            sces_rows = _read_git_blobs(root, evidence, cache)
        historic = _HistoricalCatalog(root, rows, sces_rows)
        validate_source(historic, rows[source])
        text_paths = {package["path"] for package in historic.packaged.values()}
        texts = _git_blobs(root, commit, "legal-texts", "LICENSE")
        require(text_paths <= texts.keys(), f"{name}: publisher text missing from historical Git tree {commit}")
        historical_texts = _read_git_blobs(root, {path: texts[path] for path in text_paths}, cache)
        validate_texts(historic, historical_texts.__getitem__, rights_reader=rights_reader, archived=True)
        validate_profiles(historic)
        invalidated = name == _INVALIDATED_COVERAGE["snapshot"]
        if invalidated:
            _check_invalidated_coverage(root, name, commit, tracked, snapshots, cache)
            claims = ()
        else:
            claims = (_checked_historical_claims(root, base, commit, policy, cache)
                      if (SCES_PUBLICATION in inputs or _git_blobs(root, commit, "sces/releases")
                          or any(path.startswith("registry/entities/") for path in inputs)) else ())
        expected = historic.coverage(claims, schema_version=version)
        installation = expected["installation"]
        # The v1 discovery format originally omitted this field when there were no companions.
        if (version == LEGACY_COVERAGE_VERSION and not installation["requires_verified_companion"]
                and "requires_verified_companion" not in archived["assessment"]["installation"]):
            del installation["requires_verified_companion"]
        if invalidated:
            # Preserve the frozen file and check its discovery fields, but never credit
            # qualification counts whose named release did not exist at this cutoff.
            def without_claims(row):
                return {key: value for key, value in row.items() if key != "qualification"}

            recorded = without_claims(archived["assessment"])
            derived = without_claims(expected)
            require(recorded["catalog"]["accepted_entities"] == len(historic.entities),
                    f"{name}: invalidated cutoff entity inventory differs from historical registry inputs")
            recorded["catalog"] = {key: value for key, value in recorded["catalog"].items()
                                   if key != "accepted_entities"}
            derived["catalog"] = {key: value for key, value in derived["catalog"].items()
                                  if key != "accepted_entities"}
            require(encode(recorded) == encode(derived),
                    f"{name}: invalidated cutoff discovery differs from historical registry inputs")
        else:
            require(encode(archived["assessment"]) == encode(expected),
                    f"{name}: coverage differs from historical registry inputs at {commit}")
        if replay_spdx is not None:
            predecessor = _historical_spdx_base(root, base, commit, verified)
            try:
                confirmed = replay_spdx(historic, rows[source], predecessor)
            except DataError as error:
                raise DataError(f"{name}: {error}") from error
            if confirmed is not False:
                verified.add(commit)
    if verified:
        # HEAD may itself contain the selected archive. Replaying HEAD must use an earlier verified tree.
        return _historical_spdx_base(root, base, head, verified)


def _local_spdx_replay(source, archive):
    """Share one verified local archive only across matching source manifests."""
    from .spdx_replay import archive_origins, compare_registry

    pin = encode(source)
    try:
        origins = archive_origins(source, archive)
    except (KeyError, TypeError) as error:
        raise DataError("malformed local SPDX manifest") from error

    def replay_history(historic, historic_source, predecessor):
        if encode(historic_source) != pin:
            return False
        compare_registry(historic, origins, historic_source, predecessor)
        return True

    return replay_history


def _validate_parallel_sces(catalog, base, policy, rights_reader, spdx_archive=None):
    """Overlap the current policy validation with exact retained history validation."""
    from concurrent.futures import ThreadPoolExecutor
    from .spdx_replay import replay_download

    if spdx_archive is None:
        archives = {}
        replay_history = partial(replay_download, archives=archives, historical=True)
    else:
        initial = _current_snapshot(catalog)
        source = read(local_path(catalog.root, initial["source_manifest"]))
        replay_history = _local_spdx_replay(source, spdx_archive)
    history_error = None
    with ThreadPoolExecutor(max_workers=1) as workers:
        current = workers.submit(qualified, catalog, policy, base=base)
        try:
            check_history(catalog, base)
            predecessor = validate_incoming_snapshots(
                catalog.root, base, rights_reader=rights_reader, replay_spdx=replay_history, policy=policy)
        except Exception as error:
            history_error = error
        result = current.result()

    saved, _ = _validate_discovery(catalog, result[1], base=base, policy=policy, rights_reader=rights_reader)
    source = read(local_path(catalog.root, saved["source_manifest"]))
    if history_error is not None:
        raise history_error
    if spdx_archive is None:
        replay_download(catalog, source, predecessor or base, archives=archives)
    else:
        require(encode(initial) == encode(saved) and replay_history(catalog, source, predecessor or base),
                "local SPDX coverage or source changed during validation")
    return result


def validate(catalog, base=None, policy=None, *, spdx_archive=None, fetch_spdx_archive=False,
             rights_reader=None, parallel_sces=False, live_session=False):
    result = _validate_registry(catalog, base, policy, spdx_archive=spdx_archive,
                                fetch_spdx_archive=fetch_spdx_archive, rights_reader=rights_reader,
                                parallel_sces=parallel_sces, live_session=live_session)
    if result[0] is None and any((catalog.root / "sces/advisories").glob("*.json")):
        # Qualification already checked every retained byte against the
        # trusted baseline and the frozen tip. Never project a withdrawn
        # library against an empty set of selected claims.
        require(policy is not None and catalog.entities and not result[1],
                "withdrawn licensing inputs require a checked inactive registry")
        return result
    archived = result[0] is None and any(
        (catalog.root / name).exists() for name in ARCHIVED_LICENSING_PROJECTION)
    if archived:
        # Validate an extracted adaptive bundle through its complete sibling
        # manifest and selected-entity archive, while retaining archive status.
        from .knowledge import load_knowledge
        load_knowledge(catalog, None)
    else:
        validate_licensing_inputs(catalog, result[0], result[1])
    return result


def _validate_registry(catalog, base=None, policy=None, *, spdx_archive=None, fetch_spdx_archive=False, rights_reader=None, parallel_sces=False, live_session=False):
    require(not (live_session and parallel_sces), "live session requires synchronous validation")
    if rights_reader is not None:
        rights_reader = cache(rights_reader)
    if parallel_sces:
        require(base is not None and policy is not None and bool(fetch_spdx_archive) != (spdx_archive is not None),
                "parallel SCES requires exactly one SPDX replay source with exact base and policy")
        return _validate_parallel_sces(catalog, base, policy, rights_reader, spdx_archive)
    result = (qualified_session if live_session else qualified)(catalog, policy, base=base)
    saved, _ = _validate_discovery(catalog, result[1], base=base, policy=policy, rights_reader=rights_reader)
    replay_history = None
    if spdx_archive is not None or fetch_spdx_archive:
        source = read(local_path(catalog.root, saved["source_manifest"]))
    if spdx_archive is not None:
        replay_history = _local_spdx_replay(source, spdx_archive)
    elif fetch_spdx_archive:
        from .spdx_replay import replay_download

        archives = {}
        replay_history = partial(replay_download, archives=archives, historical=True)
    predecessor = base
    if base:
        check_history(catalog, base)
        verified_predecessor = validate_incoming_snapshots(catalog.root, base, rights_reader=rights_reader,
                                                           replay_spdx=replay_history, policy=policy)
        predecessor = verified_predecessor or base
    if spdx_archive is not None:
        current = _current_snapshot(catalog)
        require(encode(current) == encode(saved), "local SPDX coverage changed during validation")
        current_source = read(local_path(catalog.root, current["source_manifest"]))
        require(replay_history(catalog, current_source, predecessor), "local SPDX source changed during validation")
    elif fetch_spdx_archive:
        replay_download(catalog, source, predecessor, archives=archives)
    return result


def validated_knowledge(catalog, policy):
    """Load the exact projection checked in this invocation, without a persistent cache."""
    require(policy is not None, "qualified knowledge requires a pinned policy")
    report, claims, deadline = _validate_registry(catalog, policy=policy, live_session=True)
    require(report, "no active SCES-qualified release")
    source = licensing_catalog_bytes(catalog, report)
    legacy = source is None
    if legacy:
        source = legacy_licensing_inputs(catalog, report, claims)
    _, knowledge = _project_licensing_inputs(catalog, report, claims, source, legacy=legacy)
    knowledge[0]._restrict_live_deadline(deadline)
    return knowledge


def licensing_catalog_bytes(catalog, report):
    """Capture exact catalogs and independently maintained clause records."""
    from .clause_records import read_clause_record_bytes

    root = catalog.root
    records = read_clause_record_bytes(root)
    if not any((root / name).exists() for name in LICENSING_CATALOGS):
        require(not records, "clause records require a licensing catalog header")
        if report is not None:
            frozen = _git_blobs(root, report["source_commit"], *LICENSING_CATALOGS,
                                "licensing/clauses/records", "licensing/clauses/rules",
                                "licensing/clauses/equivalences")
            require(not frozen, "frozen licensing catalogs are missing from the worktree")
        return None
    require(all((root / name).is_file() for name in LICENSING_CATALOGS),
            "licensing question and clause catalogs are required")
    current = {**{name: _exact_file(root / name) for name in LICENSING_CATALOGS},
               **records}
    if report is None:
        return current
    blobs = _git_blobs(root, report["source_commit"], *LICENSING_CATALOGS,
                       "licensing/clauses/records", "licensing/clauses/rules",
                       "licensing/clauses/equivalences")
    if not blobs:
        # Releases predating the engines have no qualified licensing catalog.
        return None
    require(set(blobs) == set(current),
            "licensing catalogs or clause records differ from the frozen qualified source")
    frozen = {name: _git(root, "cat-file", "blob", oid) for name, oid in blobs.items()}
    labels = {"licensing/attributes/v1.json": "licensing question vocabulary",
              "licensing/attribute-bindings/v1.json": "attribute binding manifest",
              "licensing/clauses/v1.json": "clause catalog"}
    for name, payload in frozen.items():
        require(payload == current[name],
                f"{labels.get(name, 'clause record')} differs from the frozen qualified source: {name}")
    return frozen


def _selected_licensing_claims(claims):
    """Detect all engine claims even when their scope uses ordinary keys."""
    engine_predicates = {"attribute-mapping", "clause-identity", "clause-meaning",
                         "clause-reuse", "clause-composition", "rule-composition",
                         "composition-profile-identity", "license-equivalence"}
    return any(row["claim"].get("predicate") in engine_predicates
               or any(key.startswith("licensing-")
                      for key in row["claim"].get("scope", {}))
               for row in claims)


def legacy_licensing_inputs(catalog, report, claims):
    """Use only an empty engine catalog with a pre-engine qualified release."""
    from .clause_library import ClauseLibrary
    from .clause_records import assemble_clause_catalog, read_clause_record_bytes
    from .licensing_framework import load_attribute_bindings, load_category_prompts, load_definitions

    require(report is not None, "legacy licensing inputs require an active release")
    require(not read_clause_record_bytes(catalog.root),
            "pre-engine release cannot use unqualified clause records")
    require(not _selected_licensing_claims(claims),
            "selected licensing facts require catalogs at the frozen qualified source")
    definitions = _exact_file(catalog.root / LICENSING_CATALOGS[0])
    bindings = _exact_file(catalog.root / LICENSING_CATALOGS[1])
    clauses = _exact_file(catalog.root / LICENSING_CATALOGS[2])
    load_definitions(definitions)
    load_category_prompts(definitions)
    raw_library = assemble_clause_catalog(clauses, {})
    library = ClauseLibrary(raw_library, selected_claims=(), eligible_entities=())
    selected_bindings = load_attribute_bindings(bindings, library.knowledge_revision)
    require(not selected_bindings and not library.clauses and not library.rules
            and not raw_library.get("equivalences"),
            "pre-engine release cannot use unqualified licensing facts or clauses")
    empty_bindings = encode({"schema_version": "1.0.0", "knowledge_revision": report["release"],
                             "bindings": []})
    empty_clauses = encode({"schema_version": "1.0.0", "knowledge_revision": report["release"],
                            "clauses": [], "rules": [], "equivalences": []})
    return dict(zip(LICENSING_CATALOGS, (definitions, empty_bindings, empty_clauses)))


def validate_licensing_inputs(catalog, report, claims, *, catalog_bytes=None):
    """Check versioned engine knowledge without promoting provisional research."""
    definitions_path, bindings_path, library_path = (catalog.root / name
                                                     for name in LICENSING_CATALOGS)
    if not any(path.exists() for path in (definitions_path, bindings_path, library_path)):
        # A selected engine claim requires frozen catalogs regardless of
        # whether this tree contains the Python engine package.
        require(not _selected_licensing_claims(claims),
                "selected licensing facts require catalogs at the frozen qualified source")
        # Check orphan records even for a legacy offline directory. A release
        # with frozen adaptive inputs must also retain its working headers.
        licensing_catalog_bytes(catalog, report)
        if not (catalog.root / "tools/licensing_framework.py").exists():
            # Older data-only fixtures and discovery inputs have no engine package.
            return {"attributes": 0, "clauses": 0, "composition_rules": 0}
        require((catalog.root / DISCOVERY_EXPORT).is_file(),
                "licensing catalogs are required outside a legacy offline bundle")
        # A legacy archive has no adaptive projection or selected licensing facts.
        return {"attributes": 0, "clauses": 0, "composition_rules": 0}
    catalog_bytes = catalog_bytes if catalog_bytes is not None else licensing_catalog_bytes(catalog, report)
    if report is not None and catalog_bytes is None:
        legacy_licensing_inputs(catalog, report, claims)
        return {"attributes": 0, "clauses": 0, "composition_rules": 0, "bindings": 0}
    counts, _ = _project_licensing_inputs(catalog, report, claims, catalog_bytes)
    return counts


def _project_licensing_inputs(catalog, report, claims, catalog_bytes, *, legacy=False):
    from .clause_library import ClauseLibrary
    from .clause_records import assemble_clause_catalog
    from .licensing_framework import (KnowledgeSnapshot, load_attribute_bindings,
                                      load_category_prompts, load_definitions)

    require(catalog_bytes is not None and set(LICENSING_CATALOGS) <= set(catalog_bytes),
            "licensing question and clause catalog headers are required")
    definitions_raw, bindings_raw, header = (catalog_bytes[name] for name in LICENSING_CATALOGS)
    definitions = load_definitions(definitions_raw)
    load_category_prompts(definitions_raw)
    records = {name: payload for name, payload in catalog_bytes.items()
               if name.startswith("licensing/clauses/") and name != "licensing/clauses/v1.json"}
    assembled = assemble_clause_catalog(header, records)
    export = qualified_export(catalog, report, claims) if report is not None else None
    revision, clause_count, rule_count = ClauseLibrary.validate_catalog(
        assembled, definitions, selected_claims=claims,
        eligible_entities=export["entities"] if export is not None else ())
    knowledge = None
    if export is not None:
        bindings = load_attribute_bindings(bindings_raw, revision, selected_claims=claims)
        snapshot = KnowledgeSnapshot._from_pinned_export(
            export, definitions, bindings=bindings, bindings_reviewed=True,
            catalog_revision=revision,
            question_vocabulary_qualification=(
                "unqualified-working-tree" if legacy else "frozen-source-unselected"))
        knowledge = snapshot, {
            "release": report, "claims": claims, "entities": export["entities"],
            "definitions_bytes": definitions_raw, "clauses_bytes": encode(assembled) if records else header,
            "legacy_question_vocabulary": legacy,
        }
    else:
        bindings = load_attribute_bindings(bindings_raw, revision)
    counts = {"attributes": len(definitions), "clauses": clause_count,
              "composition_rules": rule_count, "bindings": len(bindings)}
    return counts, knowledge


def discovery_export(catalog):
    coverage_bytes = _exact_file(catalog.root / COVERAGE)
    snapshot = decode(coverage_bytes)
    return {
        "dataset": "software-commons/license-index",
        "schema_version": "1.0.0",
        "software_version": VERSION,
        "status": QUALIFICATION_SCOPE,
        "coverage": snapshot,
        "coverage_snapshot_sha256": sha256(coverage_bytes).hexdigest(),
        "source": read(local_path(catalog.root, snapshot["source_manifest"])),
        "candidates": [catalog.describe(row) for row in catalog.search(include_history=True)],
        "provisional_profiles": catalog.profiles,
    }


def qualified_export(catalog, report, claims):
    """Build the consumer view from identities in the validated active selection."""
    require(report, "no active SCES-qualified release")
    selected = {}
    for item in claims:
        claim = item.get("claim", item)
        selected[(claim["id"], claim["revision"])] = claim.get("subject")
    entities = []
    for row in catalog.entities.values():
        identity = row["identity_claim"]
        if selected.get((identity["id"], identity["revision"])) == f"e-{row['id']}":
            qualified_fields = {}
            for field in ("crosswalks", "aliases", "relations"):
                if field in row:
                    qualified_fields[field] = [item for item in row[field]
                                               if selected.get((item["claim"]["id"],
                                                                item["claim"]["revision"]))
                                               == f"e-{row['id']}"]
            entities.append({**row, **qualified_fields})
    retained_ids = {row["id"] for row in entities}
    for row in entities:
        for relation in row.get("relations", ()):
            target = relation.get("target", {})
            if "index" not in target:
                require(target.get("id") in retained_ids,
                        "qualified export relation has an unselected or unknown local target")
    return {"release": report, "entities": entities, "claims": claims}


def _generation_package_from_frozen_catalog(exported, report, claims, catalog_bytes):
    """Exercise generation against the same frozen bytes as the projection."""
    from .clause_library import ClauseLibrary
    from .clause_records import assemble_clause_catalog
    from .composition import Composition
    from .licensing_framework import (KnowledgeSnapshot, load_attribute_bindings,
                                      load_category_prompts, load_definitions)

    require(exported["release"]["release"] == report["release"]
            and exported["release"]["source_commit"] == report["source_commit"],
            "generation export differs from the frozen release")
    vocabulary = catalog_bytes["licensing/attributes/v1.json"]
    binding_bytes = catalog_bytes["licensing/attribute-bindings/v1.json"]
    snapshot = KnowledgeSnapshot._from_pinned_export(
        exported, load_definitions(vocabulary),
        bindings=load_attribute_bindings(
            binding_bytes,
            decode(catalog_bytes["licensing/clauses/v1.json"])["knowledge_revision"],
            selected_claims=claims),
        bindings_reviewed=True,
        catalog_revision=decode(binding_bytes)["knowledge_revision"],
        question_vocabulary_qualification="frozen-source-unselected")
    library = ClauseLibrary(assemble_clause_catalog(
        catalog_bytes["licensing/clauses/v1.json"],
        {name: payload for name, payload in catalog_bytes.items()
         if name.startswith("licensing/clauses/")
         and name != "licensing/clauses/v1.json"}),
        selected_claims=claims, eligible_entities=exported["entities"])
    return Composition(
        snapshot, library, category_prompts=load_category_prompts(vocabulary)).package()


def licensing_projection_artifacts(catalog, report, checked_claims, *, catalog_bytes=None):
    """Build the exact checked development projection and its byte manifest."""
    from .clause_records import clause_records_digest
    from .licensing_framework import (KnowledgeSnapshot, load_attribute_bindings,
                                      load_definitions)

    catalog_bytes = catalog_bytes if catalog_bytes is not None else licensing_catalog_bytes(catalog, report)
    require(catalog_bytes is not None, "licensing catalogs are required for projection")
    definitions = load_definitions(catalog_bytes["licensing/attributes/v1.json"])
    catalog_revision = decode(catalog_bytes["licensing/clauses/v1.json"])["knowledge_revision"]
    bindings = load_attribute_bindings(catalog_bytes["licensing/attribute-bindings/v1.json"],
                                       catalog_revision, selected_claims=checked_claims)
    selected_export = qualified_export(catalog, report, checked_claims)
    projection = KnowledgeSnapshot._from_pinned_export(
        selected_export, definitions, bindings=bindings, bindings_reviewed=True,
        question_vocabulary_qualification="frozen-source-unselected")
    payload = encode(projection.to_dict())
    claims_payload = encode(checked_claims)
    entities_payload = encode(selected_export["entities"])
    manifest = {
        "schema_version": "1.0.0", "status": "checked-development-projection",
        "release": report["release"], "source_commit": report["source_commit"],
        "sha256": sha256(payload).hexdigest(),
        "definitions_sha256": sha256(catalog_bytes["licensing/attributes/v1.json"]).hexdigest(),
        "bindings_sha256": sha256(catalog_bytes["licensing/attribute-bindings/v1.json"]).hexdigest(),
        "selected_claims_sha256": sha256(claims_payload).hexdigest(),
        "qualified_entities_sha256": sha256(entities_payload).hexdigest(),
        "clauses_sha256": clause_records_digest(
            catalog_bytes["licensing/clauses/v1.json"],
            {name: blob for name, blob in catalog_bytes.items()
             if name.startswith("licensing/clauses/") and name != "licensing/clauses/v1.json"}),
    }
    return {
        "licensing/qualified-snapshot-v1.json": payload,
        "licensing/selected-claims-v1.json": claims_payload,
        "licensing/qualified-entities-v1.json": entities_payload,
        "licensing/qualified-snapshot-manifest-v1.json": encode(manifest),
    }


def qualified_lookup(entities, identifier):
    """Find one selected entity and derive its incoming local relationships."""
    entity = next((row for row in entities if row["id"] == identifier), None)
    if entity is None:
        label = identifier.casefold()
        matches = [
            row for row in entities
            if row["name"].casefold() == label or any(alias["name"].casefold() == label for alias in row["aliases"])
        ]
        require(matches, f"unknown qualified entity identifier: {identifier!r}")
        require(len(matches) == 1, f"ambiguous qualified entity identifier: {identifier!r}")
        entity = matches[0]

    target = {"id": entity["id"]}
    incoming = [
        {"source": owner["id"], **relation}
        for owner in entities for relation in owner["relations"] if relation["target"] == target
    ]
    return {"entity": entity, "incoming_relations": incoming}


def archive_entry(archive, name, data):
    info = ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0))
    info.create_system = 3
    info.external_attr = (0o100755 if name in {"license-index", "license-tools"} else 0o100644) << 16
    archive.writestr(info, data, compress_type=ZIP_STORED)


def _bundle_path(root, value, folder, suffixes):
    target = local_path(root, value)
    require(value.startswith(f"{folder}/") and target.suffix in suffixes
            and target.relative_to(root).as_posix() == value, f"invalid bundle path: {value}")
    return value


def validate_build_destination(root, output):
    parent = Path(output).parent.resolve()
    root = root.resolve()
    require(not any(parent.is_relative_to(root / section) for section in DATA_DIRECTORIES),
            "build output must be outside the validated input directories")


def bundle_members(catalog, *, policy=None, data_only=False):
    """Freeze one checked material set for the data product and compatibility producer."""
    require(_has_active_selection(catalog) or not any((catalog.root / "sces/advisories").glob("*.json")),
            "cannot bundle a withdrawn licensing catalog")
    report, checked_claims = (qualified(catalog, policy) if _has_active_selection(catalog)
                              else (None, ()))
    require(not data_only or report is not None, "a new knowledge edition requires an active SCES selection")
    archived = report is None and any(
        (catalog.root / name).exists() for name in ARCHIVED_LICENSING_PROJECTION)
    catalog_bytes = None
    if archived:
        # Rebundling an offline distribution retains only checked archive
        # observations. Its sibling manifest is an integrity check, not SCES.
        from .knowledge import load_knowledge
        _, checked = load_knowledge(catalog, None)
        catalog_bytes = checked["archived_bytes"]
    else:
        catalog_bytes = licensing_catalog_bytes(catalog, report)
        validate_licensing_inputs(catalog, report, checked_claims, catalog_bytes=catalog_bytes)
    coverage, retained_sources = _validate_discovery(catalog, checked_claims, policy=policy)
    root = catalog.root
    files = BUNDLE_SUPPORT | {
        _bundle_path(root, coverage["source_manifest"], SOURCES, {".json"}),
        _bundle_path(root, coverage["snapshot"], SNAPSHOTS, {".json"}),
        *retained_sources,
        *(f"registry/candidates/{identity[:2]}/{identity}.json" for identity in catalog.candidates),
    }
    if coverage["schema_version"] == "4.0.0":
        files.add(coverage["predecessor"]["snapshot"])
    if catalog.packaged:
        files.add(PACKAGED_TEXTS)
        files.update(_bundle_path(root, row["path"], "legal-texts", {".txt", ".md"})
                     for row in catalog.packaged.values() if row["path"] != "LICENSE")
    if catalog.profiles:
        files.add(PROFILES)
    if catalog_bytes is not None:
        files.update(name for name in catalog_bytes
                     if name.startswith("licensing/clauses/")
                     and name != "licensing/clauses/v1.json")
    if archived:
        files.update(ARCHIVED_LICENSING_PROJECTION)
    elif catalog_bytes is None:
        # A validated pre-engine release and its extracted offline bundle have
        # no adaptive catalogs to read or rebundle.
        # Current checkouts may run a pre-engine qualified release while
        # shipping the new launcher. Include its installed modules, but never
        # invent absent members when rebundling an older extracted archive.
        files.difference_update(
            name for name in ADAPTIVE_BUNDLE_SUPPORT
            if name in LICENSING_CATALOGS or not (root / name).is_file())
        # The 0.2.71 producer shipped the installer imported by its own
        # launcher. Do not substitute the post-split atomic file helper.
        if report is None and (root / "tools/li_install.py").is_file():
            require(not (root / "tools/atomic_file.py").exists(),
                    "ambiguous legacy and current installer modules")
            files.discard("tools/atomic_file.py")
            files.add("tools/li_install.py")
    projected = (licensing_projection_artifacts(
        catalog, report, checked_claims, catalog_bytes=catalog_bytes)
        if report is not None and catalog_bytes is not None else {})
    if projected:
        report_path = root / "sces/releases" / report["release"] / "qualification.json"
        report_raw = _exact_file(report_path)
        require(decode(report_raw) == report, "selected report changed during the build")
        projected[ARCHIVED_REPORT] = report_raw
    files.update(projected)
    if data_only:
        require(projected, "an actionable edition requires the selected licensing catalogs")
        files = {name for name in files if not name.startswith("tools/")
                 and name not in ("license-index", "license-index.cmd")}
    # A replay retains the original producer metadata alongside its original code.
    export = (_checked_discovery_bytes(catalog) if _is_evidence_omitting_bundle(catalog, None, policy)
              else encode(discovery_export(catalog)))
    members = {DISCOVERY_EXPORT: export}
    for name in sorted(files):
        members[name] = (projected[name] if name in projected else
                         catalog_bytes[name] if catalog_bytes and name in catalog_bytes else
                         _exact_file(local_path(root, name)))
    # Verify the exact buffers used by write_bundle, without reopening input files.
    from .qualification import _RC2_REPORT
    if ARCHIVED_REPORT in members and sha256(members[ARCHIVED_REPORT]).hexdigest() == _RC2_REPORT:
        _check_rc2_support(members)
        if not data_only:
            _check_rc2_programs(members)
    elif _is_evidence_omitting_bundle(catalog, None, policy) and _LAUNCHERS.intersection(members):
        require(_program_digest(members) == _PROGRAMS_0_2_71,
                "unrecognized offline development producer")
    return members, report


def bundle_bytes(members):
    data = BytesIO()
    with ZipFile(data, "w") as archive:
        for name, payload in members.items():
            archive_entry(archive, name, payload)
    return data.getvalue()


def write_bundle(output, members):
    write_license(Path(output), bundle_bytes(members))
    return {"output": str(output), "software_version": VERSION, "status": QUALIFICATION_SCOPE}


def bundle(catalog, output, *, policy=None):
    validate_build_destination(catalog.root, output)
    members, _ = bundle_members(catalog, policy=policy)
    return write_bundle(output, members)
