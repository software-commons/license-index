const source = name => load(name);
const body = name => source(name).source_text;
const json = name => JSON.parse(body(name));
const words = value => value.toLowerCase().match(/[\p{L}\p{N}]+/gu) ?? [];
const same = (a, b) => a.length === b.length && a.every((word, i) => word === b[i]);
const compact = value => value.replace(/\s+/gu, " ").trim();
function bounded(body, begin, end) {
    const value = compact(body);
    const start = value.toLowerCase().indexOf(begin.toLowerCase());
    const stop = value.toLowerCase().indexOf(end.toLowerCase(), start);
    if (start < 0 || stop < start) throw new Error("Notice boundaries missing");
    return value.slice(start, stop + end.length);
}
const central = json("spdx-3290-data-release-tag");
const fixedRelease = central.tag === "v3.29.0" && central.object.sha === "31ba1a50e5397e00a304dbadc76531740e89ee48";
const correctDetail = (id, fixed) => {
    const detail = json(`${id.toLowerCase()}-spdx-3290-detail`);
    return detail.licenseId === id && detail.isDeprecatedLicenseId === false && detail.licenseText.trimEnd() === fixed.trimEnd();
};

const blob = json("jpnic-applied-notice-reference");
const projectCommit = json("jpnic-bind-990-commit");
const tree = json("jpnic-bind-990-root-tree");
const alphabet = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/";
const encoded = blob.content.replace(/\s+/g, "");
if (!/^[A-Za-z0-9+/]*={0,2}$/.test(encoded) || encoded.length % 4 !== 0) {
    throw new Error("Invalid Git blob Base64 representation");
}
const unpadded = encoded.replace(/=+$/, "");
const content = [];
let buffer = 0;
let bits = 0;
for (const symbol of unpadded) {
    buffer = (buffer << 6) | alphabet.indexOf(symbol);
    bits += 6;
    if (bits >= 8) {
        bits -= 8;
        content.push((buffer >>> bits) & 255);
    }
}
const bindText = String.fromCharCode(...content);
const jpnFixed = body("jpnic-spdx-3290-text");
const jpnBegin = "Copyright (c) 2000";
const jpnEnd = "possibility of such damages.";
const jpnWitness = bounded(bindText, jpnBegin, jpnEnd);
const jpnActual = words(jpnWitness);
const jpnExpected = words(bounded(jpnFixed, jpnBegin, jpnEnd));
const jpn = {
    fixedRelease,
    correctDetail: correctDetail("JPNIC", jpnFixed),
    exactTreeBlobBinding: projectCommit.sha === "3514c49b2fbcdf95b2735878e2487fce9a3ddad5" &&
        projectCommit.tree.sha === tree.sha && blob.sha === "fa3286793157fee4fcb3e6fb34b1528b36bd9845" &&
        tree.tree.some(row => row.path === "COPYRIGHT" && row.type === "blob" && row.sha === blob.sha),
    completeBlobDecoded: blob.encoding === "base64" && blob.size === 26019 && content.length === blob.size,
    exactJpnicAttribution: jpnWitness.startsWith("Copyright (c) 2000-2002 Japan Network Information Center."),
    tokenCounts: [jpnActual.length, jpnExpected.length],
    normalizedMatch: jpnExpected.length === 306 && same(jpnActual, jpnExpected),
    alteredControlRejected: !same(words(jpnWitness.replace("2000-2002", "2000")), jpnExpected),
};

const itmTag = json("ntia-itm-v14-annotated-tag");
const later = body("ntia-itm-revised-title-source");
const correction = json("ntia-itm-title-correction-commit");
const itmSource = source("ntia-pd-applied-notice-reference");
const itmFixed = body("ntia-pd-spdx-3290-text");
const itmBegin = "SOFTWARE DISCLAIMER / RELEASE";
const itmEnd = "any copies or derivative works of this software.";
const original = bounded(itmSource.source_text, itmBegin, itmEnd);
const corrected = bounded(later, itmBegin, itmEnd);
const title15 = "Title 15 United States Code Section 105";
const title17 = "Title 17 United States Code Section 105";
const exactWords = words(bounded(itmFixed, itmBegin, itmEnd));
const originalWords = words(original);
const file = correction.files[0];
const ntia = {
    fixedRelease,
    correctDetail: correctDetail("NTIA-PD", itmFixed),
    exactPublisherTag: itmTag.tag === "v1.4" && itmTag.object.type === "commit" &&
        itmTag.object.sha === "668e4ab0b31a7ea1e949e4824272955d63e7c731" &&
        itmSource.url.includes(`/${itmTag.object.sha}/LICENSE.md`),
    correctionRecord: correction.sha === "ebcedc338c8e55fc7b8d8524f006da0bf7b12ead" &&
        correction.files.length === 1 && file.filename === "LICENSE.md" && file.additions === 1 && file.deletions === 1 &&
        file.patch.split("\n").some(line => line.startsWith("-") && line.includes(title15)) &&
        file.patch.split("\n").some(line => line.startsWith("+") && line.includes(title17)),
    laterTextDiffersOnlyInTitleNumber: original.includes(title15) && corrected.includes(title17) &&
        same(words(corrected.replace(title17, title15)), exactWords),
    tokenCounts: [originalWords.length, exactWords.length],
    normalizedMatch: exactWords.length === 328 && same(originalWords, exactWords),
    alteredControlRejected: !same(words(corrected), exactWords),
};
text("NOTICE-OBSERVATION " + JSON.stringify({JPNIC: jpn, "NTIA-PD": ntia}));
