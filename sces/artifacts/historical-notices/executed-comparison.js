const comparisons = [{"identifier": "MITNFA", "publisher": "mitnfa-applied-notice-reference", "text": "mitnfa-spdx-3290-text", "detail": "mitnfa-spdx-3290-detail", "linePrefix": "", "start": "Permission is hereby granted, free of charge, to any person", "end": "OTHER DEALINGS IN THE SOFTWARE.", "count": 239}, {"identifier": "HPND-Netrek", "publisher": "hpnd-netrek-applied-notice-reference", "text": "hpnd-netrek-spdx-3290-text", "detail": "hpnd-netrek-spdx-3290-detail", "linePrefix": "", "start": "Copyright (C) 1995 S. M. Patel", "end": "provided \"as is\" without express or implied warranty.", "count": 78}];
const tag = JSON.parse(load("spdx-3290-data-release-tag").source_text);
if (tag.tag !== "v3.29.0" || tag.object.sha !== "31ba1a50e5397e00a304dbadc76531740e89ee48") {
    throw new Error("Unexpected SPDX release tag");
}
const compact = value => value.replace(/[“”]/g, '"').trim().replace(/\s+/gu, " ");
const words = value => value.toLowerCase().match(/[\p{L}\p{N}]+/gu) ?? [];
const same = (left, right) => left.length === right.length && left.every((word, i) => word === right[i]);
const result = {};
for (const item of comparisons) {
    const applied = load(item.publisher).source_text.split(/\r?\n/u).map(line => {
        const trimmed = line.trim();
        return item.linePrefix && trimmed.startsWith(item.linePrefix) ? trimmed.slice(1).trim() : trimmed;
    }).join("\n");
    const normalized = compact(applied);
    const start = normalized.toLowerCase().indexOf(item.start.toLowerCase());
    const end = normalized.toLowerCase().indexOf(item.end.toLowerCase(), start);
    if (start < 0 || end < start) throw new Error("Notice boundary missing");
    const bounded = normalized.slice(start, end + item.end.length);
    const text = load(item.text).source_text;
    const detail = JSON.parse(load(item.detail).source_text);
    const appliedWords = words(bounded);
    const spdxWords = words(text);
    const altered = ["changed-control", ...appliedWords.slice(1)];
    result[item.identifier] = {
        identifierMatches: detail.licenseId === item.identifier,
        nondeprecated: detail.isDeprecatedLicenseId === false,
        detailTextMatches: detail.licenseText.trimEnd() === text.trimEnd(),
        tokenCounts: [appliedWords.length, spdxWords.length],
        normalizedMatch: same(appliedWords, spdxWords) && spdxWords.length === item.count,
        alteredControlRejected: !same(altered, spdxWords),
    };
}
text("NOTICE-OBSERVATION " + JSON.stringify(result));
