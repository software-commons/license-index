const specifications = [{"alias":"hpnd-applied-notice-reference","count":167,"id":"HPND","scope":{"end":1716,"sha256":"51299e421b10c24c143e4fd7e04a6cb69a620da0bcba95856f0a475715119e33","start":427},"selector":["Permission to use, copy, modify","PERFORMANCE OF THIS SOFTWARE."],"url":"https://opensource.org/wp-json/wp/v2/license/389"},{"alias":"hpnd-merchantability-variant-applied-notice-reference","count":58,"id":"HPND-merchantability-variant","scope":{"end":441,"sha256":"1d23448507f65b40038b50ec3f36105a1dd290e1869905e59ba078117f8956f4","start":31},"selector":[3,11],"url":"https://raw.githubusercontent.com/cygwin/cygwin/ca212ac67a4fb08d168dd7c431ef16e1968e0903/newlib/libc/machine/z8k/memcpy.S"}];
const body = key => load(key).source_text;
const json = key => JSON.parse(body(key));
const release = json("spdx-3290-data-release-tag");
const fixedRelease = release.tag === "v3.29.0" && release.object.sha === "31ba1a50e5397e00a304dbadc76531740e89ee48";
const words = value => value.toLowerCase().replace(/©/gu, "(c)").match(/[\p{L}\p{N}]+/gu) ?? [];
const same = (a, b) => a.length === b.length && a.every((word, i) => word === b[i]);
const markers = {
    "HPND-export-US-acknowledgement": "university of southern california",
    "HPND-export-US-modify": "cybersafe corporation",
    "HPND-export2-US": "apple inc all rights reserved",
    "HPND-merchantability-variant": "implied warranty of merchantability",
    "HPND-sell-variant-MIT-disclaimer": "by jim knoble",
    "HPND-sell-variant-MIT-disclaimer-rev": "permission to use copy modify distribute and sell",
};
function render(value) {
    const entities = {amp: "&", lt: "<", gt: ">", quot: '"', apos: "'", nbsp: " "};
    return value.replace(/<[^>]*>/gu, " ").replace(/&(amp|lt|gt|quot|apos|nbsp|#[0-9]+|#x[0-9a-f]+);/giu, (_, key) =>
        key[0] === "#" ? String.fromCodePoint(key[1] === "x" ? parseInt(key.slice(2), 16) : +key.slice(1)) : entities[key]);
}
const result = {};
for (const {id, url, count, selector, scope, alias} of specifications) {
    const slug = id.toLowerCase();
    const applied = load(alias);
    const detail = json(slug + "-spdx-3290-detail");
    const fixed = body(slug + "-spdx-3290-text");
    const [begin, end] = selector;
    let expected = words(fixed);
    let observed;
    let context;
    let control = true;
    if (id === "HPND") {
        const publication = JSON.parse(applied.source_text);
        const text = publication.content.rendered;
        const start = text.indexOf(begin);
        const stop = text.indexOf(end, start);
        if (start < 0 || stop < start || !fixed.includes(begin)) throw new Error("Missing template boundary");
        const terms = render(text.slice(start, stop + end.length));
        expected = words(fixed.slice(fixed.indexOf(begin)));
        const unadjusted = words(terms);
        observed = words(terms.replace("[the] ", ""));
        context = publication.slug === "hpnd" && text.includes("&lt;copyright notice&gt;") &&
            fixed.includes("<year> <copyright holder>") && text.includes("voluntarily deprecated by its author") &&
            unadjusted.length === expected.length + 1 && terms.split("[the] ").length === 2;
        control = !same(unadjusted, expected);
    } else {
        const source = applied.source_text.split(/\r?\n/u).slice(begin - 1, end).join("\n");
        observed = words(source);
        context = observed.join(" ").includes(markers[id]);
    }
    result[id] = {
        fixedRelease,
        exactSource: applied.url === url,
        correctDetail: detail.licenseId === id && detail.isDeprecatedLicenseId === false &&
            detail.licenseText.trimEnd() === fixed.trimEnd(),
        exactScope: context && applied.ranges.some(range =>
            range.start === scope.start && range.end === scope.end && range.sha256 === scope.sha256),
        tokenCounts: [observed.length, expected.length],
        normalizedMatch: expected.length === count && same(observed, expected),
        alteredControlRejected: control && !same(["unrelated", ...observed.slice(1)], expected),
    };
}
text("NOTICE-OBSERVATION " + JSON.stringify(result));
