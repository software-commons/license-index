const witness = load("bsd-4-clause-uc-applied-notice-reference");
const index = load("berkeley-notice-references-2026-11-28");
const subject = "e5451ae80c5c4e9aa9f12e13b955bf62";
const expected = [subject, "Regents four-clause notice preserved in the 4.4BSD documentation",
    "bsd-4-clause-uc-documentary-notice",
    "sha256:4095f8b92511931fc5cac7c94567bc05fe3c821a6778ad1091d3ce4dbda234f8", "historical", "license"];
const rows = index.source_text.split(/\r?\n/).filter(line => line.startsWith("| `" + subject + "` |"));
const row = rows.length === 1 ? rows[0].split("|").slice(1, -1)
    .map(value => value.trim().replace(/^`|`$/g, "")) : [];
const start = witness.source_text.indexOf("Redistribution and use in source and binary forms");
const end = witness.source_text.toLowerCase().indexOf("possibility of such damage.", start);
const addendum = witness.source_text.indexOf("July 22, 1999");
const result = {
    exactIndexRow: row.length === expected.length && row.every((value, i) => value === expected[i]),
    exactFreeBSDRange: witness.ranges.some(r => r.start === 364 && r.end === 1994 &&
        r.sha256 === "60fdfa0556b9dff36f32aaf73538606a283154a1b3d987acf1ba884be5eaec09"),
    originalNoticeDistinct: start >= 0 && end > start && addendum > end &&
        witness.source_text.slice(0, start).includes("Regents of the University of California") &&
        witness.source_text.slice(start, end).includes("All advertising materials"),
};
text(JSON.stringify(result));
