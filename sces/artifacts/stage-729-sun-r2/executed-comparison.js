const specifications = [{"count":257,"id":"BSD-3-Clause-No-Nuclear-License","scope":{"end":1712,"sha256":"0f1ba5efe00f3de3914b7a826f0f2002f62b8ebe507770462014914ba9b2473f","start":0},"shape":"sun","url":"https://raw.githubusercontent.com/ome/openmicroscopy/aa2006e6c887ed018d1c5138662d01ab921235eb/lib/licenses/tablelayout.txt"}];
const body = key => load(key).source_text;
const json = key => JSON.parse(body(key));
const release = json("spdx-3290-data-release-tag");
const fixedRelease = release.tag === "v3.29.0" && release.object.sha === "31ba1a50e5397e00a304dbadc76531740e89ee48";
const words = value => value.toLowerCase().replace(/©/gu, "(c)").match(/[\p{L}\p{N}]+/gu) ?? [];
const same = (a, b) => a.length === b.length && a.every((word, i) => word === b[i]);
const grant = "Permission is hereby granted";
const markers = {
    "MIT-Click": "name and trademarks of copyright holders",
    "MIT-feh": "documentation and acknowledgment",
    "MIT-Festival": "permission",
    "MIT-Khronos-old": "associated documentation files the materials",
    "MIT-STK": "the synthesis toolkit",
};
function fromGrant(value) {
    const start = value.indexOf(grant);
    if (start < 0) throw new Error("Missing license grant");
    return value.slice(start);
}
const result = {};
for (const {id, url, count, shape, scope} of specifications) {
    const slug = id.toLowerCase();
    const applied = load(slug + "-applied-notice-reference");
    const detail = json(slug + "-spdx-3290-detail");
    const fixed = body(slug + "-spdx-3290-text");
    const raw = applied.source_text;
    let source = raw;
    let fixedTerms = fixed;
    let context;
    let control = true;
    if (shape === "sun") {
        const tag = json("ome-5-2-5-annotated-tag");
        context = tag.tag === "v5.2.5" && tag.object.type === "commit" &&
            applied.url.includes("/" + tag.object.sha + "/") &&
            raw.includes("Copyright 1994-2009 Sun Microsystems") &&
            raw.includes("not designed, licensed or intended") && /^\s*\* Redistribution/mu.test(fixed);
        control = !same(words(raw.replace("licensed or intended", "intended")), words(fixedTerms));
    } else if (shape === "grant-both") {
        source = fromGrant(raw);
        fixedTerms = fromGrant(fixed);
        const publisherHeader = raw.slice(0, raw.indexOf(grant));
        const fixedHeader = fixed.slice(0, fixed.indexOf(grant));
        context = publisherHeader.includes("<copyright holders>") && fixedHeader.toLowerCase().includes("<copyright holder>") &&
            !/condition|notice/iu.test(source.slice(0, source.indexOf("THE SOFTWARE IS PROVIDED")));
        control = !same(words(raw), words(fixed));
    } else {
        if (shape === "grant-source") source = fromGrant(raw);
        if (shape === "edinburgh") source = raw.split(/\r?\n/u).slice(8, 31).join("\n");
        context = words(source).join(" ").includes(markers[id]);
        if (id === "MIT-Khronos-old") {
            const advisory = "modifications to this file may mean it no longer accurately reflects khronos standards";
            context = context && words(source).join(" ").includes(advisory) && words(fixed).join(" ").includes(advisory);
        }
        if (shape === "edinburgh") {
            context = context && [1, 2, 3, 4].every(number => new RegExp("^\\s*" + number + "[.)]", "mu").test(source));
        }
    }
    const observed = words(source);
    const expected = words(fixedTerms);
    result[id] = {
        fixedRelease,
        exactSource: applied.url === url,
        correctDetail: detail.licenseId === id && detail.isDeprecatedLicenseId === false &&
            detail.licenseText.trimEnd() === fixed.trimEnd(),
        exactScope: context && applied.ranges.some(range =>
            range.start === scope.start && range.end === scope.end && range.sha256 === scope.sha256),
        tokenCounts: [observed.length, expected.length],
        normalizedMatch: expected.length === count && same(observed, expected),
        alteredControlRejected: control && !same(["unrelated", ...observed.slice(1)], expected),
    };
}
text("NOTICE-OBSERVATION " + JSON.stringify(result));
