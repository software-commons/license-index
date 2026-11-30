const specs = [{"assignment":false,"close":"unmodified Text::Tabs test suite.","count":63,"edition":"ttwl-captured-reference","entity":"72aaf624a44d47e28d3a1d3b8efb7825","fileDigest":"e4a8dcdacd6be889824d9ecdce7afb0a406575726748eb722b26deb52984e403","key":"TTWL","name":"Text-Tabs+Wrap License","open":"Copyright (C) 1996-2002","source":"ttwl-immutable-notice","spdx":"ttwl-spdx-detail"},{"assignment":false,"close":"OUT OF THIS SOFTWARE OR THE DOCUMENTATION.","count":259,"edition":"oml-captured-reference","entity":"3ed4d39858c841d99c8fde22825504f9","fileDigest":"f0a8fe4513a43e8eebb24cdcf9d2e7efc52e4d8259178c6d76d3d84418397d81","key":"OML","name":"Open Market License","open":"This FastCGI application library","source":"oml-immutable-notice","spdx":"oml-spdx-detail"},{"assignment":true,"close":"THE PERFORMANCE OF THIS SOFTWARE.","count":280,"edition":"tekhvc-captured-reference","entity":"b535e38fc6c0427e91b33293826f17ca","fileDigest":"2c0aa86df3f8f34f4dcc021d591b50e68d3178c930d20f67e7d2fd6dc62ffc63","key":"TekHVC","name":"TekHVC License","open":"Code and supporting documentation (c) Copyright 1990 1991 Tektronix","source":"tekhvc-immutable-notice","spdx":"tekhvc-spdx-detail"},{"assignment":true,"close":"FITNESS FOR HIGH RISK ACTIVITIES.","count":185,"edition":"widget-workshop-captured-reference","entity":"312483af408941e1a0e27fde6e2dd5ae","fileDigest":"91d8c8ed596d2beda7da9dd68c9ae1d325c673822e3ccfc8a4091e121c99a316","key":"Widget-Workshop","name":"Widget Workshop License","open":"Copyright (c) 1996 Widget Workshop","source":"widget-workshop-immutable-notice","spdx":"widget-workshop-spdx-detail"}];
const revision = "31ba1a50e5397e00a304dbadc76531740e89ee48";
const tag = JSON.parse(load("spdx-3290-tag").source_text);
const releasePin = tag.tag === "v3.29.0" && tag.object.sha === revision;
const decision = load("four-notice-decisions").source_text;
const subjects = load("four-notice-subject-assignments").source_text;
const tokenize = text => text.toLowerCase().match(/[\p{L}\p{N}]+/gu) ?? [];
const equal = (left, right) => left.length === right.length && left.every((word, index) => word === right[index]);
const normalize = text => text.split(/\r?\n/u).map(line => line.trim().replace(/^[/*#]+|[/*#]+$/gu, "").trim())
    .join(" ").replace(/\s+/gu, " ");

const results = {};
for (const spec of specs) {
    const file = load(spec.source);
    const source = normalize(file.source_text);
    const opening = source.indexOf(spec.open);
    const closing = source.indexOf(spec.close, opening);
    if (opening < 0 || closing < opening) throw new Error("Missing retained notice boundary");
    const exact = source.slice(opening, closing + spec.close.length);
    const notice = tokenize(exact);
    const record = JSON.parse(load(spec.spdx).source_text);
    const fixed = tokenize(record.licenseText);
    const row = decision.split("\n").filter(line => line.startsWith("| " + spec.entity + " |"));
    const editorial = row.length === 1 && row[0].includes("| " + spec.key + " |") &&
        row[0].includes("| " + spec.name + " |") && row[0].includes("| " + spec.edition + " |") &&
        row[0].includes("| " + spec.fileDigest + " |") &&
        decision.includes("historical references of kind `license`");
    const assignment = !spec.assignment || subjects.split("\n").some(line =>
        line.includes("`" + spec.entity + "`") && line.includes("`e-" + spec.entity + "`"));
    const exactFileDigest = file.sha256 === spec.fileDigest;
    results[spec.key + "/identity"] = {exactFileDigest, editorial, assignment,
        normalizedMatch: notice.length === spec.count,
        alteredControlRejected: row.length === 1 && !row[0].includes("| " + spec.name + " altered |"),
        tokenCounts: [notice.length, spec.count]};
    results[spec.key + "/mapping"] = {exactFileDigest, releasePin,
        normalizedMatch: notice.length === spec.count && equal(notice, fixed),
        alteredControlRejected: !equal(["altered", ...notice.slice(1)], fixed),
        tokenCounts: [notice.length, fixed.length],
        catalogIdentifier: record.licenseId === spec.key && record.isDeprecatedLicenseId === false};
}
text("NOTICE-OBSERVATION " + JSON.stringify(results));
