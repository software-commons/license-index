const specifications = [{"codec":"utf-8","counts":[1759,1759],"edits":[],"first":"THE ACCOMPANYING PROGRAM IS PROVIDED","id":"CPL-1.0","last":"Each party waives its rights to a jury trial in any resulting litigation.","scope":{"end":15230,"sha256":"8468f3d1b7a3a7fd4a1dbfcb9bddf8f26c85f634466fa5cb0bc75d80a8bf0794","start":643},"url":"https://www.eclipse.org/legal/cpl/cpl-v10.html","xml":false},{"codec":"utf-8","counts":[1717,1733],"edits":[{"end":33,"fixed":["a"],"source":[],"start":33},{"end":46,"fixed":["b"],"source":[],"start":46},{"end":52,"fixed":["i"],"source":[],"start":52},{"end":57,"fixed":["ii"],"source":[],"start":57},{"end":227,"fixed":["a"],"source":[],"start":227},{"end":278,"fixed":["b"],"source":[],"start":278},{"end":387,"fixed":["c"],"source":[],"start":387},{"end":506,"fixed":["d"],"source":[],"start":506},{"end":554,"fixed":["a"],"source":[],"start":554},{"end":565,"fixed":["b"],"source":[],"start":565},{"end":568,"fixed":["i"],"source":[],"start":568},{"end":604,"fixed":["ii"],"source":[],"start":604},{"end":627,"fixed":["iii"],"source":[],"start":627},{"end":649,"fixed":["iv"],"source":[],"start":649},{"end":692,"fixed":["a"],"source":[],"start":692},{"end":701,"fixed":["b"],"source":[],"start":701}],"first":"THE ACCOMPANYING PROGRAM IS PROVIDED","id":"IPL-1.0","last":"Each party waives its rights to a jury trial in any resulting litigation.","scope":{"end":11869,"sha256":"5e916b4478eb48eb65c58b5f377b057c56d8450b33c372d1d8ecacc84545e2db","start":222},"url":"https://sources.debian.org/data/main/j/jikespg/1.3-3/license.htm","xml":false},{"codec":"cp1252","counts":[3922,3922],"edits":[],"first":"INTERBASE PUBLIC LICENSE Version 1.0","id":"Interbase-1.0","last":"without the prior written permission of Interbase.","scope":{"end":45136,"sha256":"e50963b1b710a3ad9129eacef9ee10a1dc1c6233a5f42a96e66fa46eea6221dc","start":19119},"url":"https://web.archive.org/web/20060508010829id_/http://info.borland.com/devsupport/interbase/opensource/IPL.html","xml":true},{"codec":"utf-8","counts":[4826,4826],"edits":[{"end":4241,"fixed":["c"],"source":[],"start":4241},{"end":4480,"fixed":["c"],"source":[],"start":4480},{"end":4539,"fixed":["license1"],"source":["license","1"],"start":4537},{"end":4644,"fixed":["1note"],"source":["1","note"],"start":4642}],"first":"1. General Definitions.","id":"RPSL-1.0","last":"www.realnetworks.com/info/helixlogo.html","scope":{"end":37057,"sha256":"c4bd544954a69b4a4f759c491d1514fecd5ab0d3538efabb344865e5b2543459","start":5406},"url":"https://web.archive.org/web/20150620141329id_/https://helixcommunity.org/content/rpsl","xml":true},{"codec":"cp1252","counts":[3750,3750],"edits":[],"first":"1. Definitions.","id":"SPL-1.0","last":"Original Code Source Code for Your Modifications.","scope":{"end":28528,"sha256":"59d7d96bed7498323c33298160e537a5bc5022a101806abd575c078898c4fcb1","start":5139},"url":"https://web.archive.org/web/20071011052011id_/http://netbeans.org/about/legal/spl.html","xml":true}];
const release = JSON.parse(load("spdx-3290-data-release-tag").source_text);
const fixedRelease = release.tag === "v3.29.0" &&
    release.object.sha === "31ba1a50e5397e00a304dbadc76531740e89ee48";
const words = value => value.toLowerCase().match(/[\p{L}\p{N}]+/gu) ?? [];
const same = (a, b) => a.length === b.length && a.every((word, i) => word === b[i]);

function base64Bytes(encoded) {
    const alphabet = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/";
    if (!/^[A-Za-z0-9+/]+={0,2}$/u.test(encoded) || encoded.length % 4 !== 0) {
        throw new Error("Expected complete base64 original");
    }
    let bits = 0;
    let buffer = 0;
    let bytes = "";
    for (const character of encoded.replace(/=+$/u, "")) {
        buffer = (buffer << 6) | alphabet.indexOf(character);
        bits += 6;
        if (bits < 8) continue;
        bits -= 8;
        bytes += String.fromCharCode((buffer >>> bits) & 255);
    }
    return bytes;
}

function scopedDocument(source, scope, codec) {
    if (codec === "cp1252") {
        const bytes = base64Bytes(source.body_base64);
        const selected = bytes.slice(scope.start, scope.end);
        if (source.body_encoding !== "base64" || bytes.length !== source.bytes || /[^\x00-\x7f]/u.test(selected)) {
            throw new Error("Expected ASCII notice in the complete Windows-1252 original");
        }
        return selected;
    }
    const bytes = encodeURIComponent(source.source_text).replace(/%([\dA-F]{2})/g,
        (_, hex) => String.fromCharCode(parseInt(hex, 16)));
    if (bytes.length !== source.bytes) throw new Error("Original byte count differs");
    return decodeURIComponent(bytes.slice(scope.start, scope.end).replace(/[\s\S]/g,
        character => "%" + character.charCodeAt(0).toString(16).padStart(2, "0")));
}

function visibleHtml(html) {
    const entities = {eacute: "é", amp: "&", copy: "©"};
    return html.replace(/<(script|style)\b[^>]*>[\s\S]*?<\/\1>/gi, " ").replace(/<[^>]*>/g, " ")
        .replace(/&([a-z]+|#\w+);/gi, (_, entity) => {
            if (!Object.hasOwn(entities, entity)) throw new Error("Unexpected named entity " + entity);
            return entities[entity];
        });
}

function withRenderingEdits(tokens, edits) {
    const updated = tokens.slice();
    for (const edit of edits.slice().reverse()) {
        if (!same(updated.slice(edit.start, edit.end), edit.source)) throw new Error("Unexpected rendering edit input");
        updated.splice(edit.start, edit.end - edit.start, ...edit.fixed);
    }
    return updated;
}

const result = {};
for (const {id, scope, codec, url, xml, first, last, counts, edits} of specifications) {
    const slug = id.toLowerCase().replaceAll(".", "-");
    const source = load(slug + "-applied-notice-reference");
    const fixed = load(slug + "-spdx-3290-text");
    const metadata = load(slug + (xml ? "-spdx-3290-xml" : "-spdx-3290-detail"));
    const detail = xml ? null : JSON.parse(metadata.source_text);
    const fixedText = fixed.source_text.replace(/\s+/g, " ");
    const start = fixedText.toLowerCase().indexOf(first.toLowerCase());
    const endAfter = id === "Interbase-1.0" ? fixedText.indexOf("II.3. Product Names.", start) : start;
    const end = fixedText.toLowerCase().indexOf(last.toLowerCase(), endAfter);
    if (start < 0 || endAfter < start || end < endAfter) throw new Error("Missing fixed notice boundary");
    const observed = words(visibleHtml(scopedDocument(source, scope, codec)));
    const expected = words(fixedText.slice(start, end + last.length));
    result[id] = {
        fixedRelease,
        exactSource: source.url === url,
        correctReleaseRecord: xml ? metadata.source_text.includes('licenseId="' + id + '"') &&
            metadata.source_text.includes("<text>") : detail.licenseId === id &&
            detail.isDeprecatedLicenseId === false && detail.licenseText.trimEnd() === fixed.source_text.trimEnd(),
        exactScope: source.ranges.some(range =>
            range.start === scope.start && range.end === scope.end && range.sha256 === scope.sha256),
        tokenCounts: [observed.length, expected.length],
        normalizedMatch: same([observed.length, expected.length], counts) &&
            same(withRenderingEdits(observed, edits), expected),
        alteredControlRejected: !same(withRenderingEdits(["unrelated", ...observed.slice(1)], edits), expected),
    };
}
text("NOTICE-OBSERVATION " + JSON.stringify(result));
