const specifications = [{"count":320,"id":"BSD-3-Clause-LBNL","scope":{"end":2991,"sha256":"c643a89bfef932e1f829444d54fc25a9e0847345dad38f464aa0ec3577b494aa","start":679},"selection":["Redistribution and use in source and binary forms","in binary and source code form.","json-html"],"url":"https://opensource.org/wp-json/wp/v2/license/2168"},{"count":221,"id":"BSD-3-Clause-Tso","scope":{"end":27424,"sha256":"9a5e1f365028d6cc37844a125b31e7d1d81f35b0d52700e2ac932037d50cc5c7","start":25726},"selection":["Copyright Theodore Ts'o","possibility of such damage.","html"],"url":"https://xorg.freedesktop.org/releases/X11R7.7/doc/xorg-docs/License.html"},{"count":225,"id":"BSD-3-Clause-acpica","scope":{"end":8086,"sha256":"011a3b379e32f8edba645913962bd6898d2c73ce3c345b53e287c1d9226f0e89","start":6445},"selection":["Redistribution and use in source and binary forms","possibility of such damage.","source"],"url":"https://raw.githubusercontent.com/acpica/acpica/7dae72155bf06b0edda9f3aea713da1d48c1c418/source/common/acfileio.c"}];
const body = key => load(key).source_text;
const json = key => JSON.parse(body(key));
const release = json("spdx-3290-data-release-tag");
const fixedRelease = release.tag === "v3.29.0" && release.object.sha === "31ba1a50e5397e00a304dbadc76531740e89ee48";
const render = value => value.replace(/<[^>]*>/gu, " ").replace(/&(?:nbsp|#8220|#8221);/gu, " ");
const unmark = value => value.replace(/^\s*\* ?/gmu, "");
const words = value => value.toLowerCase().replace(/^\s*\(?[1-4][.)]\s+/gmu, "").match(/[\p{L}\p{N}]+/gu) ?? [];
const same = (a, b) => a.length === b.length && a.every((word, index) => word === b[index]);
function bounded(value, begin, end) {
    const start = value.indexOf(begin);
    if (start < 0) throw new Error("Missing start of notice");
    const pattern = end.split(/\s+/u).map(word => word.replace(/[.*+?^${}()|[\]\\]/gu, "\\$&")).join("\\s+");
    const match = new RegExp(pattern, "iu").exec(value.slice(start));
    if (!match) throw new Error("Missing end of notice");
    return value.slice(start, start + match.index + match[0].length);
}

const result = {};
for (const {id, url, count, selection, scope} of specifications) {
    const slug = id.toLowerCase();
    const applied = load(slug + "-applied-notice-reference");
    const detail = json(slug + "-spdx-3290-detail");
    const fixed = body(slug + "-spdx-3290-text");
    const [begin, end, format] = selection;
    const raw = applied.source_text;
    let sourceText = raw;
    let expected = words(fixed);
    let scopeContext;
    if (format === "source") {
        sourceText = unmark(raw);
        const tag = json("bsd-acpica-r2024-12-12-tag");
        const current = body("bsd-acpica-later-header");
        scopeContext = tag.tag === "R2024_12_12" && tag.object.type === "commit" && applied.url.includes("/" + tag.object.sha + "/") &&
            sourceText.includes("Alternatively, you may choose to be licensed under the terms of the") &&
            current.includes("SPDX-License-Identifier: BSD-3-Clause OR GPL-2.0-only");
    } else if (format === "json-html") {
        const published = JSON.parse(raw);
        sourceText = render(published.content.rendered);
        expected = words(bounded(fixed, begin, end));
        const genopt = bounded(body("bsd-lbnl-genopt-project-notice"), begin, end);
        scopeContext = published.slug === "bsd-3-clause-lbnl" && same(words(genopt), expected) &&
            /enhancements/iu.test(genopt);
    } else {
        const section = 'id="Theodore_Tso"';
        const sectionStart = raw.indexOf(section);
        scopeContext = sectionStart >= 0 && raw.indexOf(begin, sectionStart) >= 0 &&
            raw.includes("X11R7.7");
        sourceText = render(raw.slice(sectionStart));
    }
    const observed = words(bounded(sourceText, begin, end));
    result[id] = {
        fixedRelease,
        exactSource: applied.url === url,
        correctDetail: detail.licenseId === id && detail.isDeprecatedLicenseId === false &&
            detail.licenseText.trimEnd() === fixed.trimEnd(),
        exactScope: scopeContext && applied.ranges.some(area =>
            area.start === scope.start && area.end === scope.end && area.sha256 === scope.sha256),
        tokenCounts: [observed.length, expected.length],
        normalizedMatch: expected.length === count && same(observed, expected),
        alteredControlRejected: !same(["unrelated", ...observed.slice(1)], expected),
    };
}
text("NOTICE-OBSERVATION " + JSON.stringify(result));
