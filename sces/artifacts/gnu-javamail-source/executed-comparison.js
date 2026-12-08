const id = "gnu-javamail-exception";
const fixed = load(id + "-spdx-3290-text").source_text;
const detail = JSON.parse(load(id + "-spdx-3290-detail").source_text);
const tag = JSON.parse(load("spdx-3290-data-release-tag").source_text);
const publisher = load("gnu-javamail-publisher-release").source_text;
const first = load(id + "-applied-notice-reference").source_text;
const second = load("gnu-javamail-read-only-message-reference").source_text;
const marker = "As a special exception";
const words = value => value.toLowerCase().match(/[\p{L}\p{N}]+/gu) ?? [];
const same = (a, b) => a.length === b.length && a.every((word, index) => word === b[index]);

function header(source, declaration, end) {
    if (!source.startsWith("/*") || source.indexOf("*/") + 2 !== end || !source.includes(declaration)) {
        throw new Error("The leading header or expected package declaration is absent");
    }
    return source.slice(2, end - 2).split("\n")
        .map(line => line.replace(/^\s*\*\s?/u, "")).join(" ").trim().replace(/\s+/gu, " ");
}

const a = header(first, "package gnu.mail.handler;", 1216);
const b = header(second, "package gnu.mail.providers;", 1215);
if (!a.includes(marker) || !b.includes(marker)) throw new Error("Exception start marker absent");
const passages = [a.slice(a.indexOf(marker)), b.slice(b.indexOf(marker))];
const expected = words(fixed);
const result = {
    identifierMatches: detail.licenseExceptionId === id,
    nondeprecated: detail.isDeprecatedLicenseId === false,
    detailTextMatches: detail.licenseExceptionText.trimEnd() === fixed.trimEnd(),
    exactRelease: tag.tag === "v3.29.0" && tag.object.sha === "31ba1a50e5397e00a304dbadc76531740e89ee48",
    upstreamIdentifiesRelease: /https?:\/\/ftp\.gnu\.org\/gnu\/classpathx\/mail-1\.1\.2\.tar\.gz/u.test(publisher),
    bothSpecimensUseGpl2OrLaterWording: [a, b].every(text => text.includes(
        "the terms of the GNU General Public License as published by the Free Software Foundation; either version 2 of the License, or (at your option) any later version.")),
    disclaimerReferencesDiffer: a.includes("See the GNU Lesser General Public License for more details.") &&
        b.includes("See the GNU General Public License for more details."),
    tokenCounts: [...passages.map(text => words(text).length), expected.length],
    normalizedMatch: expected.length === 57 && passages.every(text => same(words(text), expected)),
    alteredControlRejected: passages.every(text => !same(words(text.replace("does not", "does now")), expected)),
};
text("NOTICE-OBSERVATION " + JSON.stringify({[id]: result}));
