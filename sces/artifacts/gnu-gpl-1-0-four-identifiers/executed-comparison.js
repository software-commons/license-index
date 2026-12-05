const specifications = [{"count":1599,"deprecated":true,"id":"GPL-1.0","label":"only","scope":{"end":9708,"sha256":"74287007d71c6853cc98feef90d37b8996559a24d92cca48739824fbe92b57d9","start":279},"source":{"end":9986,"sha256":"ac073abf59ce362119bb2d0dc38f69268c88eaad9fc9c118c73065965948e3f5","start":308},"url":"https://www.gnu.org/licenses/old-licenses/gpl-1.0.txt"},{"count":1599,"deprecated":true,"id":"GPL-1.0+","label":"or-later","scope":{"end":9753,"sha256":"96559f592b8eb4592f10423e999a6e22ca1905d6485c98b5fbb185f1850d4c6e","start":279},"source":{"end":9986,"sha256":"ac073abf59ce362119bb2d0dc38f69268c88eaad9fc9c118c73065965948e3f5","start":308},"url":"https://www.gnu.org/licenses/old-licenses/gpl-1.0.txt"},{"count":1599,"deprecated":false,"id":"GPL-1.0-only","label":"only","scope":{"end":9708,"sha256":"74287007d71c6853cc98feef90d37b8996559a24d92cca48739824fbe92b57d9","start":279},"source":{"end":9986,"sha256":"ac073abf59ce362119bb2d0dc38f69268c88eaad9fc9c118c73065965948e3f5","start":308},"url":"https://www.gnu.org/licenses/old-licenses/gpl-1.0.txt"},{"count":1599,"deprecated":false,"id":"GPL-1.0-or-later","label":"or-later","scope":{"end":9708,"sha256":"74287007d71c6853cc98feef90d37b8996559a24d92cca48739824fbe92b57d9","start":279},"source":{"end":9986,"sha256":"ac073abf59ce362119bb2d0dc38f69268c88eaad9fc9c118c73065965948e3f5","start":308},"url":"https://www.gnu.org/licenses/old-licenses/gpl-1.0.txt"}];
const publisher = load("gnu-gpl-1-0-fsf-publisher-reference");
const release = JSON.parse(load("spdx-3290-data-release-tag").source_text);
const fixedRelease = release.tag === "v3.29.0" &&
    release.object.sha === "31ba1a50e5397e00a304dbadc76531740e89ee48";
const words = value => value.toLowerCase().match(/[\p{L}\p{N}]+/gu) ?? [];
const same = (left, right) => left.length === right.length && left.every((word, index) => word === right[index]);

function bodyTerms(text) {
    const start = text.search(/^[ \t]*Preamble[ \t]*\r?$/imu);
    const end = text.indexOf("END OF TERMS AND CONDITIONS", start);
    if (start < 0 || end <= start) throw new Error("Missing preamble or numbered terms boundary");
    return text.slice(start, end);
}

function hasScope(record, scope) {
    return record.ranges.some(range =>
        range.start === scope.start && range.end === scope.end && range.sha256 === scope.sha256);
}

const original = words(bodyTerms(publisher.source_text));
const result = {};
for (const {id, scope, deprecated, label, source, url, count} of specifications) {
    const slug = id.toLowerCase().replaceAll(".", "-").replace("+", "-plus");
    const fixed = load(slug + "-spdx-3290-text");
    const detail = JSON.parse(load(slug + "-spdx-3290-detail").source_text);
    const expected = words(bodyTerms(fixed.source_text));
    result[id] = {
        fixedRelease,
        exactSource: publisher.url === url,
        correctReleaseRecord: detail.licenseId === id && detail.isDeprecatedLicenseId === deprecated &&
            detail.name.endsWith(label.replace("-", " ")) && detail.licenseText.trim() === fixed.source_text.trim(),
        exactScope: hasScope(publisher, source) && hasScope(fixed, scope),
        tokenCounts: [original.length, expected.length],
        normalizedMatch: expected.length === count && same(original, expected),
        alteredControlRejected: !same(["unrelated", ...original.slice(1)], expected),
    };
}
text("NOTICE-OBSERVATION " + JSON.stringify(result));
