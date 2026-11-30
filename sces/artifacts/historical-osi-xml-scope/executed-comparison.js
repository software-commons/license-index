const pins = {"cases":[{"alias":"cua-opl-1-0","counts":[3782,3782],"first":"1. Definitions.","identifier":"CUA-OPL-1.0","last":"for Your Modifications.","markers":[],"modified":"2026-02-27T18:58:38","plan9":false,"record":378,"structured":"xml"},{"alias":"rscpl","counts":[3399,3399],"first":"Version 1.0","identifier":"RSCPL","last":null,"markers":[],"modified":"2026-03-02T14:58:43","plan9":false,"record":413,"structured":"xml"}],"data":"31ba1a50e5397e00a304dbadc76531740e89ee48","named":{"&gt;":">","&lt;":"<"},"xml":"b1dbeb5c8bca21af860a90e187f71d60b84a7a40"};

const source = key => load(key).source_text;
const tag = JSON.parse(source("spdx-3290-data-release-tag"));
const xmlTag = JSON.parse(source("spdx-3290-xml-release-tag"));
const fixedRelease = tag.tag === "v3.29.0" && tag.object.sha === pins.data
    && xmlTag.tag === "v3.29.0" && xmlTag.object.sha === pins.xml;
function visible(markup) {
    return markup.replace(/<!--[\s\S]*?-->/gu, "").replace(/<[^>]*>/gu, " ")
        .replace(/&(?:#[0-9]+|#x[0-9a-f]+|[a-z][a-z0-9]+);/giu, item => {
            if (item.startsWith("&#x")) return String.fromCodePoint(parseInt(item.slice(3, -1), 16));
            if (item.startsWith("&#")) return String.fromCodePoint(Number(item.slice(2, -1)));
            return pins.named[item] ?? item;
        });
}
function bound(raw, spec) {
    const text = raw.replace(/[’‘]/gu, "'").replace(/\s+/gu, " ").trim().toLowerCase();
    const start = text.indexOf(spec.first.toLowerCase());
    const last = spec.last ? text.indexOf(spec.last.toLowerCase(), start) : text.length;
    if (start < 0 || last < 0) throw new Error("Missing original document scope");
    return text.slice(start, last + (spec.last?.length ?? 0)).match(/[\p{L}\p{N}]+/gu) ?? [];
}
const same = (a, b) => a.length === b.length && a.every((value, index) => value === b[index]);
const comparisons = {};
for (const spec of pins.cases) {
    const cms = JSON.parse(source(spec.alias + "-osi"));
    const fixedText = source(spec.alias + "-text");
    const publisher = bound(spec.plan9 ? source("plan9-foundation-lpl-1-02-license-old") : visible(cms.content.rendered), spec);
    const catalogue = bound(fixedText, spec);
    const renderingLabels = new Map(spec.markers.map(({index, label}) => [index, label]));
    const projected = spec.plan9 ? catalogue : catalogue.filter((word, index) => !renderingLabels.has(index));
    const compared = [...publisher];
    if (spec.plan9) for (const {position, label} of spec.markers) compared[position] = label;
    const structured = source(spec.alias + "-" + spec.structured);
    const detail = spec.structured === "detail" ? JSON.parse(structured) : null;
    comparisons[spec.identifier] = {
        fixedRelease, exactOsiRecord: cms.id === spec.record && cms.modified_gmt === spec.modified,
        catalogEntry: detail ? detail.licenseId === spec.identifier && detail.licenseText.trimEnd() === fixedText.trimEnd()
            : structured.includes('licenseId="' + spec.identifier + '"'),
        exactListMarkers: [...renderingLabels].every(([index, label]) => catalogue[index] === label)
            && (!spec.plan9 || spec.markers.every(item => publisher[item.position] === item.original)),
        normalizedMatch: same(compared, projected) && same([publisher.length, catalogue.length], spec.counts),
        alteredControlRejected: !same(["unrelated", ...compared.slice(1)], projected),
        tokenCounts: [publisher.length, catalogue.length],
    };
}
text("NOTICE-OBSERVATION " + JSON.stringify(comparisons));
