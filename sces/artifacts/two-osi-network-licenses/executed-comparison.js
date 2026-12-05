const specifications = [{"codec":"utf-8","counts":[5396,5396],"edits":[],"first":"Technical Pursuit Inc., All Rights Reserved.","id":"RPL-1.1","last":"rights and limitations under the Licenses.","renderedJson":true,"scope":{"end":40797,"sha256":"d4b159c288d1bdce21cf48befbb74f1e14427575909755a26fd34f79a7042f51","start":0},"url":"https://opensource.org/wp-json/wp/v2/license/412","xml":true},{"codec":"utf-8","counts":[3400,3400],"edits":[{"end":3231,"fixed":["prèsent"],"source":["prè"],"start":3230},{"end":3239,"fixed":["rèdiès"],"source":["rèè"],"start":3238}],"first":"USE OF THE SYBASE OPEN WATCOM SOFTWARE","id":"Watcom-1.0","last":"governing rights and limitations under the License.","renderedJson":true,"scope":{"end":26735,"sha256":"adec519a2dd9aa8787e29b73b94a63d688301ca2b646a767cfc0e73ceeb122c8","start":0},"url":"https://opensource.org/wp-json/wp/v2/license/417","xml":true}];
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
            if (/^#\d+$/u.test(entity)) return String.fromCodePoint(Number(entity.slice(1)));
            if (!Object.hasOwn(entities, entity)) throw new Error("Unexpected named entity " + entity);
            return entities[entity];
        });
}

function boundedTerms(content, id, first, last) {
    const text = content.replace(/\s+/g, " ");
    const start = text.toLowerCase().indexOf(first.toLowerCase());
    const endAfter = id === "Interbase-1.0" ? text.indexOf("II.3. Product Names.", start) : start;
    const end = text.toLowerCase().indexOf(last.toLowerCase(), endAfter);
    if (start < 0 || endAfter < start || end < endAfter) throw new Error("Missing license boundaries");
    return text.slice(start, end + last.length);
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
for (const {id, scope, codec, url, xml, first, last, counts, edits, renderedJson} of specifications) {
    const slug = id.toLowerCase().replaceAll(".", "-");
    const source = load(slug + "-applied-notice-reference");
    const fixed = load(slug + "-spdx-3290-text");
    const metadata = load(slug + (xml ? "-spdx-3290-xml" : "-spdx-3290-detail"));
    const detail = xml ? null : JSON.parse(metadata.source_text);
    const document = scopedDocument(source, scope, codec);
    const html = renderedJson ? JSON.parse(document).content.rendered : document;
    const visible = visibleHtml(html);
    const observed = words(renderedJson ? boundedTerms(visible, id, first, last) : visible);
    const expected = words(boundedTerms(fixed.source_text, id, first, last));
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
