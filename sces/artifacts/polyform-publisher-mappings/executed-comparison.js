const observations = [{"id": "PolyForm Project Strict 1.0.0", "variant": "strict", "uuid": "0902b3067e244d53ab3f833525b9e158", "name": "PolyForm Strict License 1.0.0", "clause": "making changes or new works based on the software", "file": "PolyForm-Strict-1.0.0.md", "commit": "a2316cfa35d3947fdc5af4bcc1f321662bfd79d8"}, {"id": "PolyForm Project Free Trial 1.0.0", "variant": "free-trial", "uuid": "c20a92f4381d4cf2940a098e294a1a3a", "name": "PolyForm Free Trial License 1.0.0", "clause": "less than 32 consecutive calendar days", "file": "PolyForm-Free-Trial-1.0.0.md", "commit": "a2316cfa35d3947fdc5af4bcc1f321662bfd79d8"}, {"id": "PolyForm Project Internal Use 1.0.0", "variant": "internal-use", "uuid": "dd1442b21853463ba6f1c19a2adfc548", "name": "PolyForm Internal Use License 1.0.0", "clause": "you and your company is use for a permitted purpose", "file": "PolyForm-Internal-Use-1.0.0.md", "commit": "a2316cfa35d3947fdc5af4bcc1f321662bfd79d8"}];
const compact = text => text.trim().replace(/\s+/gu, " ");
const words = text => text.match(/[\p{L}\p{N}]+/gu) ?? [];
const readme = load("polyform-published-text-scope");
const terms = load("polyform-published-text-terms");
const textScope = "The license terms in `LICENSE.md` apply to the texts of published PolyForm licenses.";
const grant = "Each contributor licenses you to do everything with PolyForm licenses that would otherwise infringe that contributor's copyright in it.";
const changedCopies = 'If you make changes to a PolyForm license, you must remove all mention of "PolyForm" and polyformproject.org, as well.';
const result = {};
for (const item of observations) {
    const source = role => load(`polyform-${item.variant}-${role}`);
    const candidate = JSON.parse(source("candidate").source_text);
    const site = source("template");
    const repository = source("applied");
    const a = compact(site.source_text);
    const b = compact(repository.source_text);
    result[item.id] = {
        sourceAndEditionMatch: candidate.id === item.uuid && candidate.disposition === "unresolved" &&
            candidate.origin.kind === "publisher" && candidate.origin.identifier === item.id &&
            candidate.origin.source === site.url && candidate.origin.name === item.name &&
            candidate.origin.revision === "1.0.0" && a.startsWith(`# ${item.name} `),
        bothContainEditionClause: a.includes(item.clause) && b.includes(item.clause),
        distinctRawRepresentations: site.source_text !== repository.source_text,
        tokenCounts: [words(a).length, words(b).length],
        normalizedMatch: a === b,
        alteredControlRejected: a !== b.replace(item.clause, "changed control"),
    };
    const key = `polyform-${item.variant}-1-0-0-document-reuse`;
    result[key] = {
        samePublisherCommit: [readme, terms, repository].every(record => record.url.includes(`/${item.commit}/`)),
        publishedFormListed: readme.source_text.includes(`./${item.file}`) && b.startsWith(`# ${item.name} `),
        textLicenseApplies: compact(readme.source_text).includes(textScope),
        contributorCopyrightGrant: compact(terms.source_text).includes(grant),
        removalConditionAppliesToChanges: compact(terms.source_text).includes(changedCopies),
        normalizedMatch: a === b,
        alteredControlRejected: !compact(terms.source_text.replace("make changes", "make copies")).includes(changedCopies),
    };
}
text("NOTICE-OBSERVATION " + JSON.stringify(result));
