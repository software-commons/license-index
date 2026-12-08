const specifications = [{"adjustments":[["fixed-front-matter","CERN OHL v1.1\n2011-07-08 - CERN, Geneva, Switzerland"]],"count":1282,"id":"CERN-OHL-1.1","scope":{"end":8108,"sha256":"1bfe1ff5d9997a187369f5f9a70a4801640f824962afbf6a72ef6189a26a0034","start":0},"url":"https://gitlab.com/ohwr/project/cernohl/-/wikis/uploads/33a541feca58613f9b5b6f837f5ab62f/CERNOHLv1_1.txt"},{"adjustments":[["fixed-front-matter","CERN OHL v1.2\n2013-09-06 - CERN, Geneva, Switzerland"]],"count":1448,"id":"CERN-OHL-1.2","scope":{"end":9153,"sha256":"60142a73e57a208d178a74fd43ad37badaa95d552108c13c614d8c1e26c4c366","start":0},"url":"https://gitlab.com/ohwr/project/cernohl/-/wikis/uploads/505f27c2a8a10e528b079be3c9d876c5/cern_ohl_v_1_2.txt"},{"adjustments":[["patent-clause","patent licence","patent license"],["3.4","provided that You:","provided that:"],["3.4","a) comply","a) You comply"],["3.4","b) provide a copy","b) You provide a copy"]],"count":1361,"id":"CERN-OHL-P-2.0","scope":{"end":8852,"sha256":"6e471d647db50527d0c75ee5f1a55a74012ab177c73282bef0bdc7f6562b7ded","start":0},"url":"https://gitlab.com/ohwr/project/cernohl/-/wikis/uploads/3eff4154d05e7a0459f3ddbf0674cae4/cern_ohl_p_v2.txt"},{"adjustments":[["patent-clause","patent licence","patent license"]],"count":2043,"id":"CERN-OHL-S-2.0","scope":{"end":13419,"sha256":"253ad3f89603e728abfa60c36fbcaf8225cf55c1eab12725f19fb3d74d647f3a","start":0},"url":"https://gitlab.com/ohwr/project/cernohl/-/wikis/uploads/819d71bea3458f71fba6cf4fb0f2de6b/cern_ohl_s_v2.txt"},{"adjustments":[["patent-clause","patent licence","patent license"]],"count":2216,"id":"CERN-OHL-W-2.0","scope":{"end":14540,"sha256":"9682f98d4fe43f33e618a14da9b324f7b4c170fdc811ea261041898e4e0744ce","start":0},"url":"https://gitlab.com/ohwr/project/cernohl/-/wikis/uploads/82b567f43ce515395f7ddbfbad7a8806/cern_ohl_w_v2.txt"}];
const body = key => load(key).source_text;
const json = key => JSON.parse(body(key));
const release = json("spdx-3290-data-release-tag");
const fixedRelease = release.tag === "v3.29.0" && release.object.sha === "31ba1a50e5397e00a304dbadc76531740e89ee48";
const words = value => value.toLowerCase().match(/[\p{L}\p{N}]+/gu) ?? [];
const same = (a, b) => a.length === b.length && a.every((word, i) => word === b[i]);
const result = {};
for (const {id, url, count, adjustments, scope} of specifications) {
    const slug = id.toLowerCase().replaceAll(".", "-");
    const applied = load(slug + "-applied-notice-reference");
    const detail = json(slug + "-spdx-3290-detail");
    const fixed = body(slug + "-spdx-3290-text");
    let source = applied.source_text;
    let target = fixed;
    let context = true;
    for (const [kind, before, after] of adjustments) {
        if (kind === "fixed-front-matter") {
            const first = /^CERN OPEN HARDWARE LICENCE v1\.[12]/imu.exec(target);
            context = context && Boolean(first) && target.slice(0, first?.index).trim() === before;
            if (!first) throw new Error("Missing SPDX title");
            target = target.slice(first.index);
        } else if (kind === "patent-clause") {
            context = context && source.split(before).length === 2;
            source = source.replace(before, after);
        } else {
            const start = source.indexOf("3.4 You may Convey");
            const ending = "Convey Covered Source or modified Covered Source.";
            const finish = source.indexOf(ending, start);
            if (start < 0 || finish < start) throw new Error("Missing clause 3.4 scope");
            const stop = finish + ending.length;
            const clause = source.slice(start, stop);
            context = context && kind === "3.4" && clause.split(before).length === 2;
            source = source.slice(0, start) + clause.replace(before, after) + source.slice(stop);
        }
    }
    const observed = words(source);
    const expected = words(target);
    result[id] = {
        fixedRelease,
        exactSource: applied.url === url,
        correctReleaseRecord: detail.licenseId === id && detail.isDeprecatedLicenseId === false &&
            same(words(detail.licenseText), words(fixed)),
        exactScope: context && scope.start === 0 && scope.end === applied.bytes && applied.ranges.some(range =>
            range.start === scope.start && range.end === scope.end && range.sha256 === scope.sha256),
        tokenCounts: [observed.length, expected.length],
        normalizedMatch: expected.length === count && same(observed, expected),
        alteredControlRejected: !same(words(applied.source_text), words(fixed)) &&
            !same(["unrelated", ...observed.slice(1)], expected),
    };
}
text("NOTICE-OBSERVATION " + JSON.stringify(result));
