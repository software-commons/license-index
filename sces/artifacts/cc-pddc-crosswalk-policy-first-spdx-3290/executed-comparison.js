const specs = [{"archiveSource":"cc-pddc-2008-publisher-archive","detail":"cc-pddc-spdx-3290-detail","end":"by methods that have not yet been invented or conceived.","fixedCount":255,"format":"html","identifier":"CC-PDDC","labels":[],"replacements":[],"retirementSource":"cc-pddc-publisher-retirement","source":"cc-pddc-publisher-document","start":"The person or persons who have associated work","witnessCount":255}];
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
    if (spec.archiveSource) {
        const archive = words(bounded(visible(load(spec.archiveSource).source_text), spec.start, spec.end));
        const retired = load(spec.retirementSource).source_text.match(/<tr\b[^>]*>[\s\S]*?<\/tr>/giu) ?? [];
        const row = retired.map(visible).find(line => line.includes("Public Domain Dedication and Certification"));
        results[spec.identifier].archiveMatch = same(archive, selected);
        results[spec.identifier].publisherRetirement = !!row && row.includes("2010-10-11") &&
            row.includes("Public Domain Mark") && row.includes("CC0 Public Domain Dedication");
    }
}
text("NOTICE-OBSERVATION " + JSON.stringify(results));
