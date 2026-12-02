const specs = [{"baseAnchor":"The above copyright notice and this permission notice shall be included in all copies","commit":"2eb363297b24cd71a68ccfb20ff755430f17e60f","detail":"fmt-exception-spdx-3290-text","fixedRange":[0,336],"history":null,"identifier":"fmt-exception","measure":336,"normalization":"bytes","source":"fmt-exception-publisher-document","sourceDigest":"07580f2a3b35709ce703d523f447b242f6dfec7582a8c0df102c7fa2849375f8","sourceRange":[1095,1431],"tag":null},{"baseAnchor":"THE HARBOUR PROJECT LIBRARY LICENSE","commit":"a7e5dd2b8c6b53d44c69b351f5fddf9c87854ada","detail":"harbour-exception-spdx-3290-text","fixedRange":[0,1199],"history":"harbour-exception-release-history","identifier":"harbour-exception","measure":1199,"normalization":"bytes","source":"harbour-exception-publisher-document","sourceDigest":"a9fe6deb24f0d29dfee442b6b6864d0ca30e7fefdffce331a0c1522d4b2c3095","sourceRange":[1903,3102],"tag":"v3.2.0"},{"baseAlias":"mxml-exception-base-file","baseAnchor":"Apache License Version 2.0, January 2004","commit":"804c4f4d922e4ca240ce2cad3ec7bc5d00c08691","detail":"mxml-exception-spdx-3290-text","fixedRange":[0,702],"history":"mxml-exception-release-history","identifier":"mxml-exception","measure":702,"normalization":"bytes","source":"mxml-exception-publisher-document","sourceDigest":"1a8211d31b64f0becb4d1e7337d1c3efacd3582684881d72181875c1bd4bc9fc","sourceRange":[0,702],"tag":"v4.0.3"},{"baseAlias":"polyparse-exception-base-file","baseAnchor":"GNU LESSER GENERAL PUBLIC LICENSE Version 2.1, February 1999","commit":"polyparse-1.13","detail":"polyparse-exception-spdx-3290-text","fixedRange":[0,419],"history":null,"identifier":"polyparse-exception","measure":419,"normalization":"bytes","source":"polyparse-exception-publisher-document","sourceDigest":"47f06aa0700ecd97be2fa55c2ac83c132671de27ae67e633df4d219a9ddd18e8","sourceRange":[610,1029],"tag":null}];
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
    const contextText = spec.baseAlias ? load(spec.baseAlias).source_text : raw.slice(0, spec.sourceRange[0]);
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
        baseContextMatches: !spec.baseAnchor || asciiWhitespace(contextText).includes(spec.baseAnchor),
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
