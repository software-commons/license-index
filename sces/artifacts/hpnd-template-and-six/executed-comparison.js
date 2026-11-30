const specifications = [{"alias":"hpnd-applied-notice-reference","count":167,"id":"HPND","scope":{"end":1716,"sha256":"51299e421b10c24c143e4fd7e04a6cb69a620da0bcba95856f0a475715119e33","start":427},"selector":["Permission to use, copy, modify","PERFORMANCE OF THIS SOFTWARE."],"url":"https://opensource.org/wp-json/wp/v2/license/389"},{"alias":"krb5-shared-applied-notice-reference","count":176,"id":"HPND-export-US-acknowledgement","scope":{"end":39586,"sha256":"3310577a5d7ee68a4a1c83d0e53f5b63af7d95b14cf002d637d83e365c22afaa","start":38345},"selector":[831,852],"url":"https://raw.githubusercontent.com/krb5/krb5/835f6e3d819beb7ee1046f01afb284b54ad54c5f/NOTICE"},{"alias":"krb5-shared-applied-notice-reference","count":199,"id":"HPND-export-US-modify","scope":{"end":54623,"sha256":"7ecaf61f0949cb599f94a0f2dc38f25bb4856cfab2e13e0651d6fe746a934548","start":53263},"selector":[1159,1182],"url":"https://raw.githubusercontent.com/krb5/krb5/835f6e3d819beb7ee1046f01afb284b54ad54c5f/NOTICE"},{"alias":"krb5-shared-applied-notice-reference","count":170,"id":"HPND-export2-US","scope":{"end":22325,"sha256":"6866b6765b9ef9483679e1ff99233991c69c28cc462b334af4e5835b49bd8f2a","start":21135},"selector":[465,485],"url":"https://raw.githubusercontent.com/krb5/krb5/835f6e3d819beb7ee1046f01afb284b54ad54c5f/NOTICE"},{"alias":"hpnd-merchantability-variant-applied-notice-reference","count":58,"id":"HPND-merchantability-variant","scope":{"end":441,"sha256":"1d23448507f65b40038b50ec3f36105a1dd290e1869905e59ba078117f8956f4","start":31},"selector":[3,11],"url":"https://raw.githubusercontent.com/cygwin/cygwin/ca212ac67a4fb08d168dd7c431ef16e1968e0903/newlib/libc/machine/z8k/memcpy.S"},{"alias":"hpnd-sell-variant-mit-disclaimer-applied-notice-reference","count":133,"id":"HPND-sell-variant-MIT-disclaimer","scope":{"end":6191,"sha256":"db8f1baa04377f341eea7f86e7f21db0120a66cc08a4dd0a27b56b2efd533bb8","start":5298},"selector":[154,173],"url":"https://raw.githubusercontent.com/sigmavirus24/x11-ssh-askpass/65ca837067fc271a4c7b0aeb75442af10a027c1a/README"},{"alias":"hpnd-sell-variant-mit-disclaimer-rev-applied-notice-reference","count":120,"id":"HPND-sell-variant-MIT-disclaimer-rev","scope":{"end":998,"sha256":"ef01dc4382cf16ff55c3af8519a5b210562eb52f6bc60454a54bc626fd424a80","start":199},"selector":[8,22],"url":"https://raw.githubusercontent.com/sigmavirus24/x11-ssh-askpass/65ca837067fc271a4c7b0aeb75442af10a027c1a/dynlist.c"}];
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
