const specifications = [{"count":223,"deprecated":true,"id":"BSD-2-Clause-FreeBSD","selection":["Copyright 1992-2012","of the FreeBSD Project.","html","freebsd"],"url":"https://raw.githubusercontent.com/freebsd/freebsd-doc/77d737ee88c7ac14aead1dd70dafe270a2624ef0/en_US.ISO8859-1/htdocs/copyright/freebsd-license.xml","version":"3.10"},{"count":206,"deprecated":true,"id":"BSD-2-Clause-NetBSD","selection":["Copyright (c) 2008 The NetBSD Foundation","POSSIBILITY OF SUCH DAMAGE.","html","full"],"url":"https://www.netbsd.org/about/redistribution.html","version":"3.9"},{"count":198,"deprecated":false,"id":"BSD-2-Clause-first-lines","selection":["Copyright (C) 2006,2007,2009 NTT","OF THE POSSIBILITY OF SUCH DAMAGE.","text","full"],"url":"https://raw.githubusercontent.com/krb5/krb5/835f6e3d819beb7ee1046f01afb284b54ad54c5f/NOTICE","version":null},{"count":103,"deprecated":false,"id":"BSD-2-Clause-pkgconf-disclaimer","selection":["Copyright © 2001-2025","the use of this software.","audacious","full"],"url":"https://raw.githubusercontent.com/audacious-media-player/audacious/6277b6532e816c37230881ffea8faf86eb7c982c/COPYING","version":null}];
const source = key => load(key);
const json = key => JSON.parse(source(key).source_text);
const words = value => value.toLowerCase().replace(/^\s*[1-4]\.\s*/gmu, "")
    .replace(/\b[12]\.\s+(?=redistributions\b)/gu, "").replace(/©/gu, "(c)").match(/[\p{L}\p{N}]+/gu) ?? [];
const same = (a, b) => a.length === b.length && a.every((word, index) => word === b[index]);
const spdx = json("spdx-3290-data-release-tag");
const fixedRelease = spdx.tag === "v3.29.0" && spdx.object.sha === "31ba1a50e5397e00a304dbadc76531740e89ee48";
function bounded(value, begin, end) {
    const opening = value.indexOf(begin);
    const close = value.toLowerCase().indexOf(end.toLowerCase(), opening);
    if (opening < 0 || close < opening) throw new Error("Missing original bounded terms");
    return value.slice(opening, close + end.length);
}
function render(value) {
    const entities = {"amp": "&", "lt": "<", "gt": ">", "quot": '"', "apos": "'", "nbsp": " ", "copy": "©"};
    return value.replace(/<[^>]*>/gu, " ").replace(/&(#x[0-9a-f]+|#\d+|[a-z]+);/giu, (_, value) => {
        if (value.startsWith("#x")) return String.fromCodePoint(parseInt(value.slice(2), 16));
        if (value.startsWith("#")) return String.fromCodePoint(Number(value.slice(1)));
        if (!(value in entities)) throw new Error("Unexpected HTML entity");
        return entities[value];
    });
}
const result = {};
for (const {id, url, count, selection, deprecated, version} of specifications) {
    const slug = id.toLowerCase();
    const applied = source(slug + "-applied-notice-reference");
    const fixed = source(slug + "-spdx-3290-text").source_text;
    const detail = json(slug + "-spdx-3290-detail");
    const [begin, end, kind, fixedForm] = selection;
    const original = bounded(applied.source_text, begin, end);
    const authors = "(A list of the copyright holders is provided in the AUTHORS file.)";
    const selected = kind === "html" ? render(original) : kind === "audacious" ? original.replace(authors, "") : original;
    const expected = words(fixedForm === "freebsd" ? bounded(fixed, begin, end) : fixed);
    const observed = words(selected);
    const marker = {
        "BSD-2-Clause-first-lines": "as the first lines of this file unmodified",
        "BSD-2-Clause-FreeBSD": "views and conclusions",
        "BSD-2-Clause-NetBSD": "netbsd foundation",
        "BSD-2-Clause-pkgconf-disclaimer": "authors be liable",
    }[id];
    const normalized = observed.join(" ");
    result[id] = {
        fixedRelease,
        exactSource: applied.url === url,
        correctDetail: detail.licenseId === id && detail.isDeprecatedLicenseId === deprecated &&
            (detail.deprecatedVersion ?? null) === version && detail.licenseText.trimEnd() === fixed.trimEnd(),
        exactScope: normalized.includes(marker) && (kind !== "audacious" || original.includes(authors)),
        tokenCounts: [observed.length, expected.length],
        normalizedMatch: expected.length === count && same(observed, expected),
        alteredControlRejected: !same(words(normalized.replace(marker, "")), expected),
    };
}
text("NOTICE-OBSERVATION " + JSON.stringify(result));
