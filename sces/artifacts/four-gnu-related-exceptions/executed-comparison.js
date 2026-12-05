const specifications = [{"count":329,"id":"389-exception","scope":{"end":4462,"sha256":"ccf9c2568f25b1941e32ff429cb3b806a48da8aaab064ecc21643258222a450b","start":2469},"selector":["This Program is free software","solely under the GPL without exception."],"shape":"html","url":"https://web.archive.org/web/20080828121337id_/http://directory.fedoraproject.org/wiki/GPL_Exception_License_Text"},{"count":88,"id":"GPL-3.0-389-ds-base-exception","scope":{"end":533,"sha256":"a73b7d3598e98f46aeb0559e641d3e6ac83c0fc34e1e5fa98cb9d4a6050bacd9","start":0},"selector":[null,null],"shape":"whole","url":"https://raw.githubusercontent.com/389ds/389-ds-base/e972e147011b487775627ae2aa8bb407f5b4f436/LICENSE.openssl"},{"count":323,"id":"GPL-CC-1.0","scope":{"end":2092,"sha256":"340ae872d625b128586b8751f3d599f63893417d8867cdb488702c48ea58fbc1","start":0},"selector":[null,null],"shape":"whole","url":"https://raw.githubusercontent.com/gplcc/gplcc/3cd3ad81c65c6456e39a514d907870a072795a34/Project/COMMITMENT"},{"count":176,"id":"LGPL-3.0-linking-exception","scope":{"end":1133,"sha256":"531490e5f8a984f1eba40b45e511bdcbdc1ac4896ec3c745615b532f3ddb779e","start":101},"selector":["As a special exception","with which you must still comply."],"shape":"embedded","url":"https://raw.githubusercontent.com/go-xmlpath/xmlpath/860cbeca3ebcc600db0b213c0e83ad6ce91f5739/LICENSE"}];
const release = JSON.parse(load("spdx-3290-data-release-tag").source_text);
const fixedRelease = release.tag === "v3.29.0" &&
    release.object.sha === "31ba1a50e5397e00a304dbadc76531740e89ee48";
const words = value => value.toLowerCase().match(/[\p{L}\p{N}]+/gu) ?? [];
const same = (a, b) => a.length === b.length && a.every((word, i) => word === b[i]);

function boundary(phrase) {
    return phrase.split(/\s+/u).map(value => value.replace(/[.*+?^$(){}|[\]\\]/gu, "\\$&")).join("\\s+");
}

const result = {};
for (const {id, scope, url, shape, count, selector} of specifications) {
    const slug = id === "389-exception" ? "directory-server-389-exception" : id.toLowerCase().replaceAll(".", "-");
    const source = load(slug + "-applied-notice-reference");
    const fixed = load(slug + "-spdx-3290-text").source_text;
    const detail = JSON.parse(load(slug + "-spdx-3290-detail").source_text);
    let text = source.source_text;
    let complete = scope.start === 0 && scope.end === source.bytes;
    if (shape !== "whole") {
        const [first, last] = selector;
        const match = text.match(new RegExp(boundary(first) + "[\\s\\S]*?" + boundary(last), "iu"));
        if (!match) throw new Error("Missing exact GNU notice boundaries");
        text = shape === "html" ? match[0].replace(/<[^>]*>/gu, " ") : match[0];
        complete = true;
    }
    const observed = words(text);
    const expected = words(fixed);
    result[id] = {
        fixedRelease,
        exactSource: source.url === url,
        correctReleaseRecord: detail.licenseExceptionId === id &&
            detail.licenseExceptionText.trimEnd() === fixed.trimEnd(),
        exactScope: complete && source.ranges.length === 1 && source.ranges.some(range =>
            range.start === scope.start && range.end === scope.end && range.sha256 === scope.sha256),
        tokenCounts: [observed.length, expected.length],
        normalizedMatch: expected.length === count && same(observed, expected),
        alteredControlRejected: !same(["unrelated", ...observed.slice(1)], expected),
    };
}
text("NOTICE-OBSERVATION " + JSON.stringify(result));

