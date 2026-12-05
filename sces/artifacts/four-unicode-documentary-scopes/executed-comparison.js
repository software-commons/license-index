const specifications = [{"count":322,"deprecated":false,"id":"Unicode-3.0","labels":0,"named":{},"scope":{"end":1995,"sha256":"f7db81051789b729fea528a63ec4c938fdcb93d9d61d97dc8cc2e9df6d47f2a1","start":0},"shape":"whole","sidebarCount":0,"url":"https://web.archive.org/web/20231123114230if_/https://www.unicode.org/license.txt"},{"count":463,"deprecated":false,"id":"Unicode-DFS-2015","labels":0,"named":{},"scope":{"end":16435,"sha256":"1a62c59e29161a31458ef1ab4e547f19e758bcdcb10b56db6398fd5fcab10117","start":12895},"shape":"exhibit","sidebarCount":0,"url":"https://web.archive.org/web/20151224134844id_/http://unicode.org/copyright.html"},{"count":456,"deprecated":false,"id":"Unicode-DFS-2016","labels":0,"named":{},"scope":{"end":15774,"sha256":"9ad330d7f70869a7be7b4d5e5df2f695223bc3fc3952f7e4cb343b5c199e63a8","start":12912},"shape":"exhibit","sidebarCount":0,"url":"https://web.archive.org/web/20160823201924id_/http://www.unicode.org/copyright.html"},{"count":963,"deprecated":false,"id":"Unicode-TOU","labels":24,"named":{"amp":"&","nbsp":" ","quot":"\""},"scope":{"end":13020,"sha256":"669fd57bcc2be893565b5da820e1f2c11ea7313dd7272e74de5888b01e9551eb","start":3583},"shape":"terms","sidebarCount":1,"url":"https://web.archive.org/web/20140704074106id_/http://www.unicode.org/copyright.html"}];
const release = JSON.parse(load("spdx-3290-data-release-tag").source_text);
const fixedRelease = release.tag === "v3.29.0" &&
    release.object.sha === "31ba1a50e5397e00a304dbadc76531740e89ee48";
const words = text => text.toLowerCase().match(/[\p{L}\p{N}]+/gu) ?? [];
const same = (a, b) => a.length === b.length && a.every((word, i) => word === b[i]);

function region(text, first, last) {
    const start = text.indexOf(first);
    const end = text.indexOf(last, start);
    if (start < 0 || end < start) throw new Error("Missing Unicode source scope");
    return text.slice(start, end);
}

function render(text, named) {
    return text.replace(/<[^>]*>/gu, " ").replace(/&([a-z][a-z0-9]+|#[0-9]+|#x[0-9a-f]+);/giu,
        (whole, entity) => entity[0] === "#" ? String.fromCodePoint(
            entity[1].toLowerCase() === "x" ? parseInt(entity.slice(2), 16) : Number(entity.slice(1))) :
            (named[entity] ?? whole));
}

const result = {};
for (const {id, scope, url, shape, count, labels, sidebarCount, named, deprecated} of specifications) {
    const slug = id.toLowerCase().replaceAll(".", "-");
    const source = load(slug + "-applied-notice-reference");
    const fixed = load(slug + "-spdx-3290-text");
    const detail = JSON.parse(load(slug + "-spdx-3290-detail").source_text);
    let sourceText = source.source_text;
    let fixedText = fixed.source_text;
    let exactBody = true;
    if (shape === "whole") {
        exactBody = source.sha256 === fixed.sha256 && source.bytes === fixed.bytes &&
            scope.start === 0 && scope.end === source.bytes && sourceText === fixedText;
    } else if (shape === "exhibit") {
        sourceText = render(region(sourceText, "UNICODE, INC. LICENSE AGREEMENT - DATA FILES AND SOFTWARE", "</pre>"), named);
    } else {
        const sidebar = /<table class="sidebar"[\s\S]*?<\/table>/gu;
        const printLabels = /^\s*(?:[A-F]|\d+)\.\s+/gmu;
        sourceText = region(sourceText, "<h1>Unicode", "</blockquote>");
        exactBody = [...sourceText.matchAll(sidebar)].length === sidebarCount &&
            [...fixedText.matchAll(printLabels)].length === labels;
        sourceText = render(sourceText.replace(sidebar, ""), named);
        fixedText = fixedText.replace(printLabels, "");
    }
    const observed = words(sourceText);
    const expected = words(fixedText);
    result[id] = {
        fixedRelease,
        exactSource: source.url === url,
        correctReleaseRecord: detail.licenseId === id && detail.isDeprecatedLicenseId === deprecated &&
            detail.licenseText === fixed.source_text,
        exactScope: exactBody && source.ranges.length === 1 && source.ranges.some(range =>
            range.start === scope.start && range.end === scope.end && range.sha256 === scope.sha256),
        tokenCounts: [observed.length, expected.length],
        normalizedMatch: expected.length === count && same(observed, expected),
        alteredControlRejected: !same(["unrelated", ...observed.slice(1)], expected),
    };
}
text("NOTICE-OBSERVATION " + JSON.stringify(result));

