const specifications = [{"count":255,"id":"BSD-3-Clause-No-Nuclear-License-2014","scope":{"end":10012,"sha256":"5393583ac6d8dbe1b848e77d170e441a8660adbcf41762d28e44c2cc7ac46b57","start":8267},"selection":["Copyright © 2008, 2014","maintenance of any nuclear facility.","html"],"url":"https://web.archive.org/web/20150906075957id_/https://java.net/projects/javaeetutorial/pages/BerkeleyLicense"},{"count":257,"id":"BSD-3-Clause-No-Nuclear-Warranty","scope":{"end":4731,"sha256":"4b567dfa208aaa61e0bf7e4a90e4d0c86c715205d3c4621b1a39331eef285c39","start":2951},"selection":["Copyright (c) 2003-2005 Sun Microsystems","maintenance of any nuclear facility.","plain"],"url":"https://raw.githubusercontent.com/jogamp/gluegen/0e7903556908438018a00f71c74c200b58776af4/LICENSE.txt"},{"count":240,"id":"BSD-Advertising-Acknowledgement","scope":{"end":3762,"sha256":"deb71e19bf11ac55ecfa05580c85223531294ca854f9f4a4faf273e2aa359f59","start":1775},"selection":["Copyright (c) 2001 David Giffin","possibility of such damage.","advertising"],"url":"https://raw.githubusercontent.com/python-excel/xlrd/d8302dc39b16c03d643ef1eee89605c2e007ed2b/LICENSE"},{"count":264,"id":"BSD-Mark-Modifications","scope":{"end":12192,"sha256":"a1560764f750569ce03e9323a8809a4e57ef54082898a2eb59ae2ef1508142a4","start":10368},"selection":["Copyright 1993, Geoff Kuenning","possibility of such damage.","aspell"],"url":"https://sources.debian.org/data/main/a/aspell-en/2020.12.07-0-1.1/Copyright"},{"count":980,"id":"BSD-Protection","scope":{"end":10226,"sha256":"720cfca25e7e4ce1fc13c5bc127cab2f1b41b9433a78d0b1cfd1a432d1c172d1","start":3783},"selection":["BSD Protection License\nFebruary 2002","possibility of such damages.","wiki-export"],"url":"https://fedoraproject.org/wiki/Special:Export/Licensing/BSD_Protection_License"},{"count":405,"id":"FreeBSD-DOC","scope":{"end":2832,"sha256":"de4aa6586966cb7816e6500aae52078f6430896f8bb7355b0b8c6a70edc35c43","start":104},"selection":["Copyright 1994-","This notice shall appear on any product containing this material.","docbook"],"url":"https://raw.githubusercontent.com/freebsd/freebsd-doc/eb4b89b8d31574df0a18fc5f7562181ccd6eecd6/website/content/en/copyright/freebsd-doc-license.adoc"}];
const body = key => load(key).source_text;
const json = key => JSON.parse(body(key));
const release = json("spdx-3290-data-release-tag");
const fixedRelease = release.tag === "v3.29.0" && release.object.sha === "31ba1a50e5397e00a304dbadc76531740e89ee48";
const words = value => value.toLowerCase().replace(/©/gu, "(c)").match(/[\p{L}\p{N}]+/gu) ?? [];
const same = (a, b) => a.length === b.length && a.every((word, i) => word === b[i]);
function bounded(value, begin, end) {
    const start = value.indexOf(begin);
    if (start < 0) throw new Error("Missing notice start");
    const pattern = end.split(/\s+/u).map(word => word.replace(/[.*+?^${}()|[\]\\]/gu, "\\$&")).join("\\s+");
    const ending = new RegExp(pattern, "iu").exec(value.slice(start));
    if (!ending) throw new Error("Missing notice end");
    return value.slice(start, start + ending.index + ending[0].length);
}

const result = {};
for (const {id, url, count, selection, scope} of specifications) {
    const slug = id.toLowerCase();
    const applied = load(slug + "-applied-notice-reference");
    const detail = json(slug + "-spdx-3290-detail");
    const fixed = body(slug + "-spdx-3290-text");
    const [begin, end, form] = selection;
    let source = bounded(applied.source_text, begin, end);
    let expected = words(fixed);
    let context;
    let control;
    if (form === "html") {
        source = source.replace(/<[^>]*>/gu, " ").replace(/&quot;/gu, '"');
        context = /2008, 2014 Oracle/u.test(source) && /not designed, licensed or intended/u.test(source);
        control = !same(words(source.replace("licensed", "authorized")), expected);
    } else if (form === "plain") {
        context = /2003-2005 Sun Microsystems/u.test(source) && /not designed or intended/u.test(source);
        control = !same(words(source.replace("not designed or intended", "not designed, licensed or intended")), expected);
    } else if (form === "advertising") {
        source = source.replace(/^\s*\* ?/gmu, "");
        const extra = "Based on the the Java version: Andrew Khan Copyright (c) 2000.";
        context = source.includes(extra) && /advertising/iu.test(source) && /redistribution/iu.test(source);
        control = !same(words(source), expected);
        source = source.replace(extra, "");
    } else if (form === "wiki-export") {
        context = /<title>Licensing\/BSD Protection License<\/title>[\s\S]*?<revision>\s*<id>145961<\/id>/u.test(applied.source_text) &&
            /closed/iu.test(source) && /open/iu.test(source);
        control = !same(words(source.replace("February 2002", "February 2003")), expected);
    } else if (form === "aspell") {
        expected = words(bounded(fixed, begin, end));
        context = source.includes("(clause 4 removed with permission from Geoff Kuenning)") &&
            source.includes("5. The name of Geoff Kuenning");
        control = !same(words(source), expected);
        source = source.replace("5. The name of Geoff Kuenning", "4. The name of Geoff Kuenning");
    } else {
        expected = words(bounded(fixed, begin, end).replace(/^\s*[12]\.\s+/gmu, "").replace(/©/gu, ""));
        context = /SGML DocBook/u.test(source) && /IEEE/u.test(source) && /The Open Group/u.test(source);
        control = !same(words(source), expected);
        source = source.replace("POSIX(R)", "POSIX").replace("Copyright(C)", "Copyright");
    }
    const observed = words(source);
    result[id] = {
        fixedRelease,
        exactSource: applied.url === url,
        correctDetail: detail.licenseId === id && detail.isDeprecatedLicenseId === false &&
            detail.licenseText.trimEnd() === fixed.trimEnd(),
        exactScope: context && applied.ranges.some(range =>
            range.start === scope.start && range.end === scope.end && range.sha256 === scope.sha256),
        tokenCounts: [observed.length, expected.length],
        normalizedMatch: expected.length === count && same(observed, expected),
        alteredControlRejected: control && !same(["unrelated", ...observed.slice(1)], expected),
    };
}
text("NOTICE-OBSERVATION " + JSON.stringify(result));
