const specifications = [{"count":257,"id":"BSD-3-Clause-No-Nuclear-License","scope":{"end":1712,"sha256":"0f1ba5efe00f3de3914b7a826f0f2002f62b8ebe507770462014914ba9b2473f","start":0},"shape":"sun","url":"https://raw.githubusercontent.com/ome/openmicroscopy/aa2006e6c887ed018d1c5138662d01ab921235eb/lib/licenses/tablelayout.txt"},{"count":138,"id":"MIT-0","scope":{"end":916,"sha256":"76fbad0c242302aa8c09159cc637c7f8e3e739a105408c726877ec02c45af231","start":58},"shape":"grant-both","url":"https://raw.githubusercontent.com/aws/mit-0/feadea429356d82c9bc82cce0c76894892683c3b/MIT-0"},{"count":258,"id":"MIT-Click","scope":{"end":1695,"sha256":"bc2e9c8b6ccbdff1223ef1fe8866814934707ebfe230a3cdd7016e40a6335ca2","start":0},"shape":"whole","url":"https://raw.githubusercontent.com/kohler/t1utils/744c3d63d576f2fbef7eb960c56e373cd0170c72/LICENSE"},{"count":193,"id":"MIT-Festival","scope":{"end":1983,"sha256":"cec03d386fb71307962493c2ff079a573e7f7cffc94ad6284ecc43174007b275","start":373},"shape":"edinburgh","url":"https://raw.githubusercontent.com/festvox/speech_tools/63ff01938f81443f5a294bc5f9ea6ac6ab38f6b0/COPYING"},{"count":203,"id":"MIT-Khronos-old","scope":{"end":1305,"sha256":"fbeaca472f4f70e276dd1106ca5097435967a22ad6c1d8200aef7ad9f70aaf3f","start":0},"shape":"whole","url":"https://raw.githubusercontent.com/KhronosGroup/SPIRV-Cross/78b75e2d99ccf038fd525ba1effad3ebe7b6aeb4/LICENSES/LicenseRef-KhronosFreeUse.txt"},{"count":219,"id":"MIT-STK","scope":{"end":1364,"sha256":"342901da98ec7c044426f3d1c2e1b8dd2ac79001e0916b49c2cf71b158b13aa5","start":0},"shape":"whole","url":"https://raw.githubusercontent.com/thestk/stk/6aacd357d76250bb7da2b1ddf675651828784bbc/LICENSE"},{"count":176,"id":"MIT-feh","scope":{"end":1192,"sha256":"f2b9ea3f7d5867c8525d7d8104d30ef179f00ee7e2a718a7ad23ec22c9c6ac36","start":86},"shape":"grant-source","url":"https://raw.githubusercontent.com/derf/feh/4852b6f8b47f2b31be2b46851b43ab772defdefa/COPYING"}];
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
