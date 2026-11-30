const exact = {"chineseTitle":"政府資料開放授權條款－第1版","component":"government-ogdl-v1-bilingual-page-component","endMarker":"a(\"https://data.gov.tw/license\",-1)","englishTitle":"Open Government Data License, version 1.0","heading":"Open Government Data License, version 1.0","languages":{"chinese":{"counts":[1375,1382],"first":"為便利民眾共享及應用政府資料","insertions":[{"index":238,"token":"1"},{"index":275,"token":"2"},{"index":923,"token":"1"},{"index":971,"token":"2"},{"index":1260,"token":"1"},{"index":1281,"token":"2"},{"index":1350,"token":"3"}],"last":"政府資料開放授權條款：https://data.gov.tw/license","range":{"end":7872,"sha256":"7a1b86417cf5dedd94927ea8fd8b62b844b6d9a115809395144b9248990bf48c","start":2054}},"english":{"counts":[1104,1111],"first":"The Open Government Data License (the License) is intended","insertions":[{"index":198,"token":"a"},{"index":229,"token":"b"},{"index":739,"token":"a"},{"index":778,"token":"b"},{"index":1051,"token":"a"},{"index":1069,"token":"b"},{"index":1101,"token":"c"}],"last":"Open Government Data License:https://data.gov.tw/license","range":{"end":16314,"sha256":"7e417bce57d3dfba446a0aa503da2f05a28d5d5cb007f8996e96ddcf6916a887","start":8094}}}};

const issuer = load(exact.component);
const fixed = load("ogdl-taiwan-1-0-spdx-text").source_text;
const detail = JSON.parse(load("ogdl-taiwan-1-0-spdx-detail").source_text);
const annotatedTag = JSON.parse(load("spdx-3290-data-release-tag").source_text);
const parts = fixed.split(exact.heading);
if (parts.length !== 2) throw new Error("Unexpected SPDX language boundary");
const same = (left, right) => left.length === right.length && left.every((v, i) => v === right[i]);
const tokens = (text, language) => text.toLowerCase().match(
    language === "chinese" ? /[\p{L}\p{N}]/gu : /[\p{L}\p{N}]+/gu
) ?? [];
const normalize = text => text.replace(/\s+/gu, " ").trim().replace(/[’‘]/gu, "'")
    .replace(/([:：])\s+(?=https:\/\/data\.gov\.tw\/license)/gu, "$1");
function scoped(text, spec) {
    const value = normalize(text);
    const first = value.toLowerCase().indexOf(spec.first.toLowerCase());
    const last = value.toLowerCase().indexOf(spec.last.toLowerCase(), first);
    if (first < 0 || last < 0) throw new Error("Missing language boundary");
    return value.slice(first, last + spec.last.length);
}
const results = {};
for (const [index, language] of ["chinese", "english"].entries()) {
    const spec = exact.languages[language];
    const source = issuer.source_text;
    const first = source.indexOf(spec.first);
    const low = source.lastIndexOf('e("p",null,', first);
    const high = source.indexOf(exact.endMarker, first) + exact.endMarker.length;
    if (first < 0 || low < 0 || high < first) throw new Error("Missing government component section");
    const byteLength = value => [...value].reduce((sum, character) => {
        const point = character.codePointAt(0);
        return sum + (point <= 127 ? 1 : point <= 2047 ? 2 : point <= 65535 ? 3 : 4);
    }, 0);
    const content = /(?:e\("(?:p|li|div)",[^,]+,|\ba\()("(?:[^"\\]|\\.)*")/gu;
    const literals = [...source.slice(low, high).matchAll(content)].map(match => JSON.parse(match[1]));
    const publisher = tokens(scoped(literals.join(" "), spec), language);
    const catalogue = tokens(scoped(parts[index], spec), language);
    const markers = new Map(spec.insertions.map(({index, token}) => [index, token]));
    const reduced = catalogue.filter((_, item) => !markers.has(item));
    const mutated = ["unrelated", ...publisher.slice(1)];
    results[language] = {
        fixedRelease: annotatedTag.tag === "v3.29.0"
            && annotatedTag.object.sha === "31ba1a50e5397e00a304dbadc76531740e89ee48",
        exactByteRange: byteLength(source.slice(0, low)) === spec.range.start
            && byteLength(source.slice(0, high)) === spec.range.end
            && issuer.ranges.some(row => row.start === spec.range.start && row.end === spec.range.end
                && row.sha256 === spec.range.sha256),
        issuerHeadings: source.includes(exact.englishTitle) && source.includes(exact.chineseTitle),
        literalDetailAgreement: detail.licenseId === "OGDL-Taiwan-1.0"
            && detail.isDeprecatedLicenseId === false && detail.licenseText.trimEnd() === fixed.trimEnd(),
        normalizedMatch: same(publisher, reduced) && same([publisher.length, catalogue.length], spec.counts),
        exactListMarkers: [...markers].every(([i, value]) => catalogue[i] === value),
        alteredControlRejected: !same(mutated, reduced),
        extractedTextNodes: literals.length,
        tokenCounts: [publisher.length, catalogue.length],
    };
}
text("OGDL-ISSUER-COMPONENT-OBSERVATION " + JSON.stringify(results));
