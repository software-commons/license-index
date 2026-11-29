const specifications = [{"count":2458,"deprecatedVersion":"3.0","extraHeading":true,"id":"GPL-2.0","label":"only","publisher":"gnu-gpl-2-0-fsf-publisher-reference","scope":{"end":14851,"sha256":"db0b673e9798157c7a0c142e08fb65d169590b4fea79b512dc17164598d520ce","start":287},"source":{"end":15152,"sha256":"6c440707bbe44dfda8cdd0b5f48d8c562cba271e5c35a06bed3090cd8663ea55","start":292},"successors":[{"id":"GPL-2.0-only"},{"expression":"GPL-2.0+","id":"GPL-2.0-or-later"}],"url":"https://www.gnu.org/licenses/old-licenses/gpl-2.0.txt"},{"count":2458,"deprecatedVersion":"2.0rc2","extraHeading":true,"id":"GPL-2.0+","label":"or-later","publisher":"gnu-gpl-2-0-fsf-publisher-reference","scope":{"end":14912,"sha256":"a82e7ebfba8b9e438e65e2b082aaedd865bace171ecda6e042deda6cd5d2e64f","start":286},"source":{"end":15152,"sha256":"6c440707bbe44dfda8cdd0b5f48d8c562cba271e5c35a06bed3090cd8663ea55","start":292},"successors":[{"id":"GPL-2.0-or-later"}],"url":"https://www.gnu.org/licenses/old-licenses/gpl-2.0.txt"},{"count":5208,"deprecatedVersion":"3.0","extraHeading":false,"id":"GPL-3.0","label":"only","publisher":"gnu-gpl-3-0-fsf-publisher-reference","scope":{"end":32007,"sha256":"101f07f9a4360ab22de272c9a27f37bc2c0dc2b85e286789ede37dcc6317ab9e","start":241},"source":{"end":32445,"sha256":"0b241b9601763c1ca933eea8b460ccdda4d5327da33ed9ac10309100502bc3cf","start":287},"successors":[{"id":"GPL-3.0-only"},{"expression":"GPL-3.0+","id":"GPL-3.0-or-later"}],"url":"https://www.gnu.org/licenses/gpl-3.0.txt"},{"count":5208,"deprecatedVersion":"2.0rc2","extraHeading":false,"id":"GPL-3.0+","label":"or-later","publisher":"gnu-gpl-3-0-fsf-publisher-reference","scope":{"end":32072,"sha256":"c7170612b5c45ff36f31e535d080157b4ea100745b44396f897115f4cd451328","start":241},"source":{"end":32445,"sha256":"0b241b9601763c1ca933eea8b460ccdda4d5327da33ed9ac10309100502bc3cf","start":287},"successors":[{"id":"GPL-3.0-or-later"}],"url":"https://www.gnu.org/licenses/gpl-3.0.txt"},{"count":3991,"deprecatedVersion":"3.0","extraHeading":false,"id":"LGPL-2.1","label":"only","publisher":"gnu-lgpl-2-1-fsf-publisher-reference","scope":{"end":23998,"sha256":"273b3b60177f4ec8153c49ac8114ef407c0e2c1c96673c08c97278d5bd55b4bb","start":467},"source":{"end":24416,"sha256":"8e823b53da3be67b81afc90a84dc6e134ec308b738587ee912b68b297d8bc5c6","start":470},"successors":[{"id":"LGPL-2.1-only"},{"expression":"LGPL-2.1+","id":"LGPL-2.1-or-later"}],"url":"https://www.gnu.org/licenses/old-licenses/lgpl-2.1.txt"},{"count":3991,"deprecatedVersion":"2.0rc2","extraHeading":false,"id":"LGPL-2.1+","label":"or-later","publisher":"gnu-lgpl-2-1-fsf-publisher-reference","scope":{"end":24102,"sha256":"c83ab99e8cb25882bc115069cd2d691719ec680f44fd682ee9108e0305db7110","start":464},"source":{"end":24416,"sha256":"8e823b53da3be67b81afc90a84dc6e134ec308b738587ee912b68b297d8bc5c6","start":470},"successors":[{"id":"LGPL-2.1-or-later"}],"url":"https://www.gnu.org/licenses/old-licenses/lgpl-2.1.txt"}];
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

const result = {};
for (const {id, scope, deprecatedVersion, successors, label, source, url, count, extraHeading, publisher: alias} of specifications) {
    const publisher = load(alias);
    const terms = bodyTerms(publisher.source_text);
    const heading = /^[ \t]*GNU GENERAL PUBLIC LICENSE[ \t]*(?=\r?$)/gimu;
    const headings = [...terms.matchAll(heading)].length;
    const original = words(extraHeading ? terms.replace(heading, "") : terms);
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
        correctReleaseRecord: attribute("licenseId") === id && Boolean(attribute("deprecatedVersion")) &&
            attribute("deprecatedVersion") === deprecatedVersion && attribute("name")?.endsWith(label.replace("-", " ")) &&
            observedSuccessors.length === successors.length && observedSuccessors.every((row, i) =>
                row.id === successors[i].id && row.expression === successors[i].expression),
        exactScope: hasScope(publisher, source) && hasScope(fixed, scope) && (!extraHeading || headings === 1),
        tokenCounts: [original.length, expected.length],
        normalizedMatch: expected.length === count && same(original, expected),
        alteredControlRejected: !same(["unrelated", ...original.slice(1)], expected),
    };
}
text("NOTICE-OBSERVATION " + JSON.stringify(result));
