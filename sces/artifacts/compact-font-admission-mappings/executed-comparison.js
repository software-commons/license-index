const pins = {"counts":{"Adobe-Utopia":[86,69],"Bitstream-Charter":[92,92],"Bitstream-Vera":[378,378],"IPA":[1437,1437],"Lucida-Bitmap-Fonts":[473,473],"ParaType-Free-Font-1.3":[310,310]},"cp1251":"ЂЃ‚ѓ„…†‡€‰Љ‹ЊЌЋЏђ‘’“”•–—�™љ›њќћџ ЎўЈ¤Ґ¦§Ё©Є«¬­®Ї°±Ііґµ¶·ё№є»јЅѕїАБВГДЕЖЗИЙКЛМНОПРСТУФХЦЧШЩЪЫЬЭЮЯабвгдежзийклмнопрстуфхцчшщъыьэюя","entities":{"&gt;":">","&lt;":"<","&quot;":"\""},"identifiers":["Adobe-Utopia","Bitstream-Charter","Bitstream-Vera","IPA","Lucida-Bitmap-Fonts","ParaType-Free-Font-1.3"],"ipa":[{"catalog_end":58,"catalog_start":57,"fixed":["1"],"source":[],"source_end":57,"source_start":57},{"catalog_end":75,"catalog_start":74,"fixed":["2"],"source":[],"source_end":73,"source_start":73},{"catalog_end":91,"catalog_start":90,"fixed":["3"],"source":[],"source_end":88,"source_start":88},{"catalog_end":166,"catalog_start":165,"fixed":["4"],"source":[],"source_end":162,"source_start":162},{"catalog_end":211,"catalog_start":210,"fixed":["5"],"source":[],"source_end":206,"source_start":206},{"catalog_end":300,"catalog_start":299,"fixed":["6"],"source":[],"source_end":294,"source_start":294},{"catalog_end":309,"catalog_start":308,"fixed":["7"],"source":[],"source_end":302,"source_start":302},{"catalog_end":329,"catalog_start":328,"fixed":["8"],"source":[],"source_end":321,"source_start":321},{"catalog_end":444,"catalog_start":443,"fixed":["1"],"source":[],"source_end":435,"source_start":435},{"catalog_end":471,"catalog_start":470,"fixed":["2"],"source":[],"source_end":461,"source_start":461},{"catalog_end":499,"catalog_start":498,"fixed":["3"],"source":[],"source_end":488,"source_start":488},{"catalog_end":545,"catalog_start":544,"fixed":["4"],"source":[],"source_end":533,"source_start":533},{"catalog_end":574,"catalog_start":573,"fixed":["5"],"source":[],"source_end":561,"source_start":561},{"catalog_end":625,"catalog_start":624,"fixed":["6"],"source":[],"source_end":611,"source_start":611},{"catalog_end":672,"catalog_start":671,"fixed":["7"],"source":[],"source_end":657,"source_start":657},{"catalog_end":731,"catalog_start":730,"fixed":["1"],"source":[],"source_end":715,"source_start":715},{"catalog_end":970,"catalog_start":969,"fixed":["2"],"source":[],"source_end":953,"source_start":953},{"catalog_end":1033,"catalog_start":1032,"fixed":["3"],"source":[],"source_end":1015,"source_start":1015},{"catalog_end":1181,"catalog_start":1180,"fixed":["4"],"source":[],"source_end":1162,"source_start":1162},{"catalog_end":1227,"catalog_start":1226,"fixed":["1"],"source":[],"source_end":1207,"source_start":1207},{"catalog_end":1263,"catalog_start":1262,"fixed":["2"],"source":[],"source_end":1242,"source_start":1242},{"catalog_end":1357,"catalog_start":1356,"fixed":["1"],"source":[],"source_end":1335,"source_start":1335},{"catalog_end":1427,"catalog_start":1426,"fixed":["2"],"source":[],"source_end":1404,"source_start":1404}],"paraRange":{"end":10178,"sha256":"de574b253b994b65664fe7cf57a86eef6b071d05cbaa6a9d7dd1f5874fee35e4","start":8176},"sourceAliases":{"Adobe-Utopia":"xorg-utopia-copying","Bitstream-Charter":"xorg-charter-copying","Bitstream-Vera":"bitstream-vera-distribution-copying","Lucida-Bitmap-Fonts":"xorg-lucida-copying"},"utopia":{"catalog_end":45,"catalog_start":45,"fixed":[],"source":["copyright","c","1989","adobe","systems","incorporated","utopia","r","utopia","is","a","registered","trademark","of","adobe","systems","incorporated"],"source_end":62,"source_start":45}};

const tag = JSON.parse(load("spdx-3290-data-release-tag").source_text);
const fixedRelease = tag.tag === "v3.29.0" && tag.object.sha === "31ba1a50e5397e00a304dbadc76531740e89ee48";
const words = text => text.toLowerCase().match(/[\p{L}\p{N}]+/gu) ?? [];
const same = (left, right) => left.length === right.length && left.every((value, index) => value === right[index]);
function scope(text, first, last) {
    const dense = text.replace(/\s+/gu, " ");
    const start = dense.indexOf(first), end = dense.indexOf(last, start);
    if (start < 0 || end < 0) throw new Error("Missing exact scope boundary");
    return dense.slice(start, end + last.length);
}
function plain(html) {
    return html.replace(/<[^>]+>/gu, " ").replace(/&(?:#[0-9]+|#x[0-9a-f]+|[a-z][a-z0-9]+);/giu, entity => {
        if (entity.startsWith("&#x")) return String.fromCodePoint(parseInt(entity.slice(3, -1), 16));
        if (entity.startsWith("&#")) return String.fromCodePoint(Number(entity.slice(2, -1)));
        return pins.entities[entity] ?? entity;
    });
}
function decodePara(observation) {
    if (observation.body_encoding !== "base64") throw new Error("Expected original Base64 bytes");
    const table = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/";
    const raw = [];
    let accumulator = 0, bits = 0;
    for (const character of observation.body_base64.replace(/=+$/u, "")) {
        const part = table.indexOf(character);
        if (part < 0) throw new Error("Invalid Base64 byte");
        accumulator = (accumulator << 6) | part;
        bits += 6;
        if (bits >= 8) {
            raw.push((accumulator >> (bits - 8)) & 255);
            bits -= 8;
        }
    }
    return plain(raw.slice(pins.paraRange.start, pins.paraRange.end).map(byte => byte < 128
        ? String.fromCharCode(byte) : pins.cp1251[byte - 128]).join(""));
}
const ipaFirst = "The Licensor provides the Licensed Program";
const ipaLast = "This Agreement shall be construed under the laws of Japan.";
const osi = JSON.parse(load("ipa-osi").source_text);
const moji = JSON.parse(load("ipa-moji").source_text);
const ipaOsi = scope(plain(osi.content.rendered), ipaFirst, ipaLast);
const ipaMoji = words(scope(plain(moji.content.rendered), ipaFirst, ipaLast));
const paraFirst = "Copyright (c) 2009, ParaType Ltd. All Rights Reserved.";
const paraLast = "OTHER DEALINGS IN THE FONT SOFTWARE. ParaType Ltd";
const results = {};
for (const identifier of pins.identifiers) {
    const alias = identifier.toLowerCase().replaceAll(".", "-");
    const fixed = load(alias + "-spdx-text").source_text;
    const detail = JSON.parse(load(alias + "-spdx-detail").source_text);
    const raw = pins.sourceAliases[identifier] ? load(pins.sourceAliases[identifier]).source_text : "";
    let publisher = raw, catalogue = fixed, exactSourceAdjustment = true;
    if (identifier === "Bitstream-Vera") {
        publisher = scope(raw.split("The fonts are distributed under the following copyright:")[1], "Copyright", "fonts at gnome dot org.");
    } else if (identifier === "ParaType-Free-Font-1.3") {
        publisher = decodePara(load("paratype-archived-issuer"));
        catalogue = scope(fixed, paraFirst, paraLast);
    } else if (identifier === "IPA") {
        publisher = ipaOsi;
        catalogue = scope(fixed, ipaFirst, ipaLast);
        const fixedWords = words(catalogue);
        const removals = new Map(pins.ipa.map(edit => [edit.catalog_start, edit.fixed[0]]));
        const reduced = fixedWords.filter((value, index) => !removals.has(index));
        exactSourceAdjustment = osi.id === 564 && moji.id === 2994 && removals.size === 23
            && [...removals].every(([index, value]) => fixedWords[index] === value) && same(reduced, ipaMoji);
    }
    const a = words(publisher), b = words(catalogue);
    let compared = a;
    if (identifier === "Adobe-Utopia") {
        const edit = pins.utopia;
        const omission = a.slice(edit.source_start, edit.source_end);
        compared = [...a.slice(0, edit.source_start), ...a.slice(edit.source_end)];
        exactSourceAdjustment = same(omission, edit.source) && omission.length === 17 && edit.fixed.length === 0;
    }
    results[identifier] = {fixedRelease, pinnedDetail: detail.licenseId === identifier && detail.licenseText.trimEnd() === fixed.trimEnd(),
        exactSourceAdjustment, normalizedMatch: same(compared, b) && same([a.length, b.length], pins.counts[identifier]),
        alteredControlRejected: !same(["unrelated", ...compared.slice(1)], b),
        tokenCounts: [a.length, b.length]};
}
text("NOTICE-OBSERVATION " + JSON.stringify(results));
