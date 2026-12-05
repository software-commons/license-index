const specifications = [{"deprecatedVersion":"3.0","id":"LGPL-3.0","label":"only","scopes":[{"end":7428,"sha256":"edb0a7b1f2bb8395fe2d6b0b2fc331f0a18e7ce81bf8bddaa5e4625f4ad6323e","start":0},{"end":39434,"sha256":"101f07f9a4360ab22de272c9a27f37bc2c0dc2b85e286789ede37dcc6317ab9e","start":7668}],"sourceScopes":[{"end":7653,"sha256":"1a45b1d0a8603dfe2cfc644f9dab970b1762f92babe2aac6eb2f5d4572c4a680","start":0},{"end":40098,"sha256":"0b241b9601763c1ca933eea8b460ccdda4d5327da33ed9ac10309100502bc3cf","start":7940}],"successors":[{"id":"LGPL-3.0-only"},{"expression":"LGPL-3.0+","id":"LGPL-3.0-or-later"}],"url":"https://www.gnu.org/licenses/lgpl+gpl-3.0.txt"},{"deprecatedVersion":"2.0rc2","id":"LGPL-3.0+","label":"or-later","scopes":[{"end":7506,"sha256":"1c73f66120e53a28df835b53b44d85db1d27f09032da3539c1ab5076d8cdbe49","start":0},{"end":39590,"sha256":"47c2ef8bdceee2e2139e62f9c9df46dd459fb5cefe1db78a826a78c8bfc45171","start":7750}],"sourceScopes":[{"end":7653,"sha256":"1a45b1d0a8603dfe2cfc644f9dab970b1762f92babe2aac6eb2f5d4572c4a680","start":0},{"end":40098,"sha256":"0b241b9601763c1ca933eea8b460ccdda4d5327da33ed9ac10309100502bc3cf","start":7940}],"successors":[{"id":"LGPL-3.0-or-later"}],"url":"https://www.gnu.org/licenses/lgpl+gpl-3.0.txt"},{"deprecatedVersion":null,"id":"LGPL-3.0-only","label":"only","scopes":[{"end":7428,"sha256":"edb0a7b1f2bb8395fe2d6b0b2fc331f0a18e7ce81bf8bddaa5e4625f4ad6323e","start":0},{"end":39434,"sha256":"101f07f9a4360ab22de272c9a27f37bc2c0dc2b85e286789ede37dcc6317ab9e","start":7668}],"sourceScopes":[{"end":7653,"sha256":"1a45b1d0a8603dfe2cfc644f9dab970b1762f92babe2aac6eb2f5d4572c4a680","start":0},{"end":40098,"sha256":"0b241b9601763c1ca933eea8b460ccdda4d5327da33ed9ac10309100502bc3cf","start":7940}],"successors":[],"url":"https://www.gnu.org/licenses/lgpl+gpl-3.0.txt"},{"deprecatedVersion":null,"id":"LGPL-3.0-or-later","label":"or-later","scopes":[{"end":7428,"sha256":"edb0a7b1f2bb8395fe2d6b0b2fc331f0a18e7ce81bf8bddaa5e4625f4ad6323e","start":0},{"end":39434,"sha256":"101f07f9a4360ab22de272c9a27f37bc2c0dc2b85e286789ede37dcc6317ab9e","start":7668}],"sourceScopes":[{"end":7653,"sha256":"1a45b1d0a8603dfe2cfc644f9dab970b1762f92babe2aac6eb2f5d4572c4a680","start":0},{"end":40098,"sha256":"0b241b9601763c1ca933eea8b460ccdda4d5327da33ed9ac10309100502bc3cf","start":7940}],"successors":[],"url":"https://www.gnu.org/licenses/lgpl+gpl-3.0.txt"}];
const publisher = load("gnu-lgpl-3-0-fsf-publisher-reference");
const release = JSON.parse(load("spdx-3290-data-release-tag").source_text);
const fixedRelease = release.tag === "v3.29.0" &&
    release.object.sha === "31ba1a50e5397e00a304dbadc76531740e89ee48";
const words = value => value.toLowerCase().match(/[\p{L}\p{N}]+/gu) ?? [];
const same = (left, right) => left.length === right.length && left.every((word, index) => word === right[index]);

function compareSections(text) {
    const heading = text.search(/^[ \t]*GNU GENERAL PUBLIC LICENSE[ \t]*\r?$/imu);
    if (heading <= 0) throw new Error("Missing companion GPL title");
    const supplement = text.slice(0, heading);
    const companion = text.slice(heading);
    const start = companion.search(/^[ \t]*Preamble[ \t]*\r?$/imu);
    const end = companion.indexOf("END OF TERMS AND CONDITIONS", start);
    if (start < 0 || end <= start) throw new Error("Missing companion GPL terms boundaries");
    const protocol = /https?(?=:\/\/(?:fsf|gnu|www\.gnu)\.org\b)/gu;
    if ([...supplement.matchAll(protocol)].length !== 1) throw new Error("Unexpected supplement URL scope");
    return [words(supplement.replace(protocol, "https")), words(companion.slice(start, end))];
}

function hasScopes(record, bounds) {
    return bounds.length === 2 && record.ranges.length === 2 && bounds.every(scope =>
        record.ranges.some(range =>
            range.start === scope.start && range.end === scope.end && range.sha256 === scope.sha256));
}

const [originalSupplement, originalCompanion] = compareSections(publisher.source_text);
const result = {};
for (const {id, scopes, deprecatedVersion, successors, label, sourceScopes, url} of specifications) {
    const slug = id.toLowerCase().replaceAll(".", "-").replace("+", "-plus");
    const fixed = load(slug + "-spdx-3290-text");
    const xml = load(slug + "-spdx-3290-xml").source_text;
    const license = xml.match(/<license\b[^>]*>/u)?.[0] ?? "";
    const attribute = name => license.match(new RegExp("\\b" + name + '="([^"]*)"', "u"))?.[1] ?? null;
    const actualSuccessors = [...xml.matchAll(/<obsoletedBy(?:\s+expression="([^"]+)")?>([^<]+)<\/obsoletedBy>/gu)]
        .map(([, expression, successor]) => ({id: successor, expression}));
    const [supplement, companion] = compareSections(fixed.source_text);
    result[id] = {
        fixedRelease,
        exactSource: publisher.url === url,
        correctReleaseRecord: attribute("licenseId") === id &&
            attribute("deprecatedVersion") === deprecatedVersion && attribute("name")?.endsWith(label.replace("-", " ")) &&
            actualSuccessors.length === successors.length && actualSuccessors.every((row, i) =>
                row.id === successors[i].id && row.expression === successors[i].expression),
        exactScope: hasScopes(publisher, sourceScopes) && hasScopes(fixed, scopes),
        tokenCounts: [originalSupplement.length + originalCompanion.length, supplement.length + companion.length],
        normalizedMatch: supplement.length === 1241 && companion.length === 5208 &&
            same(originalSupplement, supplement) && same(originalCompanion, companion),
        alteredControlRejected: !same(["unrelated", ...originalSupplement.slice(1)], supplement) &&
            !same(["unrelated", ...originalCompanion.slice(1)], companion),
    };
}
text("NOTICE-OBSERVATION " + JSON.stringify(result));

