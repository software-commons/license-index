const specifications = [{"count":98,"id":"0BSD","selection":["Permission to use, copy, modify, and/or distribute","use or performance of this software.",true],"url":"https://raw.githubusercontent.com/landley/toybox/b31192fd73b382358b1deb33dc6c4cf4ce9c613f/LICENSE"},{"count":342,"id":"BSD-Systemics","selection":["Copyright (C) 1995, 1996 Systemics Ltd",null,false],"url":"https://fastapi.metacpan.org/source/DPARIS/Crypt-DES-2.07/COPYRIGHT"},{"count":463,"id":"BSD-Systemics-W3Works","selection":["Copyright (C) 1995, 1996 Systemics Ltd",null,false],"url":"https://fastapi.metacpan.org/source/DPARIS/Crypt-Blowfish-2.14/COPYRIGHT"}];
const source = key => load(key);
const json = key => JSON.parse(source(key).source_text);
const words = value => value.toLowerCase().match(/[\p{L}\p{N}]+/gu) ?? [];
const same = (a, b) => a.length === b.length && a.every((word, index) => word === b[index]);
const spdx = json("spdx-3290-data-release-tag");
const fixedRelease = spdx.tag === "v3.29.0" && spdx.object.sha === "31ba1a50e5397e00a304dbadc76531740e89ee48";
function bounded(value, begin, end) {
    const start = value.indexOf(begin);
    const stop = end === null ? value.length : value.toLowerCase().indexOf(end.toLowerCase(), start);
    if (start < 0 || stop < start) throw new Error("Missing bounded notice");
    return value.slice(start, stop + (end?.length ?? 0));
}
const result = {};
for (const {id, url, count, selection} of specifications) {
    const slug = id === "0BSD" ? "zero-bsd" : id.toLowerCase();
    const applied = source(slug + "-applied-notice-reference");
    const fixed = source(slug + "-spdx-3290-text").source_text;
    const detail = json(slug + "-spdx-3290-detail");
    const [begin, end, sliceFixed] = selection;
    const selected = bounded(applied.source_text, begin, end);
    const preceding = applied.source_text.slice(0, applied.source_text.indexOf(begin));
    const a = words(selected);
    const b = words(sliceFixed ? bounded(fixed, begin, end) : fixed);
    let context;
    if (id === "0BSD") {
        const record = json("zero-bsd-osi-publication");
        const visible = record.content.rendered.replace(/<[^>]*>/gu, " ").replace(/&#822[01];/gu, '"');
        context = preceding.includes("Rob Landley") && !/notice (?:shall|must)/iu.test(selected) &&
            record.link === "https://opensource.org/license/0bsd" && same(words(bounded(visible, begin, end)), b);
    } else if (id === "BSD-Systemics") {
        context = preceding.includes("Eric Young") && preceding.includes("W3Works") &&
            !selected.includes("Eric Young") && !selected.includes("W3Works");
    } else {
        context = preceding.includes("Kuchling") &&
            selected.includes("Modifications and Current Implimentation Copyright (C) 2000 W3Works, LLC.");
    }
    result[id] = {
        fixedRelease,
        exactSource: applied.url === url,
        correctDetail: detail.licenseId === id && detail.isDeprecatedLicenseId === false &&
            detail.licenseText.trimEnd() === fixed.trimEnd(),
        exactScope: context,
        tokenCounts: [a.length, b.length],
        normalizedMatch: b.length === count && same(a, b),
        alteredControlRejected: !same(["unrelated", ...a.slice(1)], b),
    };
}
text("NOTICE-OBSERVATION " + JSON.stringify(result));
