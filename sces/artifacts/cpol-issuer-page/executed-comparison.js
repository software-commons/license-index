const id = "CPOL-1.02";
const page = load("cpol-1-02-applied-notice-reference").source_text;
const fixed = load("cpol-1-02-spdx-3290-text").source_text;
const detail = JSON.parse(load("cpol-1-02-spdx-3290-detail").source_text);
const tag = JSON.parse(load("spdx-3290-data-release-tag").source_text);
const heading = "<h1>The Code Project Open License (CPOL) 1.02</h1>";
const startMarker = "Preamble";
const endMarker = "written agreement of the Author and You.";
const editionNote = "1.02. A clarification on how the license pertains to the Article was added to the Preamble.";
const entities = {amp: "&", lt: "<", gt: ">", quot: '"', apos: "'", nbsp: " ", "#39": "'"};
const words = value => value.toLowerCase().match(/[\p{L}\p{N}]+/gu) ?? [];
const same = (left, right) => left.length === right.length && left.every((word, index) => word === right[index]);

function body(text, after) {
    const start = text.indexOf(startMarker, after);
    const end = text.indexOf(endMarker, start);
    if (start < 0 || end < start) throw new Error("CPOL body boundary missing");
    return text.slice(start, end + endMarker.length);
}

const headingOffset = page.indexOf(heading);
const pageText = body(page, headingOffset).replace(/<[^>]+>/gu, " ")
    .replace(/&(#?\w+);/gu, (match, name) => entities[name] ?? match);
const spdxText = body(fixed, 0).replace(/^\s*(?:\d+|[a-i])\.\s+/gmu, "");
const originalPageWords = words(pageText);
const fixedWords = words(spdxText);
const contextualPlural = /\bArticle\(s\)(?=\s+accompanying\s+the\s+Work)/gu;
const substitutions = [...pageText.matchAll(contextualPlural)];
const reconciledWords = words(pageText.replace(contextualPlural, "Article"));
const altered = words(pageText.replace(contextualPlural, "Document"));
const result = {
    identifierMatches: detail.licenseId === id,
    nondeprecated: detail.isDeprecatedLicenseId === false,
    detailTextMatches: detail.licenseText.trimEnd() === fixed.trimEnd(),
    exactRelease: tag.tag === "v3.29.0" && tag.object.sha === "31ba1a50e5397e00a304dbadc76531740e89ee48",
    issuerHeadingAndHistory: headingOffset >= 0 && page.includes(editionNote),
    singleContextualVariant: substitutions.length === 1 && originalPageWords.length === 1881 &&
        fixedWords.length === 1880 && !same(originalPageWords, fixedWords),
    tokenCounts: [reconciledWords.length, fixedWords.length],
    normalizedMatch: same(reconciledWords, fixedWords),
    alteredControlRejected: !same(altered, fixedWords),
};
text("NOTICE-OBSERVATION " + JSON.stringify({[id]: result}));
