const source = key => load(key);
const body = key => source(key).source_text;
const json = key => JSON.parse(body(key));
const words = value => value.toLowerCase().match(/[\p{L}\p{N}]+/gu) ?? [];
const same = (a, b) => a.length === b.length && a.every((word, index) => word === b[index]);
const spdx = json("spdx-3290-data-release-tag");
const fixedRelease = spdx.tag === "v3.29.0" && spdx.object.sha === "31ba1a50e5397e00a304dbadc76531740e89ee48";
const aacTitle = "Software License for The Fraunhofer FDK AAC Codec Library for Android";
const mpegTitle = "Software License for The Fraunhofer FDK MPEG-H Software";
const end = "amm-info@iis.fraunhofer.de";
function notice(value, title) {
    const start = value.indexOf(title);
    const stop = value.indexOf(end, start);
    if (start < 0 || stop < start) throw new Error("Missing bounded notice");
    return value.slice(start, stop + end.length);
}
function detailMatches(id, fixed) {
    const d = json(id.toLowerCase() + "-spdx-3290-detail");
    return d.licenseId === id && d.isDeprecatedLicenseId === false && d.licenseText.trimEnd() === fixed.trimEnd();
}
function binds(tag, name, item) {
    return tag.tag === name && tag.object.type === "commit" && item.url.endsWith("/" + tag.object.sha + "/LICENSE.txt");
}
const aac = source("fdk-aac-applied-notice-reference");
const aacFixed = body("fdk-aac-spdx-3290-text");
const aacImport = json("fdk-aac-2012-import");
const aac2012 = words(notice(aac.source_text, aacTitle));
const aac2018 = words(notice(body("fdk-aac-2018-notice"), aacTitle));
const aacExpected = words(aacFixed);
const changed = aac2012.flatMap((word, index) => word === aac2018[index] ? [] : [[word, aac2018[index]]]);
const mpeg = source("fdk-mpeg-h-applied-notice-reference");
const mpegOld = source("fdk-mpeg-h-r1-text");
const readme = source("fdk-mpeg-h-r4-readme");
const r4 = json("fdk-mpeg-h-r4-tag");
const mpegFixed = body("fdk-mpeg-h-spdx-3290-text");
const mpegNotice = notice(mpeg.source_text, mpegTitle);
const mpegExpected = words(mpegFixed);
const mpegWords = words(mpegNotice);
const result = {
    "FDK-AAC": {
        fixedRelease,
        correctDetail: detailMatches("FDK-AAC", aacFixed),
        historicalImportBinding: aacImport.sha === "2228e360595641dd906bf1773307f43d304f5b2e" &&
            aac.url.endsWith("/" + aacImport.sha + "/NOTICE") &&
            aacImport.message.startsWith("Snapshot 2bda038c163298531d47394bc2c09e1409c5d0db"),
        laterYearOnly: aac2018.length === aac2012.length && changed.length === 1 && same(changed[0], ["2012", "2018"]),
        tokenCounts: [aac2012.length, aacExpected.length],
        normalizedMatch: aacExpected.length === 689 && same(aac2012, aacExpected),
        alteredControlRejected: !same(aac2018, aacExpected),
    },
    "FDK-MPEG-H": {
        fixedRelease,
        correctDetail: detailMatches("FDK-MPEG-H", mpegFixed),
        exactReleaseBinding: binds(r4, "r4.0.1", mpeg) && binds(json("fdk-mpeg-h-r1-tag"), "r1.0.0", mpegOld),
        byteIdenticalReleases: mpeg.source_text === mpegOld.source_text,
        repositoryScope: readme.url.endsWith("/" + r4.object.sha + "/README.md") &&
            readme.source_text.includes("[LICENSE.txt](./LICENSE.txt)") &&
            readme.source_text.includes("terms of use that apply to the software in this repository"),
        tokenCounts: [mpegWords.length, mpegExpected.length],
        normalizedMatch: mpegExpected.length === 588 && same(mpegWords, mpegExpected),
        alteredControlRejected: !same(words(mpegNotice.replace("2023", "2024")), mpegExpected),
    },
};
text("NOTICE-OBSERVATION " + JSON.stringify(result));
