const pins = {"entities":{"&ldquo;":"“","&rdquo;":"”","&rsquo;":"’"},"genericEdit":{"left":["merchantability"],"left_offset":769,"right":["merchantibility"],"right_offset":769},"osiModified":"2023-06-27T12:37:48","perlEdit":{"left":["merchantability"],"left_offset":974,"right":["merchantibility"],"right_offset":974}};

const ids = ["Artistic-1.0", "Artistic-1.0-cl8", "Artistic-1.0-Perl", "Artistic-2.0", "Artistic-dist"];
const annotatedTag = JSON.parse(load("spdx-3290-data-release-tag").source_text);
const fixedRelease = annotatedTag.tag === "v3.29.0"
    && annotatedTag.object.sha === "31ba1a50e5397e00a304dbadc76531740e89ee48";
const textOf = key => load(key).source_text;
const words = text => text.toLowerCase().match(/[\p{L}\p{N}]+/gu) ?? [];
const same = (a, b) => a.length === b.length && a.every((item, index) => item === b[index]);
function between(text, start, end) {
    const from = text.indexOf(start), until = text.indexOf(end, from + start.length);
    if (from === -1 || until === -1) throw new Error("Missing source span");
    return text.slice(from, until + end.length);
}
function visible(html) {
    return html.replace(/<[^>]*>/gu, " ").replace(/&(?:#[0-9]+|#x[0-9a-f]+|[a-z][a-z0-9]+);/giu, item => {
        if (item.startsWith("&#x")) return String.fromCodePoint(parseInt(item.slice(3, -1), 16));
        if (item.startsWith("&#")) return String.fromCodePoint(Number(item.slice(2, -1)));
        return pins.entities[item] ?? item;
    });
}
function wordingCorrection(actual, fixed, edit) {
    const row = [...actual];
    if (edit.left_offset !== edit.right_offset || !same(actual.slice(edit.left_offset, edit.left_offset + 1), edit.left)
        || !same(fixed.slice(edit.right_offset, edit.right_offset + 1), edit.right)) throw new Error("Wrong disclaimer specimen");
    row[edit.left_offset] = edit.right[0];
    return row;
}
const osi = JSON.parse(textOf("osi-artistic-371-content"));
const body = osi.content.rendered;
const officialRecord = osi.id === 371 && osi.slug === "artistic-1-0" && osi.modified_gmt === pins.osiModified;
const generic = words(visible(between(body, "<h1>The Artistic License</h1>", "<tt>The End</tt>")));
const optional = words(visible(between(body, "<p>8.Aggregation of this Package", "as a distribution of this Package.")));
const publisherPerl = words(textOf("perl5-v5-40-0-artistic"));
const html2 = textOf("perl-foundation-artistic-2-0");
const title2 = visible(between(html2, "<h1 class=display-h1>Artistic License 2.0</h1>", "</div>"));
const publisher2 = words("The " + title2 + " " + visible(between(html2, "<article class=legal-doc>", "</article>")));
const authorDist = words(textOf("dist-author-artistic"));
const originals = {};
for (const id of ids) {
    const alias = id.toLowerCase().replaceAll(".", "-");
    const raw = textOf(alias + "-spdx-text");
    const detail = JSON.parse(textOf(alias + "-spdx-detail"));
    originals[id] = {raw, words: words(raw), exact: detail.licenseId === id && detail.licenseText.trimEnd() === raw.trimEnd()};
}
const genericFixed = originals[ids[0]].words;
const correctedGeneric = wordingCorrection(generic, genericFixed, pins.genericEdit);
const cl8Fixed = originals[ids[1]];
const cl8Clause = words(cl8Fixed.raw.match(/^8\.?\s*Aggregation[\s\S]+?(?=^9\.)/mu)[0]);
const cl8Projection = [...correctedGeneric.slice(0, 724), ...optional.slice(1), "9", ...correctedGeneric.slice(724)];
if (correctedGeneric[723] !== "8" || cl8Projection[804] !== "9") throw new Error("Unexpected section numbering");
cl8Projection[804] = "10";
const scopes = [correctedGeneric, cl8Projection, wordingCorrection(publisherPerl, originals[ids[2]].words, pins.perlEdit), publisher2, authorDist];
const counts = [778, 834, 983, 1383, 968];
const report = {};
for (const [index, id] of ids.entries()) {
    const publisher = scopes[index], fixed = originals[id].words;
    report[id] = {fixedRelease, pinnedDetail: originals[id].exact, officialRecord,
        normalizedMatch: same(publisher, fixed) && fixed.length === counts[index],
        optionalClauseExact: same(optional, cl8Clause) && optional.length === 56,
        distinctPerlAndCl8: !same(originals[ids[1]].words, originals[ids[2]].words),
        alteredControlRejected: !same(["unrelated", ...publisher.slice(1)], fixed),
        tokenCounts: [publisher.length, fixed.length]};
}
text("NOTICE-OBSERVATION " + JSON.stringify(report));
