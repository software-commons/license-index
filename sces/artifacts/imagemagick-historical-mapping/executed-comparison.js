const labels = [{"catalogue":["a"],"end":702,"fixed_end":702,"fixed_start":701,"source":["1"],"start":701},{"catalogue":["b"],"end":721,"fixed_end":721,"fixed_start":720,"source":["2"],"start":720},{"catalogue":["c"],"end":739,"fixed_end":739,"fixed_start":738,"source":["3"],"start":738},{"catalogue":["d"],"end":783,"fixed_end":783,"fixed_start":782,"source":["4"],"start":782}];

const original = load("imagemagick-2010-october-issuer").source_text;
const control = load("imagemagick-2010-august-issuer-control").source_text;
const fixed = load("imagemagick-spdx-text").source_text;
const detail = JSON.parse(load("imagemagick-spdx-detail").source_text);
const tag = JSON.parse(load("spdx-3290-data-release-tag").source_text);
function terms(s) {
    const first = "1. Definitions";
    const last = "any such warranty or additional liability.";
    const a = s.indexOf(first), b = s.indexOf(last, a);
    if (a < 0 || b < 0) throw new Error("Missing numbered-terms boundary");
    return s.slice(a, b + last.length).toLowerCase().match(/[a-z0-9]+/gu);
}
const issuer = terms(original), catalogue = terms(fixed);
const equal = (left, right) => left.length === right.length && left.every((value, index) => value === right[index]);
const labelMatch = labels.every(d => d.end === d.start + 1 && d.fixed_end === d.fixed_start + 1
    && d.start === d.fixed_start && issuer[d.start] === d.source[0] && catalogue[d.fixed_start] === d.catalogue[0]);
const corrected = [...issuer];
for (const label of labels) corrected[label.start] = label.catalogue[0];
text("NOTICE-OBSERVATION " + JSON.stringify({ImageMagick: {
    fixedRelease: tag.tag === "v3.29.0" && tag.object.sha === "31ba1a50e5397e00a304dbadc76531740e89ee48",
    pinnedDetail: detail.licenseId === "ImageMagick" && detail.licenseText.trimEnd() === fixed.trimEnd(),
    exactListLabels: labelMatch && labels.length === 4,
    normalizedMatch: equal(corrected, catalogue) && issuer.length === 1400,
    alteredControlRejected: !equal(["unrelated", ...corrected.slice(1)], catalogue),
    earlierRevisionRejected: !equal(terms(control), issuer) && terms(control).length === 1405,
    tokenCounts: [issuer.length, catalogue.length],
}}));
