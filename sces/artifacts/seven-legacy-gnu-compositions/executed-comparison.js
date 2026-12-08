const specifications = [{"count":74,"fixedScope":{"end":537,"sha256":"5501201cdb5c562d8917f4908c8676c67ae2049904984fdcb29fb59bebc5d6f9","start":56},"id":"GPL-2.0-with-GCC-exception","prefix":"insert GPL v2 license text here\n\nGCC Linking Exception","scope":{"end":482,"sha256":"2657934bffd8c59b27a38f31c4bfc4cde9137a8e0cb168e1a272bc754ab78f0e","start":0},"separate":"GCC-exception-2.0","start":"In addition to the permissions","url":"https://raw.githubusercontent.com/spdx/license-list-data/31ba1a50e5397e00a304dbadc76531740e89ee48/text/GCC-exception-2.0.txt"},{"count":266,"fixedScope":{"end":1626,"sha256":"311609164358261bc6d307fe3204b7592a23e80a75a5c90d9d3422ee218d1033","start":53},"id":"GPL-2.0-with-autoconf-exception","prefix":"insert GPL v2 license text here\n\nAutoconf Exception","scope":{"end":1573,"sha256":"311609164358261bc6d307fe3204b7592a23e80a75a5c90d9d3422ee218d1033","start":0},"separate":"Autoconf-exception-2.0","start":"As a special exception","url":"https://raw.githubusercontent.com/spdx/license-list-data/31ba1a50e5397e00a304dbadc76531740e89ee48/text/Autoconf-exception-2.0.txt"},{"count":113,"fixedScope":{"end":672,"sha256":"4c7b802f0bc751c1d1be44072229a10d9de0fdc636a1d3c8a75538d5b99d5394","start":0},"id":"GPL-2.0-with-bison-exception","prefix":"","scope":{"end":673,"sha256":"002401c20a16ac592c98b2bd2342acfd20c67dbfeb1ef9aba00a9b1f9fdb1a87","start":0},"separate":"Bison-exception-2.2","start":"Bison Exception","url":"https://raw.githubusercontent.com/spdx/license-list-data/31ba1a50e5397e00a304dbadc76531740e89ee48/text/Bison-exception-2.2.txt"},{"count":154,"fixedScope":{"end":974,"sha256":"f36ecd7d28dc3c49854d3908a3824696972aed34f5ffe426174f35fb03c5f194","start":55},"id":"GPL-2.0-with-classpath-exception","prefix":"insert GPL v2 license text here\n\nClass Path Exception","scope":{"end":919,"sha256":"f36ecd7d28dc3c49854d3908a3824696972aed34f5ffe426174f35fb03c5f194","start":0},"separate":"Classpath-exception-2.0","start":"Linking this library","url":"https://raw.githubusercontent.com/spdx/license-list-data/31ba1a50e5397e00a304dbadc76531740e89ee48/text/Classpath-exception-2.0.txt"},{"count":105,"fixedScope":{"end":631,"sha256":"000c7fc2d306b8f74db81d1b44ce9a96da4c1674185714cbe4e9d6b82db45aa7","start":49},"id":"GPL-2.0-with-font-exception","prefix":"insert GPL v2 license text here\n\nFont Exception","scope":{"end":582,"sha256":"000c7fc2d306b8f74db81d1b44ce9a96da4c1674185714cbe4e9d6b82db45aa7","start":0},"separate":"Font-exception-2.0","start":"As a special exception","url":"https://raw.githubusercontent.com/spdx/license-list-data/31ba1a50e5397e00a304dbadc76531740e89ee48/text/Font-exception-2.0.txt"},{"count":535,"fixedScope":{"end":3442,"sha256":"de0675cbcd96e25d034be602781245a6cf8912d6e7eaebf33e2f5014aa2d7a0c","start":25},"id":"GPL-3.0-with-GCC-exception","prefix":"insert GPL v3 text here","scope":{"end":3390,"sha256":"7103d4f7f7e2f8ce10d282a05e0689637f8d6d9ef7b399d808d1da313e69b960","start":0},"separate":"GCC-exception-3.1","start":"GCC RUNTIME LIBRARY EXCEPTION","url":"https://raw.githubusercontent.com/spdx/license-list-data/31ba1a50e5397e00a304dbadc76531740e89ee48/text/GCC-exception-3.1.txt"},{"count":296,"fixedScope":{"end":1873,"sha256":"ed5d5f67d8a043ce3433233f1d2cf7d8906212a31d06930570eccc9de62bdeb4","start":25},"id":"GPL-3.0-with-autoconf-exception","prefix":"insert GPL v3 text here","scope":{"end":1818,"sha256":"bb96c8e5d1aeba92975ad66f23f6c9316581247fd0c82c3f0d025f56edb30533","start":0},"separate":"Autoconf-exception-3.0","start":"AUTOCONF CONFIGURE SCRIPT EXCEPTION","url":"https://raw.githubusercontent.com/spdx/license-list-data/31ba1a50e5397e00a304dbadc76531740e89ee48/text/Autoconf-exception-3.0.txt"}];
const release = JSON.parse(load("spdx-3290-data-release-tag").source_text);
const fixedRelease = release.tag === "v3.29.0" &&
    release.object.sha === "31ba1a50e5397e00a304dbadc76531740e89ee48";
const words = value => value.toLowerCase().match(/[\p{L}\p{N}]+/gu) ?? [];
const same = (a, b) => a.length === b.length && a.every((word, i) => word === b[i]);

function hasScope(record, scope) {
    return record.ranges.length === 1 && record.ranges.some(range =>
        range.start === scope.start && range.end === scope.end && range.sha256 === scope.sha256);
}

const result = {};
for (const {id, scope, url, fixedScope, count, separate, start, prefix} of specifications) {
    const slug = id.toLowerCase().replaceAll(".", "-");
    const standalone = load(slug + "-applied-notice-reference");
    const legacy = load(slug + "-spdx-3290-text");
    const detail = JSON.parse(load(slug + "-spdx-3290-detail").source_text);
    const startAt = legacy.source_text.indexOf(start);
    if (startAt < 0) throw new Error("Missing exact exception boundary");
    const combined = words(legacy.source_text.slice(startAt));
    const exact = words(standalone.source_text);
    const printedPrefix = legacy.source_text.slice(0, startAt).trim();
    result[id] = {
        fixedRelease,
        exactSource: standalone.url === url && url.endsWith("/" + separate + ".txt"),
        correctReleaseRecord: detail.licenseId === id && detail.isDeprecatedLicenseId === true &&
            detail.licenseText.trimEnd() === legacy.source_text.trimEnd() &&
            detail.licenseComments.includes('"WITH" operator') && detail.licenseComments.endsWith(separate),
        exactScope: printedPrefix === prefix && hasScope(standalone, scope) && hasScope(legacy, fixedScope),
        tokenCounts: [combined.length, exact.length],
        normalizedMatch: exact.length === count && same(combined, exact),
        alteredControlRejected: !same(["unrelated", ...combined.slice(1)], exact),
    };
}
text("NOTICE-OBSERVATION " + JSON.stringify(result));

