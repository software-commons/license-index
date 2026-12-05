const specifications = [{"count":3434,"fixedListMarkers":9,"id":"CECILL-1.0","scope":{"end":31236,"sha256":"b44f2cc2b6683a9375f5085b667ce8496a0850bb000ce7c7f53c1e44768d37d2","start":816},"selector":[],"sourceAdjustments":[["\\bCeCILL\\s+1\\b","CeCILL1"],["\\b1\\s+er\\b","1er"]],"url":"https://cecill.info/licences/Licence_CeCILL_V1-fr.html"},{"count":3453,"fixedListMarkers":9,"id":"CECILL-1.1","scope":{"end":22744,"sha256":"af3bb8a8586da53c2c1ee42ef1362a251068630026676797fbd399177af60e8e","start":0},"selector":[],"sourceAdjustments":[],"url":"https://cecill.info/licences/Licence_CeCILL_V1.1-US.txt"},{"count":55,"fixedListMarkers":0,"id":"QPL-1.0-INRIA-2004-exception","scope":{"end":868,"sha256":"4a3db6c98111eababaa4245e9cd56ccec1db5b39dcf9ef2e33fe37215f154254","start":527},"selector":["As a special exception to the Q Public Licence","additional requirements listed in clause 6c of the Q Public licence."],"sourceAdjustments":[],"url":"https://raw.githubusercontent.com/maranget/hevea/2b643b2a21d841c7d19e7c3df152bd1ea4916766/LICENSE"}];
const body = key => load(key).source_text;
const release = JSON.parse(body("spdx-3290-data-release-tag"));
const fixedRelease = release.tag === "v3.29.0" &&
    release.object.sha === "31ba1a50e5397e00a304dbadc76531740e89ee48";
const words = value => value.toLowerCase().match(/[\p{L}\p{N}]+/gu) ?? [];
const same = (a, b) => a.length === b.length && a.every((word, i) => word === b[i]);

function bounded(value, begin, end) {
    const start = value.indexOf(begin);
    const close = value.indexOf(end, start);
    if (start < 0 || close < start) throw new Error("Missing text boundaries");
    return value.slice(start, close + end.length);
}

function render(value) {
    const entities = {"acirc": "\u00e2", "agrave": "\u00e0", "ccedil": "\u00e7", "eacute": "\u00e9", "ecirc": "\u00ea", "egrave": "\u00e8", "hellip": "\u2026", "icirc": "\u00ee", "laquo": "\u00ab", "ndash": "\u2013", "ocirc": "\u00f4", "oelig": "\u0153", "raquo": "\u00bb", "rsquo": "\u2019", "ucirc": "\u00fb", "ugrave": "\u00f9"};
    return value.replace(/<!--[\s\S]*?-->/gu, "").replace(/<[^>]*>/gu, " ")
        .replace(/&([a-z][a-z0-9]+|#[0-9]+|#x[0-9a-f]+);/giu, (original, key) =>
            key[0] === "#" ? String.fromCodePoint(key[1].toLowerCase() === "x"
                ? parseInt(key.slice(2), 16) : Number(key.slice(1))) : (entities[key] ?? original));
}

const result = {};
for (const {id, url, count, selector, scope, sourceAdjustments, fixedListMarkers} of specifications) {
    const slug = id.toLowerCase().replaceAll(".", "-");
    const applied = load(slug + "-applied-notice-reference");
    const fixed = body(slug + "-spdx-3290-text");
    const exception = selector.length === 2;
    let source = applied.source_text;
    let sourceScope = scope.start === 0 && scope.end === applied.bytes;
    if (exception) {
        source = bounded(source, ...selector);
        sourceScope = source.length === scope.end - scope.start;
    } else if (id === "CECILL-1.0") {
        source = render(bounded(source, "CONTRAT DE LICENCE DE LOGICIEL LIBRE", "Version 1 du 21/06/2004"));
        sourceScope = true;
        for (const [pattern, replacement] of sourceAdjustments) {
            const expression = new RegExp(pattern, "giu");
            sourceScope &= [...source.matchAll(expression)].length === 1;
            source = source.replace(expression, replacement);
        }
    }
    const listNumbers = /^[ \t]+[123]\.\s+/gmu;
    const markerCount = [...fixed.matchAll(listNumbers)].length;
    const observed = words(source);
    const expected = words(fixed.replace(listNumbers, ""));
    let correctReleaseRecord;
    if (exception) {
        const detail = JSON.parse(body(slug + "-spdx-3290-detail"));
        correctReleaseRecord = detail.licenseExceptionId === id &&
            detail.isDeprecatedLicenseId === false && detail.licenseExceptionText.trimEnd() === fixed.trimEnd();
    } else {
        const xml = body(slug + "-spdx-3290-xml");
        correctReleaseRecord = xml.includes('licenseId="' + id + '"') &&
            xml.includes("<text>") && xml.includes("</license>");
    }
    result[id] = {
        fixedRelease,
        exactSource: applied.url === url,
        correctReleaseRecord,
        exactScope: Boolean(sourceScope) && applied.ranges.some(range =>
            range.start === scope.start && range.end === scope.end && range.sha256 === scope.sha256),
        tokenCounts: [observed.length, expected.length],
        normalizedMatch: markerCount === fixedListMarkers && expected.length === count && same(observed, expected),
        alteredControlRejected: !same(["unrelated", ...observed.slice(1)], expected) &&
            (fixedListMarkers === 0 || !same(observed, words(fixed))),
    };
}
text("NOTICE-OBSERVATION " + JSON.stringify(result));

