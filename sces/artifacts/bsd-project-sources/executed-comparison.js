const specifications = [{"count":303,"id":"BSD-Inferno-Nettverk","selection":["Copyright (c) 1997","the rights to redistribute these changes."],"url":"https://www.inet.no/dante/LICENSE"},{"count":197,"id":"BSD-Source-Code","selection":["Copyright (c) 2011, Deusty, LLC","possibility of such damage."],"url":"https://raw.githubusercontent.com/robbiehanson/CocoaHTTPServer/cb86571ac12c2e1b3c1e738d779c5ec7f499f49f/LICENSE.txt"},{"count":63,"id":"BSD-Source-Code-no-disclaimer","selection":["Redistribution and use in source and binary forms","without specific prior written permission."],"url":"https://raw.githubusercontent.com/PicoEFI/PicoEFI/2263ac1a2bc98e5534d64a4896d3cfbbae00745a/LICENSES/LicenseRef-scancode-bsd-no-disclaimer-unmodified.txt"}];
const source = key => load(key);
const body = key => source(key).source_text;
const json = key => JSON.parse(body(key));
const words = value => value.toLowerCase().match(/[\p{L}\p{N}]+/gu) ?? [];
const same = (a, b) => a.length === b.length && a.every((word, index) => word === b[index]);
const spdx = json("spdx-3290-data-release-tag");
const fixedRelease = spdx.tag === "v3.29.0" && spdx.object.sha === "31ba1a50e5397e00a304dbadc76531740e89ee48";
function bounded(value, begin, end) {
    const start = value.indexOf(begin);
    const close = value.toLowerCase().indexOf(end.toLowerCase(), start);
    if (start < 0 || close < start) throw new Error("Missing notice boundaries");
    return value.slice(start, close + end.length);
}
function latin1(original) {
    const encoded = original.body_base64;
    if (original.body_encoding !== "base64" || !/^[A-Za-z0-9+/]+={0,2}$/u.test(encoded) || encoded.length % 4 !== 0) {
        throw new Error("Expected a complete original Base64 payload");
    }
    const alphabet = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/";
    let bits = 0, buffer = 0, result = "";
    for (const character of encoded.replace(/=+$/u, "")) {
        buffer = (buffer << 6) | alphabet.indexOf(character);
        bits += 6;
        if (bits >= 8) {
            bits -= 8;
            result += String.fromCharCode((buffer >>> bits) & 255);
        }
    }
    if (result.length !== original.bytes) throw new Error("Original byte count differs");
    return result;
}
const result = {};
for (const {id, url, count, selection} of specifications) {
    const slug = id.toLowerCase();
    const applied = source(slug + "-applied-notice-reference");
    const detail = json(slug + "-spdx-3290-detail");
    const fixed = body(slug + "-spdx-3290-text");
    const [begin, end] = selection;
    const contents = id === "BSD-Inferno-Nettverk" ? latin1(applied) : applied.source_text;
    const notice = bounded(contents, begin, end);
    const expected = words(fixed);
    let observed = words(notice);
    let context, control;
    if (id === "BSD-Inferno-Nettverk") {
        const later = words(bounded(body("dante-later-mirror-control"), begin, end));
        context = ["gaustadalléen", "0349", "2020"].every(word => observed.includes(word)) &&
            ["gaustadalleen", "0373", "2024"].every(word => later.includes(word));
        control = !same(later, expected);
    } else if (id === "BSD-Source-Code") {
        const delta = expected.flatMap((word, i) => observed[i] === word ? [] : [[observed[i], word]]);
        context = observed.length === expected.length && delta.length === 1 &&
            same(delta[0], ["owner", "holder"]) && contents === body("cocoa-later-license");
        control = !same(observed, expected);
        observed = words(notice.replace("THE COPYRIGHT OWNER OR CONTRIBUTORS", "THE COPYRIGHT HOLDER OR CONTRIBUTORS"));
    } else {
        const efi = body("gnu-efi-linaro-source");
        const efiNotice = bounded(efi, begin, end);
        const tail = efi.slice(efi.indexOf(efiNotice) + efiNotice.length);
        context = same(words(efiNotice), expected) &&
            tail.includes("either version 2 of the License, or (at your option) any later version.");
        control = !same(words(efi.slice(efi.indexOf(efiNotice))), expected);
    }
    result[id] = {
        fixedRelease,
        exactSource: applied.url === url,
        correctDetail: detail.licenseId === id && detail.isDeprecatedLicenseId === false &&
            detail.licenseText.trimEnd() === fixed.trimEnd(),
        exactScope: context,
        tokenCounts: [observed.length, expected.length],
        normalizedMatch: expected.length === count && same(observed, expected),
        alteredControlRejected: control && !same(["unrelated", ...observed.slice(1)], expected),
    };
}
text("NOTICE-OBSERVATION " + JSON.stringify(result));
