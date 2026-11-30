const specifications = [{"alias":"hpnd-mit-disclaimer-applied-notice-reference","count":146,"id":"HPND-MIT-disclaimer","scope":{"end":937,"sha256":"5ecae7ec029cdf27df15b9eb1cfe2f8ed355a1fad8fff23e074ddf36f3950099","start":0},"selector":["whole-before","---- $Id:"],"url":"https://fastapi.metacpan.org/source/NLNETLABS/Net-DNS-SEC-1.22/LICENSE"},{"alias":"hpnd-pbmplus-applied-notice-reference","count":62,"id":"HPND-Pbmplus","scope":{"end":585,"sha256":"ad1f6c8a3f00e16ed02dff605c35131159c6c7a0e81e09fc8c84bdb311e2aa82","start":156},"selector":[6,13],"url":"https://svn.code.sf.net/p/netpbm/code/super_stable/netpbm.c"},{"alias":"hpnd-smc-applied-notice-reference","count":115,"id":"HPND-SMC","scope":{"end":23921,"sha256":"f82747b4ae1a233702e79434561831a101af8fb72d07ed36d43a82b0194e0c07","start":23062},"selector":[458,476],"url":"https://raw.githubusercontent.com/python/cpython/ebf955df7a89ed0c7968f79faec1de49f61ed7cb/Doc/license.rst"},{"alias":"hpnd-export-us-applied-notice-reference","count":146,"id":"HPND-export-US","scope":{"end":3495,"sha256":"931dea9094d2befbe28c89441a803c8984953dce10085b6a7d4da3e7dcec37ff","start":2512},"selector":[57,73],"url":"https://sources.debian.org/data/main/c/ckermit/302-3/ckuat2.h"},{"alias":"hpnd-sell-mit-disclaimer-xserver-applied-notice-reference","count":118,"id":"HPND-sell-MIT-disclaimer-xserver","scope":{"end":855,"sha256":"3407f7f65c7205db74d8c62b1c93fb2ee420981e399c395a4c53cd55118af292","start":107},"selector":[5,16],"url":"https://gitlab.freedesktop.org/xorg/xserver/-/raw/0da4d2480066fb2c783325e7594902aacc23413e/Xext/xacestr.h"},{"alias":"hpnd-sell-regexpr-applied-notice-reference","count":55,"id":"HPND-sell-regexpr","scope":{"end":11624,"sha256":"9ea46df81769dd59eca8c08aeac67b3f2e5202ecbfb64db3c5109186d39817e8","start":11246},"selector":[245,253],"url":"https://gitlab.com/bacula-org/bacula/-/raw/eaa823f3b5ef563fe98496bed1711ccde3826cac/bacula/LICENSE-FOSS"},{"alias":"hpnd-sell-variant-applied-notice-reference","count":166,"id":"HPND-sell-variant","scope":{"end":1417,"sha256":"9210a70743d717c704e1a20cb80830cced752bfea2a0ded82d0af6d5c2638ded","start":260},"selector":[13,31],"url":"https://raw.githubusercontent.com/torvalds/linux/84df9525b0c27f3ebc2ebb1864fa62a97fdedb7d/net/sunrpc/auth_gss/gss_generic_token.c"},{"alias":"hpnd-sell-variant-critical-systems-applied-notice-reference","count":190,"id":"HPND-sell-variant-critical-systems","scope":{"end":1892,"sha256":"9b5c1fc63cf0418d2ec326aea326c8f1afbfbfe446fa29374544c8fd9509fec9","start":630},"selector":[12,33],"url":"https://gitlab.freedesktop.org/xorg/driver/xf86-video-voodoo/-/raw/68a5b6d98ae34749cca889f4373b4043d00bfe6a/src/voodoo_dga.c"}];
const body = key => load(key).source_text;
const json = key => JSON.parse(body(key));
const release = json("spdx-3290-data-release-tag");
const fixedRelease = release.tag === "v3.29.0" && release.object.sha === "31ba1a50e5397e00a304dbadc76531740e89ee48";
const words = value => value.toLowerCase().replace(/©/gu, "(c)").match(/[\p{L}\p{N}]+/gu) ?? [];
const same = (a, b) => a.length === b.length && a.every((word, i) => word === b[i]);
const result = {};
for (const {id, url, count, selector, scope} of specifications) {
    const slug = id.toLowerCase();
    const applied = load(slug + "-applied-notice-reference");
    const detail = json(slug + "-spdx-3290-detail");
    const fixed = body(slug + "-spdx-3290-text");
    const [begin, end] = selector;
    let source;
    if (typeof begin === "number") {
        source = applied.source_text.split(/\r?\n/u).slice(begin - 1, end).join("\n");
    } else {
        const marker = applied.source_text.indexOf(end);
        if (begin !== "whole-before" || marker < 0) throw new Error("Missing source boundary");
        source = applied.source_text.slice(0, marker);
    }
    const observed = words(source);
    const expected = words(fixed);
    result[id] = {
        fixedRelease,
        exactSource: applied.url === url,
        correctDetail: detail.licenseId === id && detail.isDeprecatedLicenseId === false &&
            detail.licenseText.trimEnd() === fixed.trimEnd(),
        exactScope: applied.ranges.some(range =>
            range.start === scope.start && range.end === scope.end && range.sha256 === scope.sha256),
        tokenCounts: [observed.length, expected.length],
        normalizedMatch: expected.length === count && same(observed, expected),
        alteredControlRejected: !same(["unrelated", ...observed.slice(1)], expected),
    };
}
text("NOTICE-OBSERVATION " + JSON.stringify(result));
