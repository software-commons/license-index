const specifications = [{"count":184,"id":"BSD-2-Clause","page":"https://opensource.org/license/bsd-2-clause","url":"https://opensource.org/wp-json/wp/v2/license/373"},{"count":376,"id":"BSD-2-Clause-Patent","page":"https://opensource.org/license/bsd-2-clause-patent","url":"https://opensource.org/wp-json/wp/v2/license/1067"},{"count":214,"id":"BSD-3-Clause","page":"https://opensource.org/license/bsd-3-clause","url":"https://opensource.org/wp-json/wp/v2/license/657"}];
const source = key => load(key);
const json = key => JSON.parse(source(key).source_text);
const words = value => value.replace(/^\s*[1-4]\.\s*/gmu, "").toLowerCase().match(/[\p{L}\p{N}]+/gu) ?? [];
const same = (a, b) => a.length === b.length && a.every((word, index) => word === b[index]);
const spdx = json("spdx-3290-data-release-tag");
const fixedRelease = spdx.tag === "v3.29.0" && spdx.object.sha === "31ba1a50e5397e00a304dbadc76531740e89ee48";
const begin = "Redistribution and use in source and binary forms";
const end = /possibility\s+of\s+such\s+damage\./iu;
function bounded(value) {
    const opening = value.indexOf(begin);
    if (opening < 0) throw new Error("Missing redistribution grant");
    const portion = value.slice(opening);
    const closing = end.exec(portion);
    if (!closing) throw new Error("Missing liability ending");
    return portion.slice(0, closing.index + closing[0].length);
}
function render(value) {
    const entities = {"amp": "&", "lt": "<", "gt": ">", "quot": '"', "apos": "'", "nbsp": " "};
    return value.replace(/<[^>]*>/gu, " ").replace(/&(#x[0-9a-f]+|#\d+|[a-z]+);/giu, (_, value) => {
        if (value.startsWith("#x")) return String.fromCodePoint(parseInt(value.slice(2), 16));
        if (value.startsWith("#")) return String.fromCodePoint(Number(value.slice(1)));
        if (!(value in entities)) throw new Error("Unexpected HTML entity");
        return entities[value];
    });
}
const results = {};
for (const {id, url, count, page} of specifications) {
    const slug = id.toLowerCase();
    const alias = slug + "-applied-notice-reference";
    const published = json(alias);
    const detail = json(slug + "-spdx-3290-detail");
    const fixed = source(slug + "-spdx-3290-text").source_text;
    const start = published.content.rendered.indexOf(begin);
    if (start < 0) throw new Error("Missing published terms");
    const applied = bounded(render(published.content.rendered.slice(start)));
    const a = words(applied);
    const b = words(bounded(fixed));
    results[id] = {
        fixedRelease,
        exactPublication: source(alias).url === url && published.link === page && published.type === "license",
        correctDetail: detail.licenseId === id && detail.isDeprecatedLicenseId === false &&
            detail.licenseText.trimEnd() === fixed.trimEnd(),
        tokenCounts: [a.length, b.length],
        normalizedMatch: b.length === count && same(a, b),
        alteredControlRejected: !same(words(applied.replace("Redistribution", "Modification")), b),
    };
}
text("NOTICE-OBSERVATION " + JSON.stringify(results));
