const specifications = [{"count":106,"id":"HPND-Fenneberg-Livingston","scope":{"end":2311,"sha256":"9fb0130e0f701fdd89f46ca85a5560bc0f605508e102e8d227ec28cf27b0675c","start":1611},"selector":[32,44],"url":"https://raw.githubusercontent.com/FreeRADIUS/freeradius-client/a82f7bf548750e4937fbb833372cf65577ea0c6b/COPYRIGHT"},{"count":216,"id":"HPND-Intel","scope":{"end":1578,"sha256":"57476dcc1ac806aca276f31159af3a1eee620253eb4bc18042c194c6eacc7bab","start":85},"selector":[3,27],"url":"https://raw.githubusercontent.com/cygwin/cygwin/ca212ac67a4fb08d168dd7c431ef16e1968e0903/newlib/libc/machine/i960/memcpy.S"},{"count":65,"id":"HPND-Kevlin-Henney","scope":{"end":3158,"sha256":"ff7e2a4fdd5dab66be1be50c42d136358ecf326706597eefe63c369495bfd4e3","start":2709},"selector":[129,138],"url":"https://raw.githubusercontent.com/mruby/mruby/83d12f8d52522cdb7c8cc46fad34821359f453e6/mrbgems/mruby-dir/src/Win/dirent.c"},{"count":28,"id":"HPND-Markus-Kuhn","scope":{"end":3182,"sha256":"125ac366f923ff28373507f4ce315b5d20c694419356a2df9112488b4bdfbb47","start":2994},"selector":[55,57],"url":"https://www.cl.cam.ac.uk/~mgk25/ucs/wcwidth.c"},{"count":65,"id":"HPND-UC","scope":{"end":529,"sha256":"96d2147eff424d3677c1bca4dd30c807aa3e54b37a9f6c521f25df6854f53037","start":88},"selector":[6,11],"url":"https://raw.githubusercontent.com/tcltk/tk/96c89a66fff515b4f255ee8c4510f47f9fa39f80/compat/unistd.h"},{"count":83,"id":"HPND-UC-export-US","scope":{"end":533,"sha256":"54f8e7db87bb74ccd25d62a32d2c613b9131fd8e21b6d9ce499d2d67ddbdf196","start":0},"selector":[1,10],"url":"https://raw.githubusercontent.com/RTimothyEdwards/magic/6ca126a72484ac58d1a7116fe5a32ce162b9a15c/LICENSE"},{"count":176,"id":"MIT-CMU","scope":{"end":1707,"sha256":"10c07df5819350917d20d6c3604f4febdfa73f366e152d107cb625e0a00392da","start":421},"selector":["&lt;copyright notice&gt;","PERFORMANCE OF THIS SOFTWARE."],"url":"https://opensource.org/wp-json/wp/v2/license/73552"}];
const body = key => load(key).source_text;
const json = key => JSON.parse(body(key));
const release = json("spdx-3290-data-release-tag");
const fixedRelease = release.tag === "v3.29.0" && release.object.sha === "31ba1a50e5397e00a304dbadc76531740e89ee48";
const words = value => value.toLowerCase().replace(/©/gu, "(c)").match(/[\p{L}\p{N}]+/gu) ?? [];
const same = (a, b) => a.length === b.length && a.every((word, i) => word === b[i]);
const markers = {
    "HPND-Fenneberg-Livingston": "lars fenneberg",
    "HPND-Intel": "intel s total liability exceed the sum",
    "HPND-Kevlin-Henney": "if there are any problems please get in touch",
    "HPND-Markus-Kuhn": "the author disclaims all warranties",
    "HPND-UC": "regents of the university of california",
    "HPND-UC-export-US": "may require an export license",
    "MIT-CMU": "by obtaining using and or copying",
};
function render(value) {
    const entities = {amp: "&", lt: "<", gt: ">", quot: '"', apos: "'", nbsp: " "};
    return value.replace(/<[^>]*>/gu, " ").replace(/&(amp|lt|gt|quot|apos|nbsp|#[0-9]+|#x[0-9a-f]+);/giu, (_, key) =>
        key[0] === "#" ? String.fromCodePoint(key[1] === "x" ? parseInt(key.slice(2), 16) : +key.slice(1)) : entities[key]);
}
const result = {};
for (const {id, url, count, selector, scope} of specifications) {
    const slug = id.toLowerCase();
    const applied = load(slug + "-applied-notice-reference");
    const detail = json(slug + "-spdx-3290-detail");
    const fixed = body(slug + "-spdx-3290-text");
    const [begin, end] = selector;
    let source;
    let context = true;
    if (typeof begin === "number") {
        source = applied.source_text.split(/\r?\n/u).slice(begin - 1, end).join("\n");
    } else {
        const publication = JSON.parse(applied.source_text);
        const rich = publication.content.rendered;
        const left = rich.indexOf(begin);
        const right = rich.indexOf(end, left);
        if (left < 0 || right < left) throw new Error("Missing OSI notice boundary");
        source = render(rich.slice(left, right + end.length));
        context = publication.slug === "mit-cmu" && source.includes("<copyright notice>");
    }
    const observed = words(source);
    const expected = words(fixed);
    result[id] = {
        fixedRelease,
        exactSource: applied.url === url,
        correctDetail: detail.licenseId === id && detail.isDeprecatedLicenseId === false &&
            detail.licenseText.trimEnd() === fixed.trimEnd(),
        exactScope: context && observed.join(" ").includes(markers[id]) && applied.ranges.some(range =>
            range.start === scope.start && range.end === scope.end && range.sha256 === scope.sha256),
        tokenCounts: [observed.length, expected.length],
        normalizedMatch: expected.length === count && same(observed, expected),
        alteredControlRejected: !same(["unrelated", ...observed.slice(1)], expected),
    };
}
text("NOTICE-OBSERVATION " + JSON.stringify(result));
