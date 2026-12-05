const source = key => load(key);
const body = key => source(key).source_text;
const json = key => JSON.parse(body(key));
const words = value => value.toLowerCase().match(/[\p{L}\p{N}]+/gu) ?? [];
const same = (a, b) => a.length === b.length && a.every((word, index) => word === b[index]);
const spdx = json("spdx-3290-data-release-tag");
const tag = json("webm-libvpx-v1-15-0-tag");
const notice = source("google-patent-webm-applied-notice-reference");
const fixed = body("google-patent-webm-spdx-3290-text");
const detail = json("google-patent-webm-spdx-3290-detail");
const copyright = source("webm-libvpx-copyright-notice");
const application = source("webm-libvpx-source-header");
const expected = words(fixed);
const observed = words(notice.source_text);
const prefix = "https://raw.githubusercontent.com/webmproject/libvpx/" + tag.object.sha + "/";
const result = {
    fixedRelease: spdx.tag === "v3.29.0" && spdx.object.sha === "31ba1a50e5397e00a304dbadc76531740e89ee48",
    correctDetail: detail.licenseExceptionId === "Google-Patent-WebM" && detail.isDeprecatedLicenseId === false &&
        detail.licenseExceptionText.trimEnd() === fixed.trimEnd(),
    exactReleaseBinding: tag.tag === "v1.15.0" && tag.object.type === "commit" &&
        tag.object.sha === "9f9b7e9ba2eb9d01640a9e69a3d655866265cf7f" &&
        notice.url === prefix + "PATENTS" && copyright.url === prefix + "LICENSE" &&
        application.url === prefix + "webmenc.cc",
    companionDocuments: /BSD-style license[\s\S]+in the LICENSE file[\s\S]+additional intellectual property rights grant[\s\S]+in the file PATENTS/.test(application.source_text) &&
        copyright.source_text.includes("Google") && copyright.source_text.includes("WebM Project"),
    tokenCounts: [observed.length, expected.length],
    normalizedMatch: expected.length === 215 && same(observed, expected),
    alteredControlRejected: !same(words(notice.source_text.replace("constitute direct", "constitutes direct")), expected),
};
text("NOTICE-OBSERVATION " + JSON.stringify({"Google-Patent-WebM": result}));
