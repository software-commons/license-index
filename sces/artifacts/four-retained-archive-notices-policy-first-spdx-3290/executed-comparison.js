const specs = [{"assignment":false,"close":"Diane Bruce va3db","count":51,"edition":"wwl-captured-reference","entity":"0e4c24c88e5446b89f61e840d496b165","fileDigest":"48250f26facc529b2e00a1b0387c5cb25a1cb5cbb08500d573b80f150ba1340e","key":"wwl","name":"WWL License","open":"<db@FreeBSD.ORG> wrote this file","source":"wwl-immutable-notice","spdx":"wwl-spdx-detail"},{"assignment":false,"close":"responsible for any problems with it.","count":39,"edition":"zeeff-captured-reference","entity":"55b4ff8aca2d452495078a7b7b369edc","fileDigest":"3af5006c0c0de423005cb03ce6e37182bcea236def03feb27f2a1339a67c1531","key":"Zeeff","name":"Zeeff License","open":"Copyright 1988 Jon Zeeff","source":"zeeff-immutable-notice","spdx":"zeeff-spdx-detail"},{"assignment":false,"close":"<mark@mielke.cc>","count":71,"edition":"soundex-captured-reference","entity":"e009ce392fda4de087f1449041e35206","fileDigest":"9889467dde416741d8928e9406a0d336b208a36ed30264e879125821ec463dbe","key":"Soundex","name":"Soundex License","open":"(c) Copyright 1998-2007 by Mark Mielke","source":"soundex-immutable-notice","spdx":"soundex-spdx-detail"},{"assignment":false,"close":"with your use of the work.","count":115,"edition":"wtfnmfpl-captured-reference","entity":"8e822f71bf344cad9fde919ba33ff69d","fileDigest":"6df8ba9fe56d5f63285a69130b3889d0386d147bc0a19f73d43acecb9b8737e7","key":"WTFNMFPL","name":"Do What The F*ck You Want To But It's Not My Fault Public License","open":"DO WHAT THE FUCK YOU WANT TO BUT IT'S NOT MY FAULT PUBLIC LICENSE","source":"wtfnmfpl-immutable-notice","spdx":"wtfnmfpl-spdx-detail"}];
const revision = "31ba1a50e5397e00a304dbadc76531740e89ee48";
const tag = JSON.parse(load("archive-notice-spdx-3290-tag").source_text);
const releasePin = tag.tag === "v3.29.0" && tag.object.sha === revision;
const decision = load("archive-notice-decisions").source_text;
const subjects = "";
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
