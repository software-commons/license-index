const specifications = [{"fixedScope":{"end":11385,"sha256":"8d603136b93293cf2c1de0a31b52f1b0bb24a167f46a07263d573ca12200ca96","start":40},"id":"SHL-0.5","listKind":"license","publisherScope":{"end":11625,"sha256":"8f0f05e74721a31c098b577eeb3e4f5c50ab760044d521d540a7b8f487bca424","start":208},"selector":["This license is based closely","permissions and limitations under the License."],"url":"https://raw.githubusercontent.com/fossi-foundation/solderpad-website/36d1da1e4576a5365b49af3ac1f5117f010daeac/_pages/licenses/SHL-0.5.md","wordCounts":[1790,1786]},{"fixedScope":{"end":11398,"sha256":"e7a8c848e31bd5eec84fc4c1ac006ea15ac12fadb76599a6648b41ea56010430","start":41},"id":"SHL-0.51","listKind":"license","publisherScope":{"end":11618,"sha256":"1b5cddf672a089d828ce87d9efa1624daad36e7d0dc83e9583855de19d2131fb","start":210},"selector":["This license is based closely","permissions and limitations under the License."],"url":"https://raw.githubusercontent.com/fossi-foundation/solderpad-website/36d1da1e4576a5365b49af3ac1f5117f010daeac/_pages/licenses/SHL-0.51.md","wordCounts":[1789,1789]},{"fixedScope":{"end":2748,"sha256":"bb8ffb6413854bc3c66c1dc1387c099afd72fcf9c490e367ac3e1deb93061428","start":42},"id":"SHL-2.0","listKind":"exception","publisherScope":{"end":3052,"sha256":"f4586635271cff798572422562540a1f32b1b9b579991116fb653e81acbbbffc","start":208},"selector":["This licence (the","as if the Rights did not exist"],"url":"https://raw.githubusercontent.com/fossi-foundation/solderpad-website/36d1da1e4576a5365b49af3ac1f5117f010daeac/_pages/licenses/SHL-2.0.md","wordCounts":[416,416]},{"fixedScope":{"end":4483,"sha256":"ff5030688515a887d39517389e362b3988674c7672724c6a1d417ad778218ff5","start":40},"id":"SHL-2.1","listKind":"exception","publisherScope":{"end":4545,"sha256":"bd421adeea75df53dc68a8bb0b4777093d9c5234c1394b866befdecd462329ef","start":82},"selector":["This license operates as a wraparound license","permissions and limitations under the License."],"url":"https://raw.githubusercontent.com/fossi-foundation/solderpad-website/0b2c0f0f296670f1a3169c683cb0b1513399bae1/_pages/licenses/SHL-2.1.md","wordCounts":[691,687]}];
const release = JSON.parse(load("spdx-3290-data-release-tag").source_text);
const fixedRelease = release.tag === "v3.29.0" &&
    release.object.sha === "31ba1a50e5397e00a304dbadc76531740e89ee48";
const words = text => text.toLowerCase().match(/[\p{L}\p{N}]+/gu) ?? [];
const same = (a, b) => a.length === b.length && a.every((word, i) => word === b[i]);

function bound(text, first, last) {
    const lower = text.toLowerCase();
    const start = lower.indexOf(first.toLowerCase());
    const end = lower.indexOf(last.toLowerCase(), start);
    if (start < 0 || end < start) throw new Error("Missing Solderpad scope boundaries");
    return text.slice(start, end + last.length);
}

function exactRange(record, scope) {
    return record.ranges.length === 1 && record.ranges[0].start === scope.start &&
        record.ranges[0].end === scope.end && record.ranges[0].sha256 === scope.sha256;
}

const result = {};
for (const {id, publisherScope, fixedScope, url, listKind, selector, wordCounts} of specifications) {
    const slug = id.toLowerCase().replaceAll(".", "-");
    const publisher = load(slug + "-applied-notice-reference");
    const fixed = load(slug + "-spdx-3290-text");
    const detail = JSON.parse(load(slug + "-spdx-3290-detail").source_text);
    const field = listKind === "exception" ? "licenseException" : "license";
    const original = bound(publisher.source_text, ...selector);
    const expected = words(bound(fixed.source_text, ...selector));
    let normalized = original;
    let exactAdjustment = true;
    if (id === "SHL-0.5") {
        const labels = /^[ \t]{2}[1-4]\.\s+/gmu;
        exactAdjustment = [...original.matchAll(labels)].length === 4;
        normalized = original.replace(labels, "");
    }
    if (id === "SHL-2.1") {
        const owner = /\bowner of the Rights\b/giu;
        exactAdjustment = [...original.matchAll(owner)].length === 2;
        normalized = original.replace(owner, "Rights owner");
    }
    const observed = words(normalized);
    result[id] = {
        fixedRelease,
        exactSource: publisher.url === url,
        correctReleaseRecord: detail[field + "Id"] === id && typeof detail[field + "Text"] === "string" &&
            detail[field + "Text"].trimEnd() === fixed.source_text.trimEnd(),
        exactScope: exactAdjustment && exactRange(publisher, publisherScope) && exactRange(fixed, fixedScope),
        tokenCounts: [observed.length, expected.length],
        normalizedMatch: words(original).length === wordCounts[0] && expected.length === wordCounts[1] &&
            same(observed, expected),
        alteredControlRejected: !same(["unrelated", ...observed.slice(1)], expected) &&
            (wordCounts[0] === wordCounts[1] || !same(words(original), expected)),
    };
}
text("NOTICE-OBSERVATION " + JSON.stringify(result));

