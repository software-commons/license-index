const specifications = [{"aom":null,"count":209,"id":"BSD-3-Clause-HP","scope":{"end":51020,"sha256":"e97b3746be65f625ddb7ca5ffbb215b342a680cfe25e268093275660115ddfbd","start":49626},"url":"https://raw.githubusercontent.com/zdohnal/hplip/ee656aae6b2d975e506fad89a9557a95b7e38e59/COPYING"}];
const body = key => load(key).source_text;
const json = key => JSON.parse(body(key));
const release = json("spdx-3290-data-release-tag");
const fixedRelease = release.tag === "v3.29.0" && release.object.sha === "31ba1a50e5397e00a304dbadc76531740e89ee48";
const render = value => value.replace(/<[^>]*>/gu, " ").replace(/&(?:nbsp|lt|#8220|#8221);/gu, " ");
const words = value => value.toLowerCase().replace(/^\s*\(?[1-4][.)]\s+/gmu, "").match(/[\p{L}\p{N}]+/gu) ?? [];
const same = (a, b) => a.length === b.length && a.every((word, index) => word === b[index]);
function notice(value) {
    const start = value.indexOf("Redistribution and use in source and binary forms");
    if (start < 0) throw new Error("Missing notice start");
    const ending = /possibility\s+of\s+such\s+damage\./iu.exec(value.slice(start));
    if (!ending) throw new Error("Missing notice end");
    return value.slice(start, start + ending.index + ending[0].length);
}
function bound(source, expected) {
    return source.ranges.some(range => range.start === expected.start && range.end === expected.end &&
        range.sha256 === expected.sha256);
}
const result = {};
for (const {id, url, count, scope, aom} of specifications) {
    const slug = id.toLowerCase();
    const source = load(slug + "-applied-notice-reference");
    const detail = json(slug + "-spdx-3290-detail");
    const fixed = body(slug + "-spdx-3290-text");
    let expected = words(fixed);
    let observed;
    let scopeContext;
    let control = true;
    if (id === "BSD-3-Clause-HP") {
        const title = source.excerpts.find(part => part.start === 49592 && part.end === 49626).text;
        const terms = source.excerpts.find(part => part.start === scope.start && part.end === scope.end).text;
        scopeContext = title.startsWith("                   BSD license") &&
            notice(title + terms) === terms && /^[\x00-\x7F]+$/u.test(terms);
        observed = words(terms);
    } else if (id === "BSD-3-Clause-flex") {
        scopeContext = scope.start === 0 && source.bytes === scope.end &&
            /scanner skeleton/iu.test(source.source_text) && /scanners generated using flex/iu.test(source.source_text);
        observed = words(source.source_text);
    } else {
        expected = words(notice(fixed));
        const origin = notice(source.source_text);
        const adopted = load("bsd-clear-aom-adopted-notice");
        const adoptedNotice = notice(adopted.source_text);
        const patent = "NO EXPRESS OR IMPLIED LICENSES TO ANY PARTY'S PATENT RIGHTS";
        scopeContext = origin.includes(patent) && adoptedNotice.includes(patent) &&
            bound(adopted, aom.scope) && same(words(render(adoptedNotice.replace(aom.from_text, aom.to_text))), expected);
        control = !same(words(render(origin)), expected) && !same(words(render(adoptedNotice)), expected);
        observed = words(render(origin.replace("THE COPYRIGHT OWNER OR CONTRIBUTORS", "THE COPYRIGHT HOLDER OR CONTRIBUTORS")));
    }
    result[id] = {
        fixedRelease,
        exactSource: source.url === url,
        correctDetail: detail.licenseId === id && detail.isDeprecatedLicenseId === false &&
            detail.licenseText.trimEnd() === fixed.trimEnd(),
        exactScope: scopeContext && bound(source, scope),
        tokenCounts: [observed.length, expected.length],
        normalizedMatch: expected.length === count && same(observed, expected),
        alteredControlRejected: control && !same(["unrelated", ...observed.slice(1)], expected),
    };
}
text("NOTICE-OBSERVATION " + JSON.stringify(result));
