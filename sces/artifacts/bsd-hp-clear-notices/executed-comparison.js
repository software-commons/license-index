const specifications = [{"aom":null,"count":209,"id":"BSD-3-Clause-HP","scope":{"end":51020,"sha256":"e97b3746be65f625ddb7ca5ffbb215b342a680cfe25e268093275660115ddfbd","start":49626},"url":"https://raw.githubusercontent.com/zdohnal/hplip/ee656aae6b2d975e506fad89a9557a95b7e38e59/COPYING"},{"aom":{"from_text":"the Alliance for Open Media nor","scope":{"end":13698,"sha256":"77b18909cebcc02dc4abc4b0f409eec6b0a09c0bba858ea26d16cd09daa5eff9","start":12037},"source":{"bytes":17873,"expected_bytes":null,"expected_sha256":null,"http_status":200,"media_type":"text/html","ranges":[],"retrieved_at":"2026-11-28T00:00:39Z","sha256":"9338e00f6693fed83b4c4af5826fc98bd06ca06dbef87abb494046150c49d75c","status":"source-byte-observation","url":"https://aomedia.org/license/software-license/bsd-3-c-c/","version":1},"to_text":"[Owner Organization] nor"},"count":237,"id":"BSD-3-Clause-Clear","scope":{"end":6976,"sha256":"191c4b5d3d0a40670ea1bcd56d98c80cbe98313db33cd753237eee8eec483f1c","start":5372},"url":"https://web.archive.org/web/20121120114802id_/http://labs.metacarta.com/license-explanation.html"}];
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
function originalBytes(source) {
    const encoded = source.body_base64;
    const alphabet = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/";
    if (source.body_encoding !== "base64" || !/^[A-Za-z0-9+/]+={0,2}$/u.test(encoded) || encoded.length % 4 !== 0) {
        throw new Error("Expected a complete original Base64 payload");
    }
    let bits = 0;
    let buffer = 0;
    let result = "";
    for (const character of encoded.replace(/=+$/u, "")) {
        buffer = (buffer << 6) | alphabet.indexOf(character);
        bits += 6;
        if (bits >= 8) {
            bits -= 8;
            result += String.fromCharCode((buffer >>> bits) & 255);
        }
    }
    if (result.length !== source.bytes) throw new Error("Original byte count differs");
    return result;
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
        const raw = originalBytes(source);
        const terms = raw.slice(scope.start, scope.end);
        const header = raw.lastIndexOf("                   BSD license", scope.start);
        scopeContext = header >= 0 && notice(raw.slice(header)) === terms && /^[\x00-\x7F]+$/u.test(terms);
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
