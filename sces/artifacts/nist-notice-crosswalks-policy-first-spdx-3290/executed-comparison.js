const specs = [{"comparison":"bounded-notice","count":291,"detail":"nist-software-spdx-3290-text","identifier":"NIST-Software","markup":false,"range":[0,1824],"source":"nist-software-publisher-document"},{"comparison":"bounded-notice","count":260,"detail":"nist-pd-fallback-spdx-3290-text","identifier":"NIST-PD-fallback","markup":false,"range":[40,1676],"source":"nist-pd-fallback-publisher-document"}];
const release = JSON.parse(load("spdx-3290-tag").source_text);
const releasePin = release.tag === "v3.29.0" &&
    release.object.sha === "31ba1a50e5397e00a304dbadc76531740e89ee48";
const words = content => content.toLowerCase().match(/[\p{L}\p{N}]+/gu) ?? [];
const same = (a, b) => a.length === b.length && a.every((word, i) => word === b[i]);
function visible(markup) {
    const entities = {amp: "&", quot: '"', apos: "'", nbsp: " ", lt: "<", gt: ">"};
    return markup.replace(/<!--[\s\S]*?-->/gu, "").replace(/<[^>]*>/gu, " ")
        .replace(/&(#x[0-9a-f]+|#\d+|[a-z]+);/giu, (whole, name) => {
            if (name.startsWith("#x")) return String.fromCodePoint(parseInt(name.slice(2), 16));
            if (name.startsWith("#")) return String.fromCodePoint(Number(name.slice(1)));
            return entities[name.toLowerCase()] ?? whole;
        });
}
const results = {};
for (const spec of specs) {
    const source = load(spec.source).source_text;
    const [start, stop] = spec.range;
    if (/[^\x00-\x7f]/u.test(source.slice(0, stop))) throw new Error("Non-ASCII in the pinned byte range");
    const raw = source.slice(start, stop);
    const selected = words(spec.markup ? visible(raw) : raw);
    const artifact = load(spec.detail).source_text;
    const fixedStart = spec.identifier === "NIST-PD-fallback" ? artifact.indexOf("This software was developed by employees") : 0;
    if (fixedStart < 0) throw new Error("Fixed FiPy notice boundary absent");
    const fixed = words(artifact.slice(fixedStart));
    results[spec.identifier] = {
        releasePin,
        normalizedMatch: same(selected, fixed),
        alteredControlRejected: !same(["incorrect", ...selected.slice(1)], fixed),
        expectedCount: selected.length === spec.count,
        tokenCounts: [selected.length, fixed.length],
    };
}
text("NOTICE-OBSERVATION " + JSON.stringify(results));
