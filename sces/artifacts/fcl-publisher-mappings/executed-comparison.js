const observations = [{"id": "Keygen FCL-1.0-MIT", "variant": "mit", "uuid": "017c988ca62b4c5fa607e86aa1a10b4a", "grant": "MIT license", "abbreviation": "FCL-1.0-MIT"}, {"id": "Keygen FCL-1.0-ALv2", "variant": "alv2", "uuid": "4013dad1ba30417e9448cedd6e2d7d70", "grant": "Apache License, Version 2.0", "abbreviation": "FCL-1.0-ALv2"}];
const marker = "## Terms and Conditions";
const future = "## Grant of Future License";
const keyClause = "license key functionality";
const words = value => value.match(/[\p{L}\p{N}]+/gu) ?? [];
const source = (variant, item) => load(`fcl-1-0-${variant}-${item}`);
const template = variant => source(variant, "template").source_text;
const operative = text => text.slice(text.indexOf(marker));
const common = text => text.slice(text.indexOf(marker), text.indexOf(future));
const result = {};
for (const item of observations) {
    const candidate = JSON.parse(source(item.variant, "candidate").source_text);
    const first = template(item.variant);
    const applied = source(item.variant, "applied").source_text;
    const comparator = source(item.variant, "fsl-control").source_text;
    const other = template(item.variant === "mit" ? "alv2" : "mit");
    if ([first, applied, other].some(text => !text.includes(marker) || !text.includes(future))) {
        throw new Error("Operative passage boundaries absent");
    }
    const a = operative(first);
    const b = operative(applied);
    const grant = first.slice(first.indexOf(future)).replace(/\s+/gu, " ");
    const alternative = other.slice(other.indexOf(future));
    result[item.id] = {
        candidateMatches: candidate.id === item.uuid && candidate.disposition === "unresolved" &&
            candidate.origin.kind === "publisher" && candidate.origin.identifier === item.id &&
            candidate.origin.revision === "1.0" && candidate.origin.source === source(item.variant, "template").url,
        exactEditionAndAbbreviation: first.startsWith("# Fair Core License, Version 1.0,") &&
            first.slice(0, first.indexOf(marker)).includes(item.abbreviation),
        identicalCommonTermsDifferentFutureGrant: common(first) === common(other) &&
            grant.includes(item.grant) && !alternative.replace(/\s+/gu, " ").includes(item.grant) &&
            grant.includes("second anniversary of the date we make the Software available"),
        fixedFslDiffersInKeyClause: a.includes(keyClause) && !comparator.includes(keyClause) && a !== comparator,
        openingNoticeExcluded: first.slice(0, first.indexOf(marker)) !== applied.slice(0, applied.indexOf(marker)),
        tokenCounts: [words(a).length, words(b).length],
        normalizedMatch: a === b,
        alteredControlRejected: a !== b.replace("second", "third") && a !== operative(other),
    };
}
text("NOTICE-OBSERVATION " + JSON.stringify(result));
