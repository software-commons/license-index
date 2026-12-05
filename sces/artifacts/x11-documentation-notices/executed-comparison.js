const specifications = [{"count":60,"id":"HPND-doc","selection":[190,197,"lines","grant","named-holder-plural"],"url":"https://gitlab.freedesktop.org/xorg/lib/libxext/-/raw/4770cdff013c036ba4f043b2c895d1b0bfeb0973/COPYING"},{"count":60,"id":"HPND-doc-sell","selection":[108,116,"lines","grant","named-holder-sell"],"url":"https://gitlab.freedesktop.org/xorg/lib/libxtst/-/raw/073d116d5b1fe4c43f13181cbb6bbf9dfaad4d0d/COPYING"},{"count":202,"id":"X11-distribute-modifications-variant","selection":["Permission is hereby granted","-- vile:","text","grant","none"],"url":"https://raw.githubusercontent.com/mirror/ncurses/87c2c84cbd2332d6d94b12a1dcaf12ad1a51a938/COPYING"},{"count":199,"id":"Xnet","selection":["Copyright (c) 2000-2001","America.&lt;/p&gt;","escaped-html","title","none"],"url":"https://lists.opensource.org/pipermail/license-discuss_lists.opensource.org/2001-August/003573.html"}];
const source = key => load(key);
const json = key => JSON.parse(source(key).source_text);
const words = value => value.toLowerCase().match(/[\p{L}\p{N}]+/gu) ?? [];
const same = (a, b) => a.length === b.length && a.every((word, index) => word === b[index]);
const spdx = json("spdx-3290-data-release-tag");
const fixedRelease = spdx.tag === "v3.29.0" && spdx.object.sha === "31ba1a50e5397e00a304dbadc76531740e89ee48";
function bounded(body, start, end, kind) {
    if (kind === "lines") return body.split(/\r?\n/u).slice(start - 1, end).join("\n");
    const begin = body.indexOf(start);
    const stop = end === null ? body.length : body.indexOf(end, begin);
    if (begin < 0 || stop < begin) throw new Error("Missing source passage");
    const scoped = body.slice(begin, kind === "escaped-html" ? stop + "America.".length : stop);
    if (kind === "escaped-html") {
        const entities = {"&quot;": '"', "&lt;": "<", "&gt;": ">"};
        const decoded = scoped.replace(/&(?:quot|lt|gt);/gu, entity => entities[entity]);
        if (/&(?:\w+|#\d+);/u.test(decoded)) throw new Error("Unexpected HTML entity");
        return decoded.replace(/<[^>]*>/gu, " ");
    }
    if (kind !== "html") return scoped;
    if (/&(?:\w+|#\d+);/u.test(scoped)) throw new Error("Unexpected HTML entity");
    return scoped.replace(/<[^>]*>/gu, " ");
}
const results = {};
for (const {id, url, selection, count} of specifications) {
    const slug = id.toLowerCase().replace(/[^a-z0-9-]/gu, "-");
    const applied = source(slug + "-applied-notice-reference");
    const fixed = source(slug + "-spdx-3290-text").source_text;
    const detail = json(slug + "-spdx-3290-detail");
    const [start, end, kind, fixedForm, transform] = selection;
    const fixedBody = fixedForm === "title" ? fixed.slice(fixed.indexOf("\n") + 1) :
        fixedForm === "grant" ? fixed.slice(fixed.indexOf("Permission ")) : fixed;
    const original = bounded(applied.source_text, start, end, kind);
    const group = "Digital Equipment Corporation, Intergraph Corporation, Silicon\n" +
        "Graphics, Hewlett-Packard, and the X Consortium make no";
    const seller = "Network Computing Devices, Inc.";
    let normalized = original;
    let scope = true;
    if (transform === "named-holder-plural") {
        scope = original.includes(group) && !/\bsell\b/iu.test(original);
        normalized = original.replace(group, "<copyright holder> makes no");
    }
    if (transform === "named-holder-sell") {
        scope = original.includes(seller) && /\bsell\b/iu.test(original);
        normalized = original.slice(original.indexOf("Permission ")).replace(seller, "<copyright holder>");
    }
    if (id === "Xnet") scope = /laws of the (?:state of\s+)?california/u.test(words(original).join(" ")) && original.includes("United States of America");
    if (id === "X11-distribute-modifications-variant") scope = /distribute with\s+modifications/iu.test(original);
    const observed = words(normalized);
    const expected = words(fixedBody);
    results[id] = {
        fixedRelease,
        exactScope: scope,
        exactSource: applied.url === url,
        correctDetail: detail.licenseId === id && detail.isDeprecatedLicenseId === false && detail.licenseText === fixed,
        tokenCounts: [observed.length, expected.length],
        normalizedMatch: expected.length === count && same(observed, expected),
        alteredControlRejected: !same(["unrelated", ...observed.slice(1)], expected),
    };
}
text("NOTICE-OBSERVATION " + JSON.stringify(results));
