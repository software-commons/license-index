const specifications = [{"count":155,"id":"HPND-DEC","selection":[69,90,"lines","exact"],"url":"https://gitlab.freedesktop.org/xorg/app/xkbcomp/-/raw/98d99b893c94326a89c4783b710c6b92bc0887e6/COPYING"},{"count":178,"id":"MIT-open-group","selection":["Permission ",null,"text","grant"],"url":"https://gitlab.freedesktop.org/xorg/app/iceauth/-/raw/6270ed05ebe46c3da0c6e99ed2b14d0a5ff15637/COPYING"},{"count":215,"id":"X11","selection":["<p>Copyright (C) 1996 X Consortium","<H3><A NAME=\"4\">","html","title"],"url":"https://www.xfree86.org/3.3.6/COPYRIGHT2.html"},{"count":200,"id":"X11-no-permit-persons","selection":[44,66,"lines","exact"],"url":"https://gitlab.freedesktop.org/xorg/lib/libxinerama/-/raw/cc22c2f60c3862482562955116d5455263b443dc/COPYING"},{"count":209,"id":"X11-swapped","selection":["Copyright (c)","===========================================================================","text","exact"],"url":"https://raw.githubusercontent.com/fedeinthemix/chez-srfi/32cbbc2077c548b14553e761ce16c50ca914dfa1/srfi/LICENSE"},{"count":360,"id":"XFree86-1.1","selection":["<p>Copyright (C) 1994-2006","<HR NOSHADE>","html","title"],"url":"https://www.xfree86.org/4.8.0/LICENSE4.html"}];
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
    const scoped = body.slice(begin, stop);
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
    const [start, end, kind, fixedForm] = selection;
    const fixedBody = fixedForm === "title" ? fixed.slice(fixed.indexOf("\n") + 1) :
        fixedForm === "grant" ? fixed.slice(fixed.indexOf("Permission ")) : fixed;
    const observed = words(bounded(applied.source_text, start, end, kind));
    const expected = words(fixedBody);
    results[id] = {
        fixedRelease,
        exactSource: applied.url === url,
        correctDetail: detail.licenseId === id && detail.isDeprecatedLicenseId === false && detail.licenseText === fixed,
        tokenCounts: [observed.length, expected.length],
        normalizedMatch: expected.length === count && same(observed, expected),
        alteredControlRejected: !same(["unrelated", ...observed.slice(1)], expected),
    };
}
text("NOTICE-OBSERVATION " + JSON.stringify(results));
