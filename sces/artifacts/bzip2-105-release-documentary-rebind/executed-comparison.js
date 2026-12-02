const spec = [{"commit":"a1d78c550180bde11af6c559a01721c962f9f231","comparison":"bounded-release-notice","detail":"bzip2-1-0-5-spdx-3290-text","identifier":"bzip2-1.0.5/release-LICENSE","source":"bzip2-1-0-5-release-license","tag":"bzip2-1-0-5-upstream-release-tag"}][0];
const source = load(spec.source).source_text;
const fixed = load(spec.detail).source_text;
const tag = JSON.parse(load(spec.tag).source_text);
const release = JSON.parse(load("spdx-3290-data-release-tag").source_text);
const sourceStart = source.indexOf("Redistribution and use");
const sourceStop = source.indexOf("\n\nJulian Seward", sourceStart);
const fixedStart = fixed.indexOf("Redistribution and use");
const fixedStop = fixed.indexOf("\nPATENTS:", fixedStart);
const selected = source.slice(sourceStart, sourceStop);
const labels = Array.from(selected.matchAll(/^([1-4])\. /gm), match => match[1]);
const words = value => value.toLowerCase().match(/[a-z0-9]+/g) ?? [];
const left = words(selected.replace(/^[1-4]\. /gm, ""));
const right = words(fixed.slice(fixedStart, fixedStop));
const same = (a, b) => a.length === b.length && a.every((word, i) => word === b[i]);
text("NOTICE-OBSERVATION " + JSON.stringify({
    [spec.identifier]: {
        releasePin: release.tag === "v3.29.0" && release.object.sha === "31ba1a50e5397e00a304dbadc76531740e89ee48",
        releaseCommit: tag.name === "bzip2-1.0.5" && tag.target === spec.commit &&
            tag.commit.id === spec.commit && tag.commit.author_name === "Julian Seward",
        normalizedMatch: same(left, right),
        alteredControlRejected: !same(["incorrect", ...left.slice(1)], right),
        exactSourceBounds: sourceStart === 226 && sourceStop === 1742 && fixedStart >= 0 && fixedStop > fixedStart,
        expectedCount: left.length === 231 && right.length === 231,
        numberingVerified: labels.join("") === "1234",
        distinctScopes: source.slice(0, sourceStart).includes("Julian R Seward") &&
            source.slice(sourceStop).includes("bzip2/libbzip2 version 1.0.5 of 10 December 2007") &&
            !source.includes("PATENTS:") && fixed.slice(fixedStop).includes("I cannot give any guarantee"),
        tokenCounts: [left.length, right.length],
    },
}));
