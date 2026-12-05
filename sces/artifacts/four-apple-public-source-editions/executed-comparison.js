const specifications = [{"counts":[3221,3220],"expected":3221,"id":"APSL-1.0","scope":{"end":19408,"sha256":"86fb9f6fbab9695cae9585c27178ebbdee411c8ada081c7a25da3ab82a76ced8","start":0},"url":"https://web.archive.org/web/20071001101346id_/http://www.opensource.apple.com/apsl/1.0.txt"},{"counts":[3275,3275],"expected":3275,"id":"APSL-1.1","scope":{"end":19930,"sha256":"359a21ed59e82096455398ea10c5bc8c3ff28e7acf7935b77751d70e3630fc95","start":0},"url":"https://raw.githubusercontent.com/apple-oss-distributions/IOSerialFamily/ed4bc21ffe5d80594cc3771ac6527ea62d50dc45/APPLE_LICENSE"},{"counts":[3214,3213],"expected":3213,"id":"APSL-1.2","scope":{"end":19674,"sha256":"addd5652908b2add7ba13bda59afa667580fa5732d41a4b65d2ce33bec6c5cb3","start":0},"url":"https://raw.githubusercontent.com/apple-oss-distributions/hfs/88aa2721f6cea15b541676d0b375531980217d21/APPLE_LICENSE"},{"counts":[3273,3273],"expected":3273,"id":"APSL-2.0","scope":{"end":23680,"sha256":"275ad8715cdea42bdb2cc3355df0c3572f4e19657063d220b068c3ab32e4925b","start":3274},"url":"https://opensource.apple.com/apsl/"}];
const release = JSON.parse(load("spdx-3290-data-release-tag").source_text);
const fixedRelease = release.tag === "v3.29.0" &&
    release.object.sha === "31ba1a50e5397e00a304dbadc76531740e89ee48";
const words = text => text.toLowerCase().match(/[\p{L}\p{N}]+/gu) ?? [];
const same = (a, b) => a.length === b.length && a.every((word, i) => word === b[i]);

function renderTemplate(text) {
    const pre = text.match(/<pre[^>]*>([\s\S]*?)<\/pre>/u)?.[1];
    if (!pre) throw new Error("Missing preformatted license block");
    return pre.replace(/<[^>]*>/gu, "").replace(/&(#x[0-9a-f]+|#[0-9]+);/giu, (_, number) =>
        String.fromCodePoint(number[1].toLowerCase() === "x" ? parseInt(number.slice(2), 16) : Number(number.slice(1))));
}

const result = {};
for (const {id, scope, url, counts, expected} of specifications) {
    const slug = id.toLowerCase().replaceAll(".", "-");
    const source = load(slug + "-applied-notice-reference");
    const fixed = load(slug + "-spdx-3290-text").source_text;
    const xml = load(slug + "-spdx-3290-xml").source_text;
    const license = xml.match(/<license\b[^>]*>/u)?.[0] ?? "";
    const rawPublisher = id === "APSL-2.0" ? renderTemplate(source.source_text) : source.source_text;
    let publisher = rawPublisher;
    let indexed = fixed;
    let exactAdjustments = true;
    if (id === "APSL-1.0") {
        const join = /(\bsubject )ofa\b/giu;
        exactAdjustments = [...fixed.matchAll(join)].length === 1;
        indexed = fixed.replace(join, (_, prefix) => prefix + "of a");
    }
    if (id === "APSL-1.2") {
        const adjustments = [
            [/^Version 1\.2 January 4, 2001\b/gimu, "Ver. 1.2"],
            [/\bthetermination\b/giu, "the termination"],
            [/\blawsof\b/giu, "laws of"],
        ];
        for (const [pattern, replacement] of adjustments) {
            exactAdjustments &&= [...publisher.matchAll(pattern)].length === 1;
            publisher = publisher.replace(pattern, replacement);
        }
    }
    const [observed, reference] = [words(publisher), words(indexed)];
    const [rawObserved, rawReference] = [words(rawPublisher), words(fixed)];
    const documentaryControls = id !== "APSL-2.0" ||
        /\bJanuary 2007\b/u.test(publisher) && /\bno other\s+changes\b/u.test(publisher);
    result[id] = {
        fixedRelease,
        exactSource: source.url === url,
        correctReleaseRecord: license.includes('licenseId="' + id + '"') &&
            license.includes('name="Apple Public Source License ' + id.slice(5) + '"') && xml.includes("<text>"),
        exactScope: exactAdjustments && documentaryControls && source.ranges.some(range =>
            range.start === scope.start && range.end === scope.end && range.sha256 === scope.sha256),
        tokenCounts: [observed.length, reference.length],
        normalizedMatch: observed.length === expected && rawObserved.length === counts[0] &&
            rawReference.length === counts[1] && same(observed, reference),
        alteredControlRejected: !same(["unrelated", ...observed.slice(1)], reference) &&
            (counts[0] === counts[1] || !same(rawObserved, rawReference)),
    };
}
text("NOTICE-OBSERVATION " + JSON.stringify(result));

