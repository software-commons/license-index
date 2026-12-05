const body = key => load(key).source_text;
const compact = text => text.trim().replace(/\s+/gu, " ");
const words = text => text.toLowerCase().match(/[\p{L}\p{N}]+/gu) ?? [];
function passage(text, start, end) {
    const left = text.indexOf(start);
    const right = text.indexOf(end, left);
    if (left < 0 || right < left) throw new Error("Notice boundary missing");
    return text.slice(left, right + end.length);
}
function preformatted(text) {
    return passage(text, "<pre>", "</pre>").slice(5, -6).replace(/<[^>]+>/gu, "")
        .replaceAll("&lt;", "<").replaceAll("&gt;", ">");
}
const tag = JSON.parse(body("spdx-3290-data-release-tag"));
const ace = JSON.parse(body("doc-ace-703-annotated-tag"));
const result = {};
for (const [id, begin, end, count] of [
    ["DOC", "Copyright and Licensing Information", "questions, please let me know.", 696],
    ["NRL", "COPYRIGHT NOTICE", "of the US Naval Research Laboratory (NRL).", 497],
    ["WTFPL", "DO WHAT THE FUCK YOU WANT TO PUBLIC LICENSE", "0. You just DO WHAT THE FUCK YOU WANT TO.", 75],
]) {
    const key = id.toLowerCase();
    const issuer = load(`${key}-applied-notice-reference`);
    const fixed = body(`${key}-spdx-3290-text`);
    const detail = JSON.parse(body(`${key}-spdx-3290-detail`));
    const applied = id === "DOC" ? issuer.source_text.replace(/\[\d+\]/gu, "") : preformatted(issuer.source_text);
    const left = words(passage(compact(applied), begin, end));
    const right = words(passage(compact(fixed), begin, end));
    const differences = left.flatMap((word, i) => word === right[i] ? [] : [[word, right[i]]]);
    const required = id === "DOC" ? [["2019", "2009"]] : [];
    result[id] = {
        exactSpdxRelease: tag.tag === "v3.29.0" && tag.object.sha === "31ba1a50e5397e00a304dbadc76531740e89ee48",
        detailMatches: detail.licenseId === id && detail.isDeprecatedLicenseId === false &&
            detail.licenseText.trimEnd() === fixed.trimEnd(),
        datedSourceAnchor: id === "DOC" ? ace.tag === "ACE+TAO-7_0_3" && ace.object.type === "commit" &&
            issuer.url.includes(`/${ace.object.sha}/ACE/COPYING`) && compact(applied).includes("1993-2019") :
            id === "NRL" ? issuer.source_text.includes("17 January 1995") : applied.includes("Version 2, December 2004"),
        tokenCounts: [left.length, right.length],
        normalizedMatch: left.length === count && right.length === count &&
            JSON.stringify(differences) === JSON.stringify(required),
        alteredControlRejected: JSON.stringify([["changed-control", right[0]], ...differences]) !== JSON.stringify(required),
    };
}
text("NOTICE-OBSERVATION " + JSON.stringify(result));
