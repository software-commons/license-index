const specifications = [{"byteMatch":false,"codec":"utf8","count":1110,"id":"Arphic-1999","kind":"license","scope":{"end":6959,"sha256":"ba74a961aaa5fa7e73dc67276df2781ba405da2cb30c52c9d9eee9c200d4d11e","start":0},"selector":[],"url":"https://ftp.gnu.org/gnu/non-gnu/chinese-fonts-truetype/LICENSE"},{"byteMatch":false,"codec":"latin1","count":952,"id":"FTL","kind":"license","scope":{"end":6743,"sha256":"d2788ee8fbc30cda3f8237a4ce78a3c0c12ea8af0525b1bd2cd21d38442a38b2","start":0},"selector":[],"url":"https://raw.githubusercontent.com/freetype/freetype/f1e96066a63c97ebc99ab845718327a277d74442/docs/FTL.TXT"},{"byteMatch":false,"codec":"utf8","count":72,"id":"PS-or-PDF-font-exception-20170817","kind":"exception","scope":{"end":440,"sha256":"772b1b47eead8722156abaed483154e1dd1137e7035290550cea6444192a2e3f","start":0},"selector":[],"url":"https://raw.githubusercontent.com/ArtifexSoftware/urw-base35-fonts/65962e27febc3883a17e651cdb23e783668c996f/LICENSE"},{"byteMatch":true,"codec":"utf8","count":741,"id":"Ubuntu-font-1.0","kind":"license","scope":{"end":4673,"sha256":"2f0015108d68627bd788d313f529c21ff4da2c2c42a5e1f3883acc83480f9002","start":0},"selector":[],"url":"https://assets.ubuntu.com/v1/81e5605d-ubuntu-font-licence-1.0.txt"},{"byteMatch":false,"codec":"utf8","count":90,"id":"Wsuipa","kind":"license","scope":{"end":562,"sha256":"b4b3f94ccda959da7b3ebdde842c4bc7e397730dd26063c93ade1c461bfbd69f","start":29},"selector":["This file was added by Clea F. Rees","is Dean Guenther."],"url":"https://ftp.rrze.uni-erlangen.de/ctan/fonts/wsuipa/LICENCE-wsuipa.txt"},{"byteMatch":false,"codec":"utf8","count":31,"id":"mplus","kind":"license","scope":{"end":317,"sha256":"8870672ac167581691123cd5c6d3f812712942d4be57f3e314c714c02d09f726","start":99},"selector":["These fonts are free softwares.","THESE FONTS ARE PROVIDED \"AS IS\" WITHOUT WARRANTY."],"url":"https://raw.githubusercontent.com/chrissimpkins/codeface/40538ae5ffee793c98355b2c03c30130aed51932/fonts/mplus2m/license.txt"}];
const release = JSON.parse(load("spdx-3290-data-release-tag").source_text);
const fixedRelease = release.tag === "v3.29.0" &&
    release.object.sha === "31ba1a50e5397e00a304dbadc76531740e89ee48";
const words = value => value.toLowerCase().match(/[\p{L}\p{N}]+/gu) ?? [];
const same = (a, b) => a.length === b.length && a.every((word, i) => word === b[i]);

function decodeLatin1(source) {
    const encoded = source.body_base64;
    if (source.body_encoding !== "base64" || !/^[A-Za-z0-9+/]+={0,2}$/u.test(encoded) ||
        encoded.length % 4 !== 0) throw new Error("Expected complete original bytes");
    const alphabet = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/";
    let bits = 0;
    let buffer = 0;
    let text = "";
    for (const character of encoded.replace(/=+$/u, "")) {
        buffer = (buffer << 6) | alphabet.indexOf(character);
        bits += 6;
        if (bits < 8) continue;
        bits -= 8;
        text += String.fromCharCode((buffer >>> bits) & 255);
    }
    if (text.length !== source.bytes) throw new Error("Original byte count differs");
    return text;
}

const result = {};
for (const {id, scope, url, kind, count, selector, codec, byteMatch} of specifications) {
    const slug = id.toLowerCase().replaceAll(".", "-");
    const source = load(slug + "-applied-notice-reference");
    const fixed = load(slug + "-spdx-3290-text");
    const detail = JSON.parse(load(slug + "-spdx-3290-detail").source_text);
    const field = kind === "exception" ? "licenseException" : "license";
    let text = codec === "latin1" ? decodeLatin1(source) : source.source_text;
    let complete = scope.start === 0 && scope.end === source.bytes;
    if (selector.length > 0) {
        const [first, last] = selector;
        const start = text.indexOf(first);
        const end = text.indexOf(last, start);
        if (start < 0 || end < start) throw new Error("Missing notice boundary");
        text = text.slice(start, end + last.length);
        complete = true;
    }
    const observed = words(text);
    const expected = words(fixed.source_text);
    result[id] = {
        fixedRelease,
        exactSource: source.url === url,
        correctReleaseRecord: detail[field + "Id"] === id &&
            detail[field + "Text"].trimEnd() === fixed.source_text.trimEnd(),
        exactScope: complete && (!byteMatch || source.sha256 === fixed.sha256 && source.bytes === fixed.bytes &&
            source.source_text === fixed.source_text) && source.ranges.length === 1 && source.ranges.some(range =>
            range.start === scope.start && range.end === scope.end && range.sha256 === scope.sha256),
        tokenCounts: [observed.length, expected.length],
        normalizedMatch: expected.length === count && same(observed, expected),
        alteredControlRejected: !same(["unrelated", ...observed.slice(1)], expected),
    };
}
text("NOTICE-OBSERVATION " + JSON.stringify(result));

