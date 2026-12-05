const specifications = [{"count":91,"deprecated":false,"id":"Digia-Qt-LGPL-exception-1.1","scope":{"end":532,"sha256":"2f4c2ea20a3b02f3ae6e85930685d76db5654b72b702b3487c643c33e2b1f83e","start":0},"selector":[],"shape":"whole","sourceListMarkers":0,"url":"https://src.fedoraproject.org/rpms/qtlockedfile/raw/c0b2fd08dda3ceca0c4a15b8b31daff7ad075668/f/LGPL_EXCEPTION"},{"count":248,"deprecated":false,"id":"FLTK-exception","scope":{"end":1767,"sha256":"655817501e7384331f4adb474d1a01b2c255f8035e2e0303fb428ad004a381d0","start":88},"selector":["The FLTK library and included programs","(http://www.fltk.org)"],"shape":"fltk-scope","sourceListMarkers":4,"url":"https://raw.githubusercontent.com/fltk/fltk/5889623354eb848e0078d0d95cb0aa7a4c49f92a/COPYING"},{"count":187,"deprecated":true,"id":"Nokia-Qt-exception-1.1","scope":{"end":1187,"sha256":"2cdc5dcbe04d20481b35d85ce5dae27e49cfae0a43fdc66005f88446cfeedb16","start":0},"selector":[],"shape":"whole","sourceListMarkers":0,"url":"https://raw.githubusercontent.com/qt/qt/f33b28d27a8e738fa93a45f44445d0fe255810b0/LGPL_EXCEPTION.txt"},{"count":162,"deprecated":false,"id":"Qt-GPL-exception-1.0","scope":{"end":965,"sha256":"40678d338ce53cd93f8b22b281a2ecbcaa3ee65ce60b25ffb0c462b0530846b2","start":0},"selector":[],"shape":"whole","sourceListMarkers":0,"url":"https://raw.githubusercontent.com/qt/qtbase/51a3568b6e8c040f9b9dceee2f4308b3431f411b/LICENSES/Qt-GPL-exception-1.0.txt"},{"count":189,"deprecated":false,"id":"Qt-LGPL-exception-1.1","scope":{"end":1196,"sha256":"438c1f9a2b256e47dac33249f2ad6d4a9df643f1ec5312216d528a2f7ad82084","start":0},"selector":[],"shape":"whole","sourceListMarkers":0,"url":"https://raw.githubusercontent.com/qt/qtbase/e6f8b072d2bf15f8b82bede48ff29ce8ac8dbd9a/LGPL_EXCEPTION.txt"},{"count":210,"deprecated":false,"id":"Qwt-exception-1.0","scope":{"end":5945,"sha256":"5c4b48e059fab35f5e2157fadb3dc11817abdd927872510a56645c3d2763249d","start":3803},"selector":["Version 1.0, January 1, 2003","the Qwt project (http://qwt.sf.net)."],"shape":"qwt-scope","sourceListMarkers":0,"url":"https://qwt.sourceforge.io/qwtlicense.html"},{"count":219,"deprecated":false,"id":"WxWindows-exception-3.1","scope":{"end":2383,"sha256":"286f6f1089191b36969c60a8ac96bcc72bdc0c2414f3500edbd21c06b0001147","start":1076},"selector":["EXCEPTION NOTICE","adjust the licensing conditions notice accordingly."],"shape":"wx-scope","sourceListMarkers":0,"url":"https://raw.githubusercontent.com/wxWidgets/wxWidgets/a9375c8aee2c082868d4a08277b6707af0fbe90d/docs/licence.txt"}];
const body = key => load(key).source_text;
const json = key => JSON.parse(body(key));
const release = json("spdx-3290-data-release-tag");
const fixedRelease = release.tag === "v3.29.0" &&
    release.object.sha === "31ba1a50e5397e00a304dbadc76531740e89ee48";
const words = value => value.toLowerCase().match(/[\p{L}\p{N}]+/gu) ?? [];
const same = (a, b) => a.length === b.length && a.every((word, i) => word === b[i]);

function bounded(text, begin, end) {
    const start = text.indexOf(begin);
    const finish = text.indexOf(end, start);
    if (start < 0 || finish < start) throw new Error("Missing exception boundaries");
    return text.slice(start, finish + end.length);
}

const result = {};
for (const {id, url, count, scope, selector, shape, deprecated, sourceListMarkers} of specifications) {
    const slug = id.toLowerCase().replaceAll(".", "-");
    const applied = load(slug + "-applied-notice-reference");
    const fixed = body(slug + "-spdx-3290-text");
    const detail = json(slug + "-spdx-3290-detail");
    let publisher = shape === "whole" ? applied.source_text : bounded(applied.source_text, ...selector);
    let comparison = fixed;
    let exactScope = shape !== "whole" || (scope.start === 0 && scope.end === applied.bytes);
    if (shape === "fltk-scope") {
        const listLabels = /^[ \t]*[1-4]\.\s+/gmu;
        exactScope = [...publisher.matchAll(listLabels)].length === sourceListMarkers &&
            !same(words(publisher), words(fixed));
        publisher = publisher.replace(listLabels, "");
    }
    if (shape === "qwt-scope") {
        const start = fixed.indexOf("Version 1.0,");
        if (start < 0) throw new Error("Missing fixed edition marker");
        comparison = fixed.slice(start);
        publisher = publisher.replace(/<[^>]*>/gu, " ").replace(/&nbsp;/gu, " ");
    }
    const observed = words(publisher);
    const expected = words(comparison);
    result[id] = {
        fixedRelease,
        exactSource: applied.url === url,
        correctReleaseRecord: detail.licenseExceptionId === id && detail.isDeprecatedLicenseId === deprecated &&
            detail.licenseExceptionText.trimEnd() === fixed.trimEnd() &&
            (!deprecated || detail.licenseComments.includes("Use Qt-LGPL-exception-1.1")),
        exactScope: exactScope && applied.ranges.some(range =>
            range.start === scope.start && range.end === scope.end && range.sha256 === scope.sha256),
        tokenCounts: [observed.length, expected.length],
        normalizedMatch: expected.length === count && same(observed, expected),
        alteredControlRejected: !same(["unrelated", ...observed.slice(1)], expected),
    };
}
text("NOTICE-OBSERVATION " + JSON.stringify(result));

