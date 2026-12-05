const specifications = [{"count":3401,"id":"CECILL-2.0","scope":{"end":21099,"sha256":"0451b634c56ded90b29cd5e40295bcf24bd5224f5ffd7c5f1458535eb90ba85f","start":0},"selector":[],"shape":"whole","url":"https://cecill.info/licences/Licence_CeCILL_V2-en.txt"},{"count":3522,"id":"CECILL-2.1","scope":{"end":21782,"sha256":"ad626866ddef69c87c64d74babe11ee5d8f308c1672758087c1789539448a29e","start":0},"selector":[],"shape":"whole","url":"https://cecill.info/licences/Licence_CeCILL_V2.1-en.txt"},{"count":3412,"id":"CECILL-B","scope":{"end":21396,"sha256":"014e062e7d6b3b9e686bb8cb642479d6cc8bb775d8ee185908b669b8daaf5f2f","start":0},"selector":[],"shape":"whole","url":"https://cecill.info/licences/Licence_CeCILL-B_V1-en.txt"},{"count":3493,"id":"CECILL-C","scope":{"end":21865,"sha256":"6d042f4f5610b9d37acceea18ff84877f5d47f8641acc59395dbba548dd4a7e7","start":0},"selector":[],"shape":"whole","url":"https://cecill.info/licences/Licence_CeCILL-C_V1-en.txt"},{"count":89,"id":"HPND-INRIA-IMAG","scope":{"end":3764,"sha256":"e72e03916841cd8d1d9feae608b522fe5b8c806cd7fd179ce500fcbd0f8b0a83","start":3174},"selector":[],"shape":"latin1","url":"https://raw.githubusercontent.com/ppp-project/ppp/4dc474cacfa045d1ee1b10c388d8c864e3ed3b30/pppd/ipv6cp.c"},{"count":698,"id":"QPL-1.0","scope":{"end":6654,"sha256":"f48e6de94e0ff140e70506d5de7f74f0f44808226010ce2eb82d0ad96bb50d3b","start":2031},"selector":["THE Q PUBLIC LICENSE","by Oslo City Court."],"shape":"qt-html","url":"https://doc.qt.io/archives/3.3/license.html"},{"count":690,"id":"QPL-1.0-INRIA-2004","scope":{"end":5510,"sha256":"5f01322ddbc7f73075b065e0e38673b91221887b2b9092b586c9c44fe75063d3","start":889},"selector":["THE Q PUBLIC LICENSE version 1.0","This license is governed by the Laws of France."],"shape":"hevea","url":"https://raw.githubusercontent.com/maranget/hevea/2b643b2a21d841c7d19e7c3df152bd1ea4916766/LICENSE"}];
const body = key => load(key).source_text;
const json = key => JSON.parse(body(key));
const release = json("spdx-3290-data-release-tag");
const fixedRelease = release.tag === "v3.29.0" && release.object.sha === "31ba1a50e5397e00a304dbadc76531740e89ee48";
const words = value => value.toLowerCase().replace(/©/gu, "(c)").match(/[\p{L}\p{N}]+/gu) ?? [];
const same = (a, b) => a.length === b.length && a.every((word, i) => word === b[i]);
function latin1(source) {
    const encoded = source.body_base64;
    if (source.body_encoding !== "base64" || !/^[A-Za-z0-9+/]+={0,2}$/u.test(encoded) || encoded.length % 4 !== 0) {
        throw new Error("Expected complete Base64 source bytes");
    }
    const alphabet = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/";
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
function bounded(value, begin, end) {
    const start = value.indexOf(begin);
    const close = value.indexOf(end, start);
    if (start < 0 || close < start) throw new Error("Missing notice boundaries");
    return value.slice(start, close + end.length);
}
function render(value) {
    const entities = {amp: "&", lt: "<", gt: ">", quot: '"', apos: "'", nbsp: " "};
    return value.replace(/<[^>]*>/gu, " ").replace(/&(amp|lt|gt|quot|apos|nbsp|#[0-9]+|#x[0-9a-f]+);/giu, (_, key) =>
        key[0] === "#" ? String.fromCodePoint(key[1] === "x" ? parseInt(key.slice(2), 16) : +key.slice(1)) : entities[key]);
}

const result = {};
for (const {id, url, count, selector, shape, scope} of specifications) {
    const slug = id.toLowerCase().replaceAll(".", "-");
    const applied = load(slug + "-applied-notice-reference");
    const xml = id.startsWith("CECILL-") ? body(slug + "-spdx-3290-xml") : null;
    const detail = xml === null ? json(slug + "-spdx-3290-detail") : null;
    const fixed = body(slug + "-spdx-3290-text");
    const [begin, end] = selector;
    let source;
    let scopeContext;
    if (shape === "whole") {
        source = applied.source_text;
        scopeContext = scope.start === 0 && scope.end === applied.bytes;
    } else if (shape === "latin1") {
        source = latin1(applied).slice(scope.start, scope.end);
        scopeContext = /^[\x00-\x7f]+$/u.test(source);
    } else {
        source = bounded(applied.source_text, begin, end);
        if (shape === "qt-html") source = render(source);
        scopeContext = words(source).slice(0, 6).join(" ") === "the q public license version 1";
    }
    const observed = words(source);
    const expected = words(fixed);
    result[id] = {
        fixedRelease,
        exactSource: applied.url === url,
        correctReleaseRecord: xml !== null
            ? xml.includes('licenseId="' + id + '"') && xml.includes("<text>") && xml.includes("</license>")
            : detail.licenseId === id && detail.isDeprecatedLicenseId === false &&
              detail.licenseText.trimEnd() === fixed.trimEnd(),
        exactScope: scopeContext && applied.ranges.some(range =>
            range.start === scope.start && range.end === scope.end && range.sha256 === scope.sha256),
        tokenCounts: [observed.length, expected.length],
        normalizedMatch: expected.length === count && same(observed, expected),
        alteredControlRejected: !same(["unrelated", ...observed.slice(1)], expected),
    };
}
text("NOTICE-OBSERVATION " + JSON.stringify(result));
