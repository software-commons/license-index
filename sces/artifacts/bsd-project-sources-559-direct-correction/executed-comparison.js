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
        scopeContext = tag.tag === "R2024_12_12" && tag.object.type === "commit" && applied.url.includes("/" + tag.object.sha + "/") &&
            sourceText.includes("Alternatively, you may choose to be licensed under the terms of the");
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
const expectedIdentities = [{"fields":["fe314c0da1a5485e8937c0820d1db002","The BSD alternative in ACPICA R2024_12_12 acfileio.c","bsd-3-clause-acpica-documentary-notice","sha256:86fe68483988e8c6f63d8631c8975df933c41be4657364e55921fe13e8618892","historical","license"],"identifier":"BSD-3-Clause-acpica","range":{"end":1123,"sha256":"870a740d30a5c28c6e70add470fa3536a5617bb879e7d44d076c34861c3b9163","start":883}},{"fields":["dd5a84ddef294a17ad9959cabc5d809c","Theodore Ts’o notice in the X.Org X11R7.7 collection","bsd-3-clause-tso-documentary-notice","sha256:0a12f5da2ff694fb69b10024c7dc07ad969a41ea5a695ea24767836fb27bd948","historical","license"],"identifier":"BSD-3-Clause-Tso","range":{"end":883,"sha256":"1be212be4bc88a10f32b6a78deb20e2e89ae5b3de82cf2a6258def677886567f","start":644}},{"fields":["bcb32fad335e430fab4de81941e00acd","Lawrence Berkeley National Laboratory three-clause terms","bsd-3-clause-lbnl-documentary-notice","sha256:6b8297d0e012c33cf887f8f55009d85e75107c46cc55bb7c31a365183819ca9f","active","license"],"identifier":"BSD-3-Clause-LBNL","range":{"end":644,"sha256":"81995360406c230be896932feb931c3bb6b210dec2fcf0414a36d6891fbf8194","start":406}}];

const historical = load("bsd-three-clause-project-notice-references-2026-11-28");
const identities = {};
for (const {identifier, fields, range} of expectedIdentities) {
    const subject = fields[0];
    const rows = historical.source_text.split(/\r?\n/).filter(line =>
        line.startsWith("| `" + subject + "` |"));
    const cells = rows.length === 1 ? rows[0].split("|").slice(1, -1)
        .map(text => text.trim().replace(/^`|`$/g, "")) : [];
    identities[identifier] = {exactHistoricalRow: same(cells, fields),
        exactHistoricalSpan: historical.ranges.some(x => x.start === range.start && x.end === range.end && x.sha256 === range.sha256)};
}
const laterHeader = body("bsd-acpica-later-header").includes("SPDX-License-Identifier: BSD-3-Clause OR GPL-2.0-only");
text("NOTICE-OBSERVATION " + JSON.stringify({mapping: result, identities, later_context_only: laterHeader}));

