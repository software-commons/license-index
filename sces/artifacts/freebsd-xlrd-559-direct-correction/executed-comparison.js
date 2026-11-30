const specifications = [{"count":240,"id":"BSD-Advertising-Acknowledgement","scope":{"end":3762,"sha256":"deb71e19bf11ac55ecfa05580c85223531294ca854f9f4a4faf273e2aa359f59","start":1775},"selection":["Copyright (c) 2001 David Giffin","possibility of such damage.","advertising"],"url":"https://raw.githubusercontent.com/python-excel/xlrd/d8302dc39b16c03d643ef1eee89605c2e007ed2b/LICENSE"},{"count":405,"id":"FreeBSD-DOC","scope":{"end":2832,"sha256":"de4aa6586966cb7816e6500aae52078f6430896f8bb7355b0b8c6a70edc35c43","start":104},"selection":["Copyright 1994-","This notice shall appear on any product containing this material.","docbook"],"url":"https://raw.githubusercontent.com/freebsd/freebsd-doc/eb4b89b8d31574df0a18fc5f7562181ccd6eecd6/website/content/en/copyright/freebsd-doc-license.adoc"}];
const body = key => load(key).source_text;
const json = key => JSON.parse(body(key));
const release = json("spdx-3290-data-release-tag");
const fixedRelease = release.tag === "v3.29.0" && release.object.sha === "31ba1a50e5397e00a304dbadc76531740e89ee48";
const words = value => value.toLowerCase().replace(/©/gu, "(c)").match(/[\p{L}\p{N}]+/gu) ?? [];
const same = (a, b) => a.length === b.length && a.every((word, i) => word === b[i]);
function bounded(value, begin, end) {
    const start = value.indexOf(begin);
    if (start < 0) throw new Error("Missing notice start");
    const pattern = end.split(/\s+/u).map(word => word.replace(/[.*+?^${}()|[\]\\]/gu, "\\$&")).join("\\s+");
    const ending = new RegExp(pattern, "iu").exec(value.slice(start));
    if (!ending) throw new Error("Missing notice end");
    return value.slice(start, start + ending.index + ending[0].length);
}

const result = {};
for (const {id, url, count, selection, scope} of specifications) {
    const slug = id.toLowerCase();
    const applied = load(slug + "-applied-notice-reference");
    const detail = json(slug + "-spdx-3290-detail");
    const fixed = body(slug + "-spdx-3290-text");
    const [begin, end, form] = selection;
    let source = bounded(applied.source_text, begin, end);
    let expected = words(fixed);
    let context;
    let control;
    if (form === "html") {
        source = source.replace(/<[^>]*>/gu, " ").replace(/&quot;/gu, '"');
        context = /2008, 2014 Oracle/u.test(source) && /not designed, licensed or intended/u.test(source);
        control = !same(words(source.replace("licensed", "authorized")), expected);
    } else if (form === "plain") {
        context = /2003-2005 Sun Microsystems/u.test(source) && /not designed or intended/u.test(source);
        control = !same(words(source.replace("not designed or intended", "not designed, licensed or intended")), expected);
    } else if (form === "advertising") {
        source = source.replace(/^\s*\* ?/gmu, "");
        const extra = "Based on the the Java version: Andrew Khan Copyright (c) 2000.";
        context = source.includes(extra) && /advertising/iu.test(source) && /redistribution/iu.test(source);
        control = !same(words(source), expected);
        source = source.replace(extra, "");
    } else if (form === "wiki-export") {
        context = /<title>Licensing\/BSD Protection License<\/title>[\s\S]*?<revision>\s*<id>145961<\/id>/u.test(applied.source_text) &&
            /closed/iu.test(source) && /open/iu.test(source);
        control = !same(words(source.replace("February 2002", "February 2003")), expected);
    } else if (form === "aspell") {
        expected = words(bounded(fixed, begin, end));
        context = source.includes("(clause 4 removed with permission from Geoff Kuenning)") &&
            source.includes("5. The name of Geoff Kuenning");
        control = !same(words(source), expected);
        source = source.replace("5. The name of Geoff Kuenning", "4. The name of Geoff Kuenning");
    } else {
        expected = words(bounded(fixed, begin, end).replace(/^\s*[12]\.\s+/gmu, "").replace(/©/gu, ""));
        context = /SGML DocBook/u.test(source) && /IEEE/u.test(source) && /The Open Group/u.test(source);
        control = !same(words(source), expected);
        source = source.replace("POSIX(R)", "POSIX").replace("Copyright(C)", "Copyright");
    }
    const observed = words(source);
    result[id] = {
        fixedRelease,
        exactSource: applied.url === url,
        correctDetail: detail.licenseId === id && detail.isDeprecatedLicenseId === false &&
            detail.licenseText.trimEnd() === fixed.trimEnd(),
        exactScope: context && applied.ranges.some(range =>
            range.start === scope.start && range.end === scope.end && range.sha256 === scope.sha256),
        tokenCounts: [observed.length, expected.length],
        normalizedMatch: expected.length === count && same(observed, expected),
        alteredControlRejected: control && !same(["unrelated", ...observed.slice(1)], expected),
    };
}
const expectedIdentities = [{"fields":["5444073625f04d84ad66631e2c5f7ed0","February 2021 FreeBSD DocBook documentation license","freebsd-doc-documentary-notice","sha256:1ce32d3d8a5d1683d1a32862e3cd42a3f79a7a5872e8d67211df1a7be985d8e8","historical","license"],"identifier":"FreeBSD-DOC","range":{"end":1907,"sha256":"62e69d2ab0f85aaa77ee30523d5bc6c784aa1d8e2086acf7f691879765086001","start":1676}},{"fields":["b43612ec58494a7595dbe74d964cebf3","David Giffin notice in pinned xlrd LICENSE","bsd-advertising-acknowledgement-documentary-notice","sha256:b5a5dbce60265e305a815a6cb83ed07f24519d8ba644f2a307994488bced8815","active","license"],"identifier":"BSD-Advertising-Acknowledgement","range":{"end":1176,"sha256":"77f0e52e7676a176067a61825eaf76ed5a708adcd7c2042ca50751404943ae7d","start":938}}];

const historical = load("bsd-restrictions-and-freebsd-documentation-references-2026-11-28");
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
text("NOTICE-OBSERVATION " + JSON.stringify({mapping: result, identities}));

