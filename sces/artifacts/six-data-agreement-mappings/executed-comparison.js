const specifications = [{"alias":"c-uda-1-0","count":597,"html":false,"id":"C-UDA-1.0"},{"alias":"cdla-permissive-1-0","count":1711,"html":false,"id":"CDLA-Permissive-1.0"},{"alias":"cdla-permissive-2-0","count":381,"html":false,"id":"CDLA-Permissive-2.0"},{"alias":"cdla-sharing-1-0","count":1846,"html":false,"id":"CDLA-Sharing-1.0"},{"alias":"ncgl-uk-2-0","count":831,"html":true,"id":"NCGL-UK-2.0"},{"alias":"o-uda-1-0","count":594,"html":false,"id":"O-UDA-1.0"}];

const words = (s) => s.toLowerCase().match(/[\p{L}\p{N}]+/gu) ?? [];
const release = JSON.parse(load("spdx-3290-data-release-tag").source_text);
const fixedRelease = release.tag === "v3.29.0"
    && release.object.sha === "31ba1a50e5397e00a304dbadc76531740e89ee48";
const start = "you are encouraged to use and re-use the information";
const end = "acquiring rights under this licence.";
function bounded(value) {
    const compact = value.replace(/\s+/gu, " ");
    const begin = compact.toLowerCase().indexOf(start);
    const finish = compact.toLowerCase().indexOf(end, begin);
    if (begin < 0 || finish < 0) throw new Error("NCGL scope markers missing");
    return compact.slice(begin, finish + end.length);
}
function matches(a, b, spec) {
    return a.length === spec.count && b.length === spec.count
        && a.every((word, i) => word === b[i]);
}
const result = {};
for (const spec of specifications) {
    const text = load(spec.alias + "-spdx-3290-text").source_text;
    const structured = JSON.parse(load(spec.alias + "-spdx-3290-detail").source_text);
    const raw = load(spec.alias + "-publisher-reference").source_text;
    const issuer = spec.html ? bounded(raw.replace(/<(script|style)\b[^>]*>[\s\S]*?<\/\1>/giu, " ")
        .replace(/<[^>]*>/gu, " ")) : raw;
    const a = words(issuer);
    const b = words(spec.html ? bounded(text) : text);
    const exactEdition = a.length === spec.count && b.length === spec.count;
    const altered = ["unrelated", ...a.slice(1)];
    result[spec.id] = {
        fixedRelease, exactEdition, pinnedDetail: structured.licenseId === spec.id
            && structured.isDeprecatedLicenseId === false && structured.licenseText.trimEnd() === text.trimEnd(),
        normalizedMatch: matches(a, b, spec),
        alteredControlRejected: !matches(altered, b, spec),
        tokenCounts: [a.length, b.length],
    };
}
text("NOTICE-OBSERVATION " + JSON.stringify(result));
