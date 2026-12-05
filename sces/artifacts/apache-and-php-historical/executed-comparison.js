const specifications = [{"count":379,"deprecated":false,"id":"Apache-1.0","marker":"Copyright","scope":{"end":2842,"sha256":"a7192b7873846cec631d132a8c88e970dde71ab5a59343548d1608b0fe5073ea","start":75},"shape":"apache-comment","url":"https://raw.githubusercontent.com/apache/httpd/3ed18253969134c39c56d9c91c77238e80d7f046/LICENSE"},{"count":461,"deprecated":false,"id":"PHP-3.0","marker":"The PHP License","scope":{"end":3746,"sha256":"f24ac001908f698c976996ff6c6f58765fa1d80fdbee57338e27dfeff1b1b5a3","start":621},"shape":"php-edition","url":"https://www.php.net/license/3_0.txt"},{"count":462,"deprecated":false,"id":"PHP-3.01","marker":"The PHP License","scope":{"end":3218,"sha256":"2df5fb7b4bef3d82e5d708526e4b04bf39934c37ecac5bbcae443ba11ebd5437","start":70},"shape":"php-edition","url":"https://raw.githubusercontent.com/php/php-src/76b580d87afcbdd170853194ffcb80cee45894bd/LICENSE"}];
const release = JSON.parse(load("spdx-3290-data-release-tag").source_text);
const fixedRelease = release.tag === "v3.29.0" &&
    release.object.sha === "31ba1a50e5397e00a304dbadc76531740e89ee48";
const words = text => text.toLowerCase().match(/[\p{L}\p{N}]+/gu) ?? [];
const same = (a, b) => a.length === b.length && a.every((word, i) => word === b[i]);

function bound(text, shape, marker) {
    if (shape === "apache-comment") {
        const open = text.indexOf("/*");
        const start = text.indexOf(marker, open);
        const end = text.indexOf("*/", start);
        if (open < 0 || start < open || end < start) throw new Error("Missing Apache notice boundaries");
        return text.slice(start, end);
    }
    const start = text.search(/^[ \t]+The PHP License, version [\d.]+[ \t]*\r?$/imu);
    if (start < 0) throw new Error("Missing PHP edition heading");
    return text.slice(start);
}

const result = {};
for (const {id, scope, shape, marker, url, count, deprecated} of specifications) {
    const slug = id.toLowerCase().replaceAll(".", "-");
    const source = load(slug + "-applied-notice-reference");
    const fixed = load(slug + "-spdx-3290-text").source_text;
    const detail = JSON.parse(load(slug + "-spdx-3290-detail").source_text);
    const original = bound(source.source_text, shape, marker);
    let normalized = original;
    let exactAdjustments = true;
    const adjustments = id === "Apache-1.0" ? [
        [/"Apache Server" and "Apache Group"/giu, '"Apache" and "Apache Software Foundation"'],
        [/\bappear in their names\b/giu, "appear in their name"],
    ] : id === "PHP-3.01" ? [
        [/^(Copyright \(c\) 1999 - )2010/gimu, (_, prefix) => prefix + "2012"],
    ] : [];
    for (const [pattern, replacement] of adjustments) {
        exactAdjustments &&= [...normalized.matchAll(pattern)].length === 1;
        normalized = normalized.replace(pattern, replacement);
    }
    const observed = words(normalized);
    const expected = words(fixed);
    result[id] = {
        fixedRelease,
        exactSource: source.url === url,
        correctReleaseRecord: detail.licenseId === id && detail.isDeprecatedLicenseId === deprecated &&
            detail.licenseText === fixed,
        exactScope: exactAdjustments && source.ranges.some(range =>
            range.start === scope.start && range.end === scope.end && range.sha256 === scope.sha256),
        tokenCounts: [observed.length, expected.length],
        normalizedMatch: words(original).length === count && expected.length === count && same(observed, expected),
        alteredControlRejected: !same(["unrelated", ...observed.slice(1)], expected) &&
            (adjustments.length === 0 || !same(words(original), expected)),
    };
}
text("NOTICE-OBSERVATION " + JSON.stringify(result));

