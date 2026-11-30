const specifications = [{"id":"BSD-1-Clause","selection":["Redistribution and use in source and binary forms","SUCH DAMAGE."],"sourceWords":153,"url":"https://raw.githubusercontent.com/freebsd/freebsd-src/4ba6fd2ef5a739b6fdc955890d27e07ae8794fb3/include/ifaddrs.h","wordCount":155},{"id":"BSD-2-Clause-Views","selection":["Redistribution and use in source and binary forms","Leland Stanford Junior University."],"sourceWords":232,"url":"https://raw.githubusercontent.com/protegeproject/protege/bf03cccc65ea664e139d6829bba6d209ef58ee55/license.txt","wordCount":218},{"id":"BSD-2-Clause-pos-unchanged","selection":["Redistribution and use in source and binary forms","SUCH DAMAGE."],"sourceWords":187,"url":"https://raw.githubusercontent.com/freebsd/freebsd-src/4ba6fd2ef5a739b6fdc955890d27e07ae8794fb3/sys/sys/sbuf.h","wordCount":183}];
const source = key => load(key);
const json = key => JSON.parse(source(key).source_text);
const words = value => value.toLowerCase().replace(/^\s*(?:\* *)?[1-4]\.\s*/gmu, "").match(/[\p{L}\p{N}]+/gu) ?? [];
const same = (a, b) => a.length === b.length && a.every((word, index) => word === b[index]);
const spdx = json("spdx-3290-data-release-tag");
const fixedRelease = spdx.tag === "v3.29.0" && spdx.object.sha === "31ba1a50e5397e00a304dbadc76531740e89ee48";
function substituteOnce(text, original, replacement) {
    const index = text.indexOf(original);
    if (index < 0 || text.indexOf(original, index + original.length) >= 0) throw new Error("Unexpected holder wording");
    return text.replace(original, replacement);
}
const result = {};
for (const {id, url, wordCount, sourceWords, selection} of specifications) {
    const slug = id.toLowerCase();
    const applied = source(slug + "-applied-notice-reference");
    const fixed = source(slug + "-spdx-3290-text").source_text;
    const detail = json(slug + "-spdx-3290-detail");
    const [begin, end] = selection;
    const start = applied.source_text.indexOf(begin);
    const closer = applied.source_text.indexOf(end, start);
    if (start < 0 || closer < start) throw new Error("Missing bounded notice");
    const actual = words(applied.source_text.slice(start, closer + end.length));
    const target = words(fixed.slice(fixed.indexOf(begin)));
    let normalized = actual.join(" ");
    let context;
    if (id === "BSD-1-Clause") {
        const original = "berkeley software design inc";
        if (normalized.split(original).length !== 3) throw new Error("Unexpected disclaimer roles");
        normalized = normalized.replaceAll(original, "the copyright holders and contributors");
        context = applied.source_text.slice(0, start).includes("SPDX-License-Identifier: BSD-1-Clause");
    } else if (id === "BSD-2-Clause-pos-unchanged") {
        normalized = substituteOnce(normalized, "the author and contributors as is", "the author as is");
        normalized = substituteOnce(normalized, "the author or contributors be liable", "the author be liable");
        context = normalized.includes("in this position and unchanged") &&
            applied.source_text.slice(0, start).includes("SPDX-License-Identifier: BSD-2-Clause");
    } else {
        const name = "the board of trustees of leland stanford junior university";
        normalized = substituteOnce(normalized, "provided by " + name + " as is", "provided by the copyright holders and contributors as is");
        normalized = substituteOnce(normalized, "event shall " + name + " or contributors", "event shall the copyright holder or contributors");
        normalized = substituteOnce(normalized, "implied of " + name, "implied of the copyright holders or contributors");
        const generic = source("bsd-views-generic-spdx-body").source_text;
        const common = words(generic.slice(generic.indexOf(begin)));
        context = common.length === 184 && same(common, target.slice(0, 184)) &&
            target.length - common.length === 34 && target.slice(184, 188).join(" ") === "the views and conclusions";
    }
    const observed = normalized.split(" ");
    result[id] = {
        fixedRelease,
        exactSource: applied.url === url,
        correctDetail: detail.licenseId === id && detail.isDeprecatedLicenseId === false &&
            detail.licenseText.trimEnd() === fixed.trimEnd(),
        exactScope: context && actual.length === sourceWords,
        tokenCounts: [observed.length, target.length],
        normalizedMatch: target.length === wordCount && same(observed, target),
        alteredControlRejected: !same(actual, target) && !same(["unrelated", ...observed.slice(1)], target),
    };
}
text("NOTICE-OBSERVATION " + JSON.stringify(result));
