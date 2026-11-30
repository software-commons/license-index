const specifications = [{"count":243,"id":"BSD-3-Clause-Attribution","scope":{"end":5712,"sha256":"220fb98034ed37c0e59af2b8d53e0295e34e22fc4a75f14ba4f5b31f7a6794ce","start":4038},"selection":["Redistribution and use in source and binary forms","POSSIBILITY OF SUCH DAMAGE.","wiki-export"],"url":"https://fedoraproject.org/wiki/Special:Export/Licensing/BSD_with_Attribution"},{"count":238,"id":"BSD-3-Clause-Modification","scope":{"end":1833,"sha256":"8c3d8cb8c68b1d49d5701442c386436847161c8fbe52aaea9b85530cdbbd5b24","start":152},"selection":["Redistribution and use in source and binary forms","possibility of such damage.","plain"],"url":"https://raw.githubusercontent.com/Supervisor/supervisor/99a3e3e240d9d13e143b306818731e224e1e73d2/LICENSES.txt"},{"count":241,"id":"BSD-3-Clause-No-Military-License","scope":{"end":1683,"sha256":"f80362f978027cd69334731fa2131e81ca16c83ae5d7f1eb1e8a447f5d1bf8a0","start":73},"selection":["Redistribution and use in source and binary forms","maintenance of any military facility.","plain"],"url":"https://raw.githubusercontent.com/greymass/swift-eosio/4dd389c3e14345e8a184b36024ed22653a010056/LICENSE"},{"count":238,"id":"BSD-Attribution-HPND-disclaimer","scope":{"end":1856,"sha256":"57e42a78dc7418113d11002f79c9e820e46619f703113cf27df33f3427f13801","start":73},"selection":["Copyright (c) 1998-2003","use or performance of this software.","comment"],"url":"https://raw.githubusercontent.com/cyrusimap/cyrus-sasl/fa9443cf453f04e4a3dff5409b064baebde063ac/COPYING"},{"count":166,"id":"BSD-ask-to-endorse","scope":{"end":2130,"sha256":"b9bd67116dfce803fe2f4803eebf72765ac7c71f8b2a816017bc03ff7f06b8c7","start":997},"selection":["Copyright (c) 2001 Emin Martinian","possibility of such damage.","comment"],"url":"https://raw.githubusercontent.com/sudo-project/sudo/c1307ea9ff340ce0538779f8e456501461fc44b7/plugins/sudoers/redblack.c"}];
const body = key => load(key).source_text;
const json = key => JSON.parse(body(key));
const release = json("spdx-3290-data-release-tag");
const fixedRelease = release.tag === "v3.29.0" && release.object.sha === "31ba1a50e5397e00a304dbadc76531740e89ee48";
const words = value => value.toLowerCase().replace(/©/gu, "(c)").match(/[\p{L}\p{N}]+/gu) ?? [];
const same = (a, b) => a.length === b.length && a.every((word, i) => word === b[i]);
function bounded(value, begin, end) {
    const start = value.indexOf(begin);
    if (start < 0) throw new Error("Missing notice start");
    const pattern = end.split(/\s+/u).map(word => word.replace(/[.*+?^${}()|[\]\\]/gu, "\\$&")).join("\\s+");
    const ending = new RegExp(pattern, "iu").exec(value.slice(start));
    if (!ending) throw new Error("Missing notice end");
    return value.slice(start, start + ending.index + ending[0].length);
}
const markers = {
    "BSD-3-Clause-Modification": "carry prominent notices stating that you changed the files",
    "BSD-3-Clause-No-Military-License": "maintenance of any military facility",
    "BSD-ask-to-endorse": "names of any contributors are be used to endorse",
    "BSD-Attribution-HPND-disclaimer": "computing services at carnegie mellon university",
    "BSD-3-Clause-Attribution": "universidad de palermo argentina",
};
const result = {};
for (const {id, url, count, selection, scope} of specifications) {
    const slug = id.toLowerCase();
    const applied = load(slug + "-applied-notice-reference");
    const detail = json(slug + "-spdx-3290-detail");
    const fixed = body(slug + "-spdx-3290-text");
    const [begin, end, format] = selection;
    let source = bounded(applied.source_text, begin, end);
    if (format === "comment") source = source.replace(/^\s*\* ?/gmu, "");
    if (format === "html") source = source.replace(/<[^>]*>/gu, " ");
    const observed = words(source);
    const expected = words(id === "BSD-3-Clause-No-Military-License" ? bounded(fixed, begin, end) : fixed);
    const areaMatches = applied.ranges.some(range =>
        range.start === scope.start && range.end === scope.end && range.sha256 === scope.sha256);
    const revisionMatches = format !== "wiki-export" ||
        /<title>Licensing\/BSD with Attribution<\/title>[\s\S]*?<revision>\s*<id>236404<\/id>/u.test(applied.source_text);
    let releaseContext = true;
    if (id === "BSD-3-Clause-Modification") {
        const supervisor = json("supervisor-4-2-5-annotated-tag");
        releaseContext = supervisor.tag === "4.2.5" && supervisor.object.type === "commit" &&
            applied.url.includes("/" + supervisor.object.sha + "/");
    }
    const context = releaseContext && revisionMatches && observed.join(" ").includes(markers[id]);
    result[id] = {
        fixedRelease,
        exactSource: applied.url === url,
        correctDetail: detail.licenseId === id && detail.isDeprecatedLicenseId === false &&
            detail.licenseText.trimEnd() === fixed.trimEnd(),
        exactScope: context && areaMatches,
        tokenCounts: [observed.length, expected.length],
        normalizedMatch: expected.length === count && same(observed, expected),
        alteredControlRejected: !same(["unrelated", ...observed.slice(1)], expected),
    };
}
text("NOTICE-OBSERVATION " + JSON.stringify(result));
