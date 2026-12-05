const specifications = [{"counts":[633,633],"deprecated":false,"encoding":"utf8","id":"CNRI-Jython","lines":[104,172],"scope":{"end":8710,"sha256":"bcbb1b9b385884063a7d71765f939a75958dc3d4d9eba7afe72c42dd6d906c4d","start":4526},"shape":"lines","url":"https://raw.githubusercontent.com/jython/jython/3f256f4a79c828d8f1a3f3b95cad8c55ba1ddd0b/LICENSE.txt"},{"counts":[506,505],"deprecated":false,"encoding":"cp1252","id":"CNRI-Python","lines":[],"scope":{"end":3768,"sha256":"6964750a4bdd37372684a2d7d63f55f5137f7ec160ad3bc3098e6e1888bcb28d","start":624},"shape":"numbered-html","url":"https://www.handle.net/python_licenses/python1.6beta8-5-2000.html"},{"counts":[613,612],"deprecated":false,"encoding":"utf8","id":"CNRI-Python-GPL-Compatible","lines":[],"scope":{"end":4242,"sha256":"116d9d0e5a3ed358262219dc55f9fe0092c4e011ef6aeb2f13de8ed09f0e00c2","start":368},"shape":"numbered-html","url":"https://www.handle.net/python_licenses/python1.6.1-2-23-01.html"},{"counts":[386,386],"deprecated":false,"encoding":"utf8","id":"PSF-2.0","lines":[62,109],"scope":{"end":5343,"sha256":"7603f8e3aa6dbca9d99406e47794a64bff6f0725e4189a81ee809367d3a3c9e7","start":2871},"shape":"lines","url":"https://raw.githubusercontent.com/python/cpython/fa919fdf2583bdfead1df00e842f24f30b2a34bf/LICENSE"},{"counts":[1473,1473],"deprecated":false,"encoding":"utf8","id":"Python-2.0","lines":[],"scope":{"end":13876,"sha256":"619ca405894e73694cb0bafc22c41067cb8b770174de2d4b2d10400c5f64527f","start":0},"shape":"osi-content","url":"https://opensource.org/wp-json/wp/v2/license/409"},{"counts":[1560,1560],"deprecated":false,"encoding":"utf8","id":"Python-2.0.1","lines":[73,265],"scope":{"end":13190,"sha256":"1d165c0d255094285fe6ce754b431b9efc1e7df547db4aed5c3b3d082e5d5aaa","start":3274},"shape":"lines","url":"https://raw.githubusercontent.com/python/cpython/deaf509e8fc6e0363bd6f26d52ad42f976ec42f2/LICENSE"}];
const body = key => load(key).source_text;
const json = key => JSON.parse(body(key));
const release = json("spdx-3290-data-release-tag");
const fixedRelease = release.tag === "v3.29.0" &&
    release.object.sha === "31ba1a50e5397e00a304dbadc76531740e89ee48";
const words = value => value.toLowerCase().match(/[\p{L}\p{N}]+/gu) ?? [];
const same = (a, b) => a.length === b.length && a.every((word, i) => word === b[i]);

function decodeBeta(source) {
    const encoded = source.body_base64;
    if (source.body_encoding !== "base64" || !/^[A-Za-z0-9+/]+={0,2}$/u.test(encoded) ||
        encoded.length % 4 !== 0) throw new Error("Expected the complete publisher bytes");
    const alphabet = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/";
    let count = 0;
    let bits = 0;
    let buffer = 0;
    let text = "";
    for (const character of encoded.replace(/=+$/u, "")) {
        buffer = (buffer << 6) | alphabet.indexOf(character);
        bits += 6;
        if (bits < 8) continue;
        bits -= 8;
        const byte = (buffer >>> bits) & 255;
        if (byte > 127 && byte !== 146) throw new Error("Unexpected non-ASCII publisher byte");
        text += byte === 146 ? "\u2019" : String.fromCharCode(byte);
        count++;
    }
    if (count !== source.bytes) throw new Error("Publisher byte count differs");
    return text;
}

function stripTags(value) {
    return value.replace(/<[^>]*>/gu, " ").replace(/&(nbsp|#[0-9]+|#x[0-9a-f]+);/giu, (_, key) =>
        key.toLowerCase() === "nbsp" ? " " : String.fromCodePoint(
            key[1].toLowerCase() === "x" ? parseInt(key.slice(2), 16) : Number(key.slice(1))));
}

function agreement(value) {
    const start = value.search(/\b1\.\s+This LICENSE AGREEMENT/iu);
    if (start < 0) throw new Error("Missing numbered agreement");
    return value.slice(start).split(/\bACCEPT BUTTON\b|[\r\n ]+ACCEPT\s*$/iu, 1)[0];
}

const result = {};
for (const {id, url, counts, scope, shape, lines, encoding, deprecated} of specifications) {
    const slug = id.toLowerCase().replaceAll(".", "-");
    const applied = load(slug + "-applied-notice-reference");
    const source = encoding === "cp1252" ? decodeBeta(applied) : applied.source_text;
    const detail = json(slug + "-spdx-3290-detail");
    const fixed = body(slug + "-spdx-3290-text");
    let observed;
    let expected = fixed;
    let exactScope = true;
    if (shape === "lines") {
        const [first, last] = lines;
        observed = source.split(/\r\n|\r|\n/u).slice(first - 1, last).join("\n");
    } else if (shape === "numbered-html") {
        const match = source.match(/<P>1\.\s+This LICENSE AGREEMENT[\s\S]*?<P>8\.[\s\S]*?<\/P>/iu);
        if (!match) throw new Error("Missing numbered HTML scope");
        observed = agreement(stripTags(match[0]));
        expected = agreement(fixed);
    } else {
        const page = JSON.parse(source);
        exactScope = page.id === 409 && page.link === "https://opensource.org/license/python-2-0" &&
            scope.start === 0 && scope.end === applied.bytes && page.content.protected === false;
        observed = stripTags(page.content.rendered);
        expected = fixed.split(/\r\n|\r|\n/u).slice(2).join("\n");
    }
    const before = words(observed);
    const want = words(expected);
    let adjusted = observed;
    if (id === "CNRI-Python") {
        const possessive = /\bCNRI\u2019s\b/giu;
        const compactOr = /\b6b1or\b/giu;
        const compactWill = /\b6b1will\b/giu;
        exactScope = [...observed.matchAll(possessive)].length === 3 &&
            [...observed.matchAll(compactOr)].length === 1 && [...observed.matchAll(compactWill)].length === 1;
        adjusted = observed.replace(possessive, "CNRIs").replace(compactOr, "6b1 or").replace(compactWill, "6b1 will");
    }
    if (id === "CNRI-Python-GPL-Compatible") {
        const copyright = /\bCopyright\s*\(c\)/giu;
        exactScope = [...observed.matchAll(copyright)].length === 1;
        adjusted = observed.replace(copyright, "Copyright");
    }
    const got = words(adjusted);
    result[id] = {
        fixedRelease,
        exactSource: applied.url === url,
        correctReleaseRecord: detail.licenseId === id && detail.isDeprecatedLicenseId === deprecated &&
            detail.licenseText === fixed,
        exactScope: exactScope && applied.ranges.some(range =>
            range.start === scope.start && range.end === scope.end && range.sha256 === scope.sha256),
        tokenCounts: [before.length, want.length],
        normalizedMatch: before.length === counts[0] && want.length === counts[1] && same(got, want),
        alteredControlRejected: !same(["unrelated", ...got.slice(1)], want) &&
            (adjusted === observed || !same(before, want)),
    };
}
text("NOTICE-OBSERVATION " + JSON.stringify(result));

