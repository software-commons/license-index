const specs = [{"commit":"7da63cd80fa13606e17b29f3a79dc0b00e809ef0","detail":"ruby-spdx-3290-text","fixedRange":[0,2137],"history":"ruby-release-history","identifier":"Ruby","measure":2082,"normalization":"whitespace","source":"ruby-publisher-document","sourceDigest":"5572bf03c3c8c4770e8153038f5f54faad9c3db9900864a7c82a19de4434d74b","sourceRange":[208,2503],"tag":"v1_9_3_0"},{"commit":"9f6deaa6888a423720b4b127b5314f0ad26cc2e6","detail":"ruby-pty-spdx-3290-text","fixedRange":[0,497],"history":null,"identifier":"Ruby-pty","measure":494,"normalization":"c-comment-stars","source":"ruby-pty-publisher-document","sourceDigest":"2235446ab716c098cdfe1cf3066070cf0817c0ebe20bb4f177704b026386d9e9","sourceRange":[21356,21877],"tag":null},{"commit":"545890576542e4be630df8772654b99bd0306f62","detail":"erlpl-1-1-spdx-3290-text","fixedRange":[0,13958],"history":"erlpl-1-1-release-history","identifier":"ErlPL-1.1","measure":13874,"normalization":"whitespace","source":"erlpl-1-1-publisher-document","sourceDigest":"47f239b6986d0d6f470a66b93e5489bde67642ed3426ed3216cc02cdfc2c896c","sourceRange":[0,14064],"tag":"OTP-17.5"}];
const release = JSON.parse(load("spdx-3290-tag").source_text);
const releasePin = release.tag === "v3.29.0" && release.object.sha === "31ba1a50e5397e00a304dbadc76531740e89ee48";
const words = body => body.toLowerCase().match(/[\p{L}\p{N}]+/gu) ?? [];
const asciiWhitespace = body => body.replace(/[ \t\r\n\f\v]+/gu, " ").replace(/^ | $/gu, "");
function decodeAsciiBlob(data) {
    const alphabet = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/";
    let bits = 0, width = 0, value = "";
    for (const ch of data.replace(/\s|=/gu, "")) {
        const index = alphabet.indexOf(ch);
        if (index < 0) throw new Error("Invalid base64 in publisher object");
        bits = (bits << 6) | index;
        width += 6;
        if (width >= 8) {
            width -= 8;
            const byte = (bits >>> width) & 255;
            if (byte > 127) throw new Error("Unexpected non-ASCII publisher byte");
            value += String.fromCharCode(byte);
        }
    }
    return value;
}
const result = {};
for (const spec of specs) {
    const sourceText = load(spec.source).source_text;
    const history = spec.history ? JSON.parse(load(spec.history).source_text) : null;
    const blob = spec.tree ? JSON.parse(sourceText) : null;
    const raw = blob ? decodeAsciiBlob(blob.content) : sourceText;
    const source = raw.slice(...spec.sourceRange);
    const fixed = load(spec.detail).source_text.slice(...spec.fixedRange);
    const stripSleepycat = (body, isSource) => asciiWhitespace(isSource
        ? body.replace(/^[ \t]*(?:\/\*|\*\/)[ \t]*$/gmu, "").replace(/^[ \t]*\*[ \t]*/gmu, "")
            .replace(/^[ \t]*[1-3]\.[ \t]+/gmu, "")
        : body.replace(/^[ \t]*-[ \t]+/gmu, ""));
    const canonical = spec.normalization === "copyright-tokens" ?
        body => words(body.replace(/\(C\)/giu, "©")).join("\u001f") :
        spec.normalization === "whitespace" ? asciiWhitespace :
        spec.normalization === "c-comment-stars" ? body => asciiWhitespace(body.replace(/^[ \t]*\*[ \t]?/gmu, "")) :
        spec.normalization === "markdown-bullets" ? body => asciiWhitespace(body.replace(/^[ \t]*\*[ \t]+/gmu, "")) :
        spec.normalization === "sleepycat-presentation" ? stripSleepycat : body => body;
    const tree = spec.tree ? JSON.parse(load(spec.tree).source_text) : null;
    const releaseReadme = spec.readme ? load(spec.readme).source_text : null;
    const sourcePin = releaseReadme !== null ? history.sha === spec.commit &&
        history.message.includes("Berkeley DB 3.0.55 (1999-11-15)") &&
        releaseReadme.includes("This is version 3.0.55 of Berkeley DB from Sleepycat Software.") :
        history === null ? load(spec.source).sha256 === spec.sourceDigest : spec.tag ?
        (history.tag ?? history.name ?? history.ref?.slice("refs/tags/".length)) === spec.tag &&
            (history.object?.sha ?? history.commit?.sha) === spec.commit :
        history.sha === spec.commit && history.committer.date.startsWith("2026-11-24");
    result[spec.identifier] = {
        releasePin,
        sourcePin,
        normalizedMatch: canonical(source, true) === canonical(fixed, false),
        alteredControlRejected: canonical("invalid " + source, true) !== canonical(fixed, false),
        exactBlob: tree === null || (tree.sha === spec.commit && blob.sha === spec.blob && blob.size === raw.length &&
            tree.tree.some(entry => entry.path === "COPYING" && entry.sha === blob.sha && entry.size === blob.size)),
        expectedCount: canonical(source, true).length === spec.measure || (spec.normalization === "copyright-tokens" &&
            canonical(source, true).split("\u001f").length === spec.measure),
        tokenCounts: [words(canonical(source, true)).length, words(canonical(fixed, false)).length],
    };
}
text("NOTICE-OBSERVATION " + JSON.stringify(result));
