const specifications = [{"counts":[2949,2956],"edits":[{"end":19,"fixed":["51","franklin","st","fifth","floor","boston","ma","02110","1301","usa"],"source":["https","fsf","org"],"start":16},{"end":2658,"fixed":["http"],"source":["https"],"start":2657},{"end":2662,"fixed":["copyleft"],"source":["licenses"],"start":2661}],"id":"GFDL-1.1","publisherHash":"1040f0fffcf5a73398512aaa3f7cf89b7e4bb8feb13c661ad71184e015c7fcb6","publisherUrl":"https://www.gnu.org/licenses/old-licenses/fdl-1.1.txt","replacements":["GFDL-1.1-only","GFDL-1.1-or-later"],"version":"1.1"},{"counts":[3322,3329],"edits":[{"end":21,"fixed":["51","franklin","st","fifth","floor","boston","ma","02110","1301","usa"],"source":["https","fsf","org"],"start":18},{"end":3018,"fixed":["http"],"source":["https"],"start":3017},{"end":3022,"fixed":["copyleft"],"source":["licenses"],"start":3021}],"id":"GFDL-1.2","publisherHash":"2652c22ba086f92e55ae4a9f9c890ad4766ffd7814a73d318e22a597edf857a4","publisherUrl":"https://www.gnu.org/licenses/old-licenses/fdl-1.2.txt","replacements":["GFDL-1.2-only","GFDL-1.2-or-later"],"version":"1.2"},{"counts":[3748,3748],"edits":[{"end":22,"fixed":["http"],"source":["https"],"start":21},{"end":3181,"fixed":["http"],"source":["https"],"start":3180},{"end":3185,"fixed":["copyleft"],"source":["licenses"],"start":3184}],"id":"GFDL-1.3","publisherHash":"110535522396708cea37c72a802c5e7e81391139f5f7985631c93ef242b206a4","publisherUrl":"https://www.gnu.org/licenses/fdl-1.3.txt","replacements":["GFDL-1.3-only","GFDL-1.3-or-later"],"version":"1.3"}];
const release = JSON.parse(load("spdx-3290-data-release-tag").source_text);
const fixedRelease = release.tag === "v3.29.0" &&
    release.object.sha === "31ba1a50e5397e00a304dbadc76531740e89ee48";
const words = value => value.toLowerCase().match(/[\p{L}\p{N}]+/gu) ?? [];
const same = (a, b) => a.length === b.length && a.every((token, index) => token === b[index]);

function reconcile(observed, changes) {
    const updated = observed.slice();
    for (const change of changes.slice().reverse()) {
        if (!same(updated.slice(change.start, change.end), change.source)) throw new Error("Unexpected display variation");
        updated.splice(change.start, change.end - change.start, ...change.fixed);
    }
    return updated;
}

const observations = {};
for (const {id, version, publisherUrl, publisherHash, counts, edits, replacements} of specifications) {
    const slug = id.toLowerCase().replaceAll(".", "-");
    const publisher = load(slug + "-applied-notice-reference");
    const fixed = load(slug + "-spdx-3290-text").source_text;
    const xml = load(slug + "-spdx-3290-xml").source_text;
    const peer = load(slug + "-only-spdx-3290-text").source_text;
    const observed = words(publisher.source_text);
    const expected = words(fixed);
    observations[id] = {
        fixedRelease,
        exactSource: publisher.url === publisherUrl && publisher.sha256 === publisherHash,
        exactEdition: publisher.source_text.includes("Version " + version + ",") &&
            publisher.source_text.includes("0. PREAMBLE") && publisher.source_text.includes("ADDENDUM:"),
        correctReleaseRecord: xml.includes('licenseId="' + id + '"') && xml.includes('deprecatedVersion="3.0"') &&
            same([...xml.matchAll(/<obsoletedBy(?:\s[^>]*)?>([^<]+)<\/obsoletedBy>/g)].map(match => match[1]), replacements),
        acceptedCatalogTextMatches: fixed.trimEnd() === peer.trimEnd(),
        tokenCounts: [observed.length, expected.length],
        normalizedMatch: same([observed.length, expected.length], counts) && same(reconcile(observed, edits), expected),
        alteredControlRejected: !same(reconcile(["unrelated", ...observed.slice(1)], edits), expected),
    };
}
text("NOTICE-OBSERVATION " + JSON.stringify(observations));
