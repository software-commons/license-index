const source = name => load(name);
const json = name => JSON.parse(source(name).source_text);
const words = value => value.toLowerCase().match(/[\p{L}\p{N}]+/gu) ?? [];
const same = (a, b) => a.length === b.length && a.every((word, i) => word === b[i]);
const spdx = json("spdx-3290-data-release-tag");
const fixedRelease = spdx.tag === "v3.29.0" && spdx.object.sha === "31ba1a50e5397e00a304dbadc76531740e89ee48";
const freebsd = json("freebsd-14-3-annotated-tag");
const release = freebsd.tag === "release/14.3.0" && freebsd.object.type === "commit" &&
    freebsd.object.sha === "8c9ce319fef765890ce518cab85d3a470b669849";
const cases = [
    ["libutil-David-Nugent", "lib/libutil/login_ok.3", "1995", "conditions are met.", [".", String.fromCharCode(92), '"'].join(""), 140],
    ["Martin-Birgmeier", "lib/libc/gen/_rand48.c", "1993", "using this software.", "*", 65],
];
const result = {};
for (const [id, path, year, end, prefix, count] of cases) {
    const slug = id.toLowerCase();
    const applied = source(slug + "-applied-notice-reference");
    const fixed = source(slug + "-spdx-3290-text").source_text;
    const detail = json(slug + "-spdx-3290-detail");
    const begin = "Copyright (c) " + year;
    const start = applied.source_text.indexOf(begin);
    const stop = applied.source_text.indexOf(end, start);
    if (start < 0 || stop < start) throw new Error("Missing bounded notice for " + id);
    const notice = applied.source_text.slice(start, stop + end.length).split(/\r?\n/u).map(line => {
        const stripped = line.trimStart();
        return stripped.startsWith(prefix) ? stripped.slice(prefix.length).trim() : stripped.trim();
    }).join("\n");
    const observed = words(notice);
    const expected = words(fixed);
    result[id] = {
        fixedRelease,
        exactPublisherRelease: release && applied.url.includes("/" + freebsd.object.sha + "/" + path),
        correctDetail: detail.licenseId === id && detail.isDeprecatedLicenseId === false && detail.licenseText.trimEnd() === fixed.trimEnd(),
        tokenCounts: [observed.length, expected.length],
        normalizedMatch: expected.length === count && same(observed, expected),
        alteredControlRejected: !same(words(notice.replace(year, "1900")), expected),
    };
}
text("NOTICE-OBSERVATION " + JSON.stringify(result));
