const id = "RPL-1.5";
const publisher = load("rpl-1-5-applied-notice-reference");
const fixed = load("rpl-1-5-spdx-3290-text").source_text;
const xml = load("rpl-1-5-spdx-3290-xml").source_text;
const tag = JSON.parse(load("spdx-3290-data-release-tag").source_text);
const submission = load("rpl-issuer-approval-submission").source_text;
const start = "Version 1.5, July 15, 2007";
const end = "Section 6.4 (d):";
const words = value => value.toLowerCase().match(/[\p{L}\p{N}]+/gu) ?? [];
const same = (left, right) => left.length === right.length && left.every((word, index) => word === right[index]);

function body(text) {
    const first = text.indexOf(start);
    const last = text.indexOf(end, first);
    if (first < 0 || last < first || text.slice(last + end.length).trim()) {
        throw new Error("RPL attachment boundary missing");
    }
    return text.slice(first, last + end.length);
}

const issuerBody = body(publisher.source_text);
const fixedBody = body(fixed);
const issuerWords = words(issuerBody);
const fixedWords = words(fixedBody);
const unwrapped = issuerBody.replace(/non-\s+exclusive/gu, "non-exclusive")
    .replace(/royalty-\s+free/gu, "royalty-free");
const spaces = value => value.trim().replace(/\s+/gu, " ");
const control = issuerBody.replace("royalty-", "fee-");
const result = {
    identifierMatches: new RegExp('<license\\b[^>]*\\blicenseId="' + id.replace(".", "\\.") + '"', "u").test(xml),
    xmlEditionAndExhibit: xml.includes(start) && xml.includes("EXHIBIT B") && xml.includes(end),
    exactRelease: tag.tag === "v3.29.0" && tag.object.sha === "31ba1a50e5397e00a304dbadc76531740e89ee48",
    issuerSubmissionLinked: submission.includes("As stewards of the RPL") &&
        submission.includes("Tue Jul 24 15:07:25 UTC 2007") &&
        submission.includes("Name: RPL_1.5.txt") && submission.includes(publisher.url.replace(/^https:/u, "")),
    issuerEditionAndExhibit: issuerBody.startsWith(start) && issuerBody.includes("Technical Pursuit Inc.") &&
        issuerBody.includes("EXHIBIT B") && issuerBody.endsWith(end),
    wrappingExplained: spaces(unwrapped) === spaces(fixedBody) && spaces(issuerBody) !== spaces(fixedBody),
    tokenCounts: [issuerWords.length, fixedWords.length],
    normalizedMatch: fixedWords.length === 5085 && same(issuerWords, fixedWords),
    alteredControlRejected: !same(words(control), fixedWords),
};
text("NOTICE-OBSERVATION " + JSON.stringify({[id]: result}));
