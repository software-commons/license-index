const id = "CDL-1.0";
const page = load("cdl-1-0-applied-notice-reference").source_text;
const fixed = load("cdl-1-0-spdx-3290-text").source_text;
const detail = JSON.parse(load("cdl-1-0-spdx-3290-detail").source_text);
const tag = JSON.parse(load("spdx-3290-data-release-tag").source_text);
const start = "Version 1.0 - February 16, 2001";
const end = "signifies your agreement to the terms of the License.";
const words = value => value.toLowerCase().match(/[\p{L}\p{N}]+/gu) ?? [];
const same = (left, right) => left.length === right.length && left.every((word, index) => word === right[index]);
const compact = value => value.trim().replace(/\s+/gu, " ");

function body(input) {
    const text = compact(input);
    const first = text.indexOf(start);
    const last = text.indexOf(end, first);
    if (first < 0 || last < first) throw new Error("CDL body boundaries missing");
    return text.slice(first, last + end.length);
}

const rendered = page.replace(/<[^>]+>/gu, " ").replace(/&nbsp;/gu, " ").replace(/&copy;/gu, "©");
const issuerBody = body(rendered);
const issuer = words(issuerBody);
const spdx = words(body(fixed));
const control = words(issuerBody.replace("verbatim", "modified"));
const result = {
    identifierMatches: detail.licenseId === id,
    nondeprecated: detail.isDeprecatedLicenseId === false,
    detailTextMatches: detail.licenseText.trimEnd() === fixed.trimEnd(),
    exactRelease: tag.tag === "v3.29.0" && tag.object.sha === "31ba1a50e5397e00a304dbadc76531740e89ee48",
    issuerEditionAndExhibit: page.includes("<title>Common Documentation License</title>") &&
        issuerBody.includes("Copyright © 2001 Apple Computer, Inc.") && issuerBody.includes("EXHIBIT A"),
    tokenCounts: [issuer.length, spdx.length],
    normalizedMatch: spdx.length === 1400 && same(issuer, spdx),
    alteredControlRejected: !same(control, spdx),
};
text("NOTICE-OBSERVATION " + JSON.stringify({[id]: result}));
