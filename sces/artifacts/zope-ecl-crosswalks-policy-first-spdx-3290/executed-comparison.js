const specs = [{"detail":"zpl-2-1-spdx-3290-detail","end":"","fixedCount":322,"format":"text","identifier":"ZPL-2.1","labels":[],"replacements":[],"source":"zpl-2-1-publisher-document","start":"","witnessCount":322},{"detail":"ecl-1-0-spdx-3290-detail","end":"will at all times remain with the copyright holders.","fixedCount":364,"format":"ecl1","identifier":"ECL-1.0","labels":[],"replacements":[],"source":"ecl-1-0-publisher-document","start":"This Educational Community License","witnessCount":364},{"detail":"ecl-2-0-spdx-3290-detail","end":"permissions and limitations under the License.","fixedCount":1727,"format":"sakai","identifier":"ECL-2.0","labels":[{"before":["meet","the","following","conditions"],"label":"a"},{"before":["of","this","license","and"],"label":"b"},{"before":["changed","the","files","and"],"label":"c"},{"before":["the","derivative","works","and"],"label":"d"}],"replacements":[{"before":["the","license","at","http"],"catalog":["www","osedu"],"witness":["opensource"]}],"source":"ecl-2-0-publisher-document","start":"The Educational Community License version 2.0","witnessCount":1722}];
const release = JSON.parse(load("spdx-3290-tag").source_text);
const releasePin = release.tag === "v3.29.0" &&
    release.object.sha === "31ba1a50e5397e00a304dbadc76531740e89ee48";

function visible(input) {
    const entities = {amp: "&", lt: "<", gt: ">", apos: "'", quot: '"', nbsp: " ",
        rsquo: "’", lsquo: "‘", rdquo: "”", ldquo: "“", copy: "©", trade: "™",
        mdash: "—", ndash: "–"};
    return input.replace(/<!--[\s\S]*?-->/gu, "").replace(/<[^>]*>/gu, " ")
        .replace(/&(#x[0-9a-f]+|#\d+|[a-z]+);/giu, (whole, key) => {
            if (key.startsWith("#x")) return String.fromCodePoint(parseInt(key.slice(2), 16));
            if (key.startsWith("#")) return String.fromCodePoint(parseInt(key.slice(1), 10));
            return entities[key.toLowerCase()] ?? whole;
        });
}

function bounded(input, start, end) {
    if (!start) return input;
    const normalized = input.replace(/[’‘]/gu, "'").trim().replace(/\s+/gu, " ");
    const lowered = normalized.toLowerCase();
    const first = lowered.indexOf(start.toLowerCase());
    const last = lowered.indexOf(end.toLowerCase(), first);
    if (first < 0 || last < first) throw new Error("Missing documentary bounds");
    return normalized.slice(first, last + end.length);
}

const words = text => text.toLowerCase().match(/[\p{L}\p{N}]+/gu) ?? [];
const same = (left, right) => left.length === right.length && left.every((word, i) => word === right[i]);
const results = {};
for (const spec of specs) {
    const witness = load(spec.source).source_text;
    const catalog = JSON.parse(load(spec.detail).source_text);
    let text = ["text", "sakai"].includes(spec.format) ? witness : visible(
        spec.format === "osi" ? witness.split('class="entry-content post--content license-content">')[1]
            .split('<div class="license-comments">')[0] : witness);
    if (spec.format === "ecl1") {
        text = text.split("4.3 Plain Text Version of Educational Community License:")[1];
    }
    const actual = words(bounded(text, spec.start, spec.end));
    const fixed = words(bounded(catalog.licenseText, spec.start, spec.end));
    const listed = new Set();
    for (const control of spec.labels) {
        const offsets = [];
        for (let index = control.before.length; index < fixed.length; index += 1) {
            if (fixed[index] === control.label &&
                same(fixed.slice(index - control.before.length, index), control.before)) offsets.push(index);
        }
        if (offsets.length !== 1) throw new Error("Ambiguous list-label locator");
        listed.add(offsets[0]);
    }
    const edited = new Map();
    for (const control of spec.replacements) {
        const offsets = [];
        for (let index = control.before.length; index < fixed.length; index += 1) {
            if (same(fixed.slice(index, index + control.catalog.length), control.catalog) &&
                same(fixed.slice(index - control.before.length, index), control.before)) offsets.push(index);
        }
        if (offsets.length !== 1) throw new Error("Ambiguous documentary replacement");
        edited.set(offsets[0], control.witness);
        for (let count = 0; count < control.catalog.length; count += 1) listed.add(offsets[0] + count);
    }
    const selected = fixed.flatMap((word, index) => edited.get(index) ?? (listed.has(index) ? [] : [word]));
    results[spec.identifier] = {
        releasePin,
        catalogIdentifier: catalog.licenseId === spec.identifier && catalog.isDeprecatedLicenseId === false,
        rawCounts: actual.length === spec.witnessCount && fixed.length === spec.fixedCount,
        accountedDifferences: edited.size === spec.replacements.length &&
            listed.size === spec.labels.length + spec.replacements.reduce((total, row) => total + row.catalog.length, 0),
        tokenCounts: [actual.length, selected.length],
        normalizedMatch: same(actual, selected),
        alteredControlRejected: !same(["altered", ...actual.slice(1)], selected),
    };
}
text("NOTICE-OBSERVATION " + JSON.stringify(results));
