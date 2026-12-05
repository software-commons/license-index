const specifications = [{"count":3798,"deprecated":true,"deprecatedVersion":"3.0","id":"LGPL-2.0","label":"only","scope":{"end":22874,"sha256":"b6aff0a119cd27efe036705c6db5350f0a627dfae0b21ec4bf45623ba79e3833","start":414},"source":{"end":23266,"sha256":"e4e539fb99bc5c2164f086ca01a2afdb8027ed5c475233be3efbed4fbf639886","start":420},"successors":[{"id":"LGPL-2.0-only"},{"expression":"LGPL-2.0+","id":"LGPL-2.0-or-later"}],"url":"https://www.gnu.org/licenses/old-licenses/lgpl-2.0.txt"},{"count":3798,"deprecated":true,"deprecatedVersion":"2.0rc2","id":"LGPL-2.0+","label":"or-later","scope":{"end":22986,"sha256":"4795554d19edea79a4290e3ff5345deccf8c4bbd5ca3dc31317442631fe02873","start":412},"source":{"end":23266,"sha256":"e4e539fb99bc5c2164f086ca01a2afdb8027ed5c475233be3efbed4fbf639886","start":420},"successors":[{"id":"LGPL-2.0-or-later"}],"url":"https://www.gnu.org/licenses/old-licenses/lgpl-2.0.txt"},{"count":3798,"deprecated":false,"deprecatedVersion":null,"id":"LGPL-2.0-only","label":"only","scope":{"end":22874,"sha256":"b6aff0a119cd27efe036705c6db5350f0a627dfae0b21ec4bf45623ba79e3833","start":414},"source":{"end":23266,"sha256":"e4e539fb99bc5c2164f086ca01a2afdb8027ed5c475233be3efbed4fbf639886","start":420},"successors":[],"url":"https://www.gnu.org/licenses/old-licenses/lgpl-2.0.txt"},{"count":3798,"deprecated":false,"deprecatedVersion":null,"id":"LGPL-2.0-or-later","label":"or-later","scope":{"end":22874,"sha256":"b6aff0a119cd27efe036705c6db5350f0a627dfae0b21ec4bf45623ba79e3833","start":414},"source":{"end":23266,"sha256":"e4e539fb99bc5c2164f086ca01a2afdb8027ed5c475233be3efbed4fbf639886","start":420},"successors":[],"url":"https://www.gnu.org/licenses/old-licenses/lgpl-2.0.txt"}];
const publisher = load("gnu-lgpl-2-0-fsf-publisher-reference");
const release = JSON.parse(load("spdx-3290-data-release-tag").source_text);
const fixedRelease = release.tag === "v3.29.0" &&
    release.object.sha === "31ba1a50e5397e00a304dbadc76531740e89ee48";
const words = value => value.toLowerCase().match(/[\p{L}\p{N}]+/gu) ?? [];
const same = (left, right) => left.length === right.length && left.every((word, index) => word === right[index]);

function bodyTerms(text) {
    const start = text.search(/^[ \t]*Preamble[ \t]*\r?$/imu);
    const end = text.indexOf("END OF TERMS AND CONDITIONS", start);
    if (start < 0 || end <= start) throw new Error("Missing preamble or numbered terms boundary");
    return text.slice(start, end);
}

function hasScope(record, scope) {
    return record.ranges.some(range =>
        range.start === scope.start && range.end === scope.end && range.sha256 === scope.sha256);
}

const original = words(bodyTerms(publisher.source_text));
const result = {};
for (const {id, scope, deprecated, deprecatedVersion, successors, label, source, url, count} of specifications) {
    const slug = id.toLowerCase().replaceAll(".", "-").replace("+", "-plus");
    const fixed = load(slug + "-spdx-3290-text");
    const xml = load(slug + "-spdx-3290-xml").source_text;
    const license = xml.match(/<license\b[^>]*>/u)?.[0] ?? "";
    const attribute = name => license.match(new RegExp("\\b" + name + '="([^"]*)"', "u"))?.[1] ?? null;
    const observedSuccessors = [...xml.matchAll(/<obsoletedBy(?:\s+expression="([^"]+)")?>([^<]+)<\/obsoletedBy>/gu)]
        .map(([, expression, successor]) => expression ? {id: successor, expression} : {id: successor});
    const expected = words(bodyTerms(fixed.source_text));
    result[id] = {
        fixedRelease,
        exactSource: publisher.url === url,
        correctReleaseRecord: attribute("licenseId") === id && Boolean(attribute("deprecatedVersion")) === deprecated &&
            attribute("deprecatedVersion") === deprecatedVersion && attribute("name")?.endsWith(label.replace("-", " ")) &&
            observedSuccessors.length === successors.length && observedSuccessors.every((row, i) =>
                row.id === successors[i].id && row.expression === successors[i].expression),
        exactScope: hasScope(publisher, source) && hasScope(fixed, scope),
        tokenCounts: [original.length, expected.length],
        normalizedMatch: expected.length === count && same(original, expected),
        alteredControlRejected: !same(["unrelated", ...original.slice(1)], expected),
    };
}
text("NOTICE-OBSERVATION " + JSON.stringify(result));
