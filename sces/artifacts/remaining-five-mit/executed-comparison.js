const specifications = [{"count":138,"id":"MIT-Modern-Variant","scope":{"end":18872,"sha256":"2d3758dec04d466cbc3e70361424527b7f178efc23a690ae70790a4ed8c2dc7d","start":17954},"selector":["=== Modern Variants ===","pre"],"url":"https://fedoraproject.org/wiki/Special:Export/Licensing:MIT"},{"count":204,"id":"MIT-Wu","scope":{"end":1376,"sha256":"9861db64665781b0de6f90138d4091fdbe8b925b0313e6cfc7316f12ad00d06a","start":3},"selector":[2,29],"url":"https://raw.githubusercontent.com/chromium/octane/570ad1ccfe86e3eecba0636c8f932ac08edec517/crypto.js"},{"count":197,"id":"MIT-advertising","scope":{"end":5441,"sha256":"484405eeac9a3c876f73c1f132175b01d36909887fb974bc79fb49ae70fd16fc","start":4163},"selector":["== License Text ==",null],"url":"https://fedoraproject.org/wiki/Special:Export/Licensing/MIT_With_Advertising"},{"count":261,"id":"MIT-enna","scope":{"end":23361,"sha256":"c6454e9189947d7d85b5b88e3c4c45ef131914860b45706026d55c1cacbe5e89","start":21692},"selector":["=== enna variant ===","pre"],"url":"https://fedoraproject.org/wiki/Special:Export/Licensing:MIT"},{"count":173,"id":"MIT-testregex","scope":{"end":1468,"sha256":"6f24234c5af1086db34e47ad721d10335aa3f32f65e11aa94637399a387e5adb","start":334},"selector":[12,28],"url":"https://raw.githubusercontent.com/dotnet/runtime/55e1ac7c07df62c4108d4acedf78f77574470ce5/src/libraries/System.Text.RegularExpressions/tests/FunctionalTests/AttRegexTests.cs"}];
const body = key => load(key).source_text;
const json = key => JSON.parse(body(key));
const release = json("spdx-3290-data-release-tag");
const fixedRelease = release.tag === "v3.29.0" && release.object.sha === "31ba1a50e5397e00a304dbadc76531740e89ee48";
const words = value => value.toLowerCase().replace(/©/gu, "(c)").match(/[\p{L}\p{N}]+/gu) ?? [];
const same = (a, b) => a.length === b.length && a.every((word, i) => word === b[i]);
const markers = {
    "MIT-Wu": "all redistributions must retain an intact copy",
    "MIT-testregex": "copy of this software file",
    "MIT-advertising": "marketing publicity materials and acknowledgment",
    "MIT-Modern-Variant": "no obligation to provide maintenance support updates enhancements",
    "MIT-enna": "publicly documented acknowledgment must be given",
};
function before(value, end, start) {
    const position = value.indexOf(end, start);
    if (position < 0) throw new Error("Missing notice boundary");
    return position;
}
function wikiText(value) {
    const entities = {amp: "&", lt: "<", gt: ">", quot: '"', apos: "'"};
    return value.replace(/&(amp|lt|gt|quot|apos|#[0-9]+|#x[0-9a-f]+);/giu, (_, key) =>
        key[0] === "#" ? String.fromCodePoint(key[1] === "x" ? parseInt(key.slice(2), 16) : +key.slice(1)) : entities[key]);
}
const result = {};
for (const {id, url, count, selector, scope} of specifications) {
    const slug = id.toLowerCase();
    const applied = load(slug + "-applied-notice-reference");
    const detail = json(slug + "-spdx-3290-detail");
    const fixed = body(slug + "-spdx-3290-text");
    const raw = applied.source_text;
    const [begin, end] = selector;
    let source;
    let metadata = true;
    if (typeof begin === "number") {
        source = raw.split(/\r?\n/u).slice(begin - 1, end).join("\n");
    } else {
        const section = before(raw, begin, 0);
        const marker = end === "pre" ? "&lt;pre&gt;" : "Copyright (C) 2000-2008";
        const start = before(raw, marker, section) + (end === "pre" ? marker.length : 0);
        const ending = end === "pre" ? "&lt;/pre&gt;" : "DEALINGS IN THE SOFTWARE.";
        const stop = before(raw, ending, start) + (end === "pre" ? 0 : ending.length);
        source = wikiText(raw.slice(start, stop));
        metadata = end === "pre"
            ? /<title>Licensing:MIT<\/title>[\s\S]*?<revision>\s*<id>630331<\/id>/u.test(raw)
            : /<title>Licensing\/MIT With Advertising<\/title>[\s\S]*?<revision>\s*<id>101074<\/id>/u.test(raw);
    }
    const observed = words(source);
    const expected = words(fixed);
    result[id] = {
        fixedRelease,
        exactSource: applied.url === url,
        correctDetail: detail.licenseId === id && detail.isDeprecatedLicenseId === false &&
            detail.licenseText.trimEnd() === fixed.trimEnd(),
        exactScope: metadata && observed.join(" ").includes(markers[id]) && applied.ranges.some(range =>
            range.start === scope.start && range.end === scope.end && range.sha256 === scope.sha256),
        tokenCounts: [observed.length, expected.length],
        normalizedMatch: expected.length === count && same(observed, expected),
        alteredControlRejected: !same(["unrelated", ...observed.slice(1)], expected),
    };
}
text("NOTICE-OBSERVATION " + JSON.stringify(result));
