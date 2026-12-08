const specifications = [{"count":139,"deprecated":false,"heading":null,"id":"EFL-1.0","labels":0,"named":{},"scope":{"end":922,"sha256":"dab0e912af193dff4e5598206ac15527062bdbefdaa05d4d09cc1d78c6983a2f","start":0},"shape":"whole","url":"https://raw.githubusercontent.com/gobo-eiffel/gobo/1102578e5f117640fea7a76caff1ff83c8c466b7/forum.txt"},{"count":142,"deprecated":false,"heading":null,"id":"EFL-2.0","labels":0,"named":{},"scope":{"end":948,"sha256":"384887299b72f6def4f3dd781ffe3ff4864345c412828b8ad22ce73adc6b3822","start":0},"shape":"whole","url":"https://raw.githubusercontent.com/gobo-eiffel/gobo/4fcf92a3605c993c0ed3600d0b84732b6c8f19e1/forum.txt"},{"count":1466,"deprecated":false,"heading":"<h1>Yahoo! Public License, Version 1.0 (YPL)</h1>","id":"YPL-1.0","labels":7,"named":{},"scope":{"end":12411,"sha256":"1129bbccc56b3f43fbf68e8b9c8915631b0d8399374b5b43c4df3dd39757a087","start":1441},"shape":"yahoo-html","url":"https://www.zimbra.com/license/yahoo_public_license_1.0.html"},{"count":1465,"deprecated":false,"heading":"<h1>Yahoo! Public License, Version 1.1 (YPL)</h1>","id":"YPL-1.1","labels":7,"named":{},"scope":{"end":12278,"sha256":"809ad46955414483fd47084a35c516505543d7d7c4ad5ae28a7ddeba9d6aaf40","start":1324},"shape":"yahoo-html","url":"https://www.zimbra.com/license/yahoo_public_license_1.1.html"}];
const release = JSON.parse(load("spdx-3290-data-release-tag").source_text);
const fixedRelease = release.tag === "v3.29.0" &&
    release.object.sha === "31ba1a50e5397e00a304dbadc76531740e89ee48";
const words = text => text.toLowerCase().match(/[\p{L}\p{N}]+/gu) ?? [];
const same = (a, b) => a.length === b.length && a.every((word, i) => word === b[i]);

function render(text, named) {
    return text.replace(/<[^>]*>/gu, " ").replace(/&([a-z][a-z0-9]+|#[0-9]+|#x[0-9a-f]+);/giu,
        (whole, entity) => entity[0] === "#" ? String.fromCodePoint(
            entity[1].toLowerCase() === "x" ? parseInt(entity.slice(2), 16) : Number(entity.slice(1))) :
            (named[entity] ?? whole));
}

const result = {};
for (const {id, scope, url, shape, count, heading, labels, named, deprecated} of specifications) {
    const slug = id.toLowerCase().replaceAll(".", "-");
    const source = load(slug + "-applied-notice-reference");
    const fixed = load(slug + "-spdx-3290-text").source_text;
    const detail = JSON.parse(load(slug + "-spdx-3290-detail").source_text);
    let sourceText = source.source_text;
    let complete = scope.start === 0 && scope.end === source.bytes;
    if (shape === "yahoo-html") {
        const ending = "prejudice such party's right to take subsequent action.";
        const start = sourceText.indexOf(heading);
        const end = sourceText.indexOf(ending, start);
        if (start < 0 || end <= start) throw new Error("Missing Yahoo publisher scope");
        const clipped = sourceText.slice(start, end + ending.length);
        let number = 0;
        sourceText = render(clipped.replace(/<li><u>/gu, match => match + String(++number) + ". "), named);
        complete = number === labels;
    }
    const observed = words(sourceText);
    const expected = words(fixed);
    result[id] = {
        fixedRelease,
        exactSource: source.url === url,
        correctReleaseRecord: detail.licenseId === id && detail.isDeprecatedLicenseId === deprecated &&
            detail.licenseText.trimEnd() === fixed.trimEnd(),
        exactScope: complete && source.ranges.length === 1 && source.ranges.some(range =>
            range.start === scope.start && range.end === scope.end && range.sha256 === scope.sha256),
        tokenCounts: [observed.length, expected.length],
        normalizedMatch: expected.length === count && same(observed, expected),
        alteredControlRejected: !same(["unrelated", ...observed.slice(1)], expected),
    };
}
text("NOTICE-OBSERVATION " + JSON.stringify(result));

