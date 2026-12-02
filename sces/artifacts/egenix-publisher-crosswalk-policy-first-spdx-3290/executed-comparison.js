const [spec] = [{"comparison":"bounded-pdf","detail":"egenix-spdx-3290-text","identifier":"eGenix","source":"egenix-publisher-document","streams":[{"bytes":7540,"object":88,"ops":56,"range":[4537,7664],"readerKey":"04b3c3509d2ff56b1c60b9d365102d57","sha256":"6abe3d21af0a53aa2da3d174b723884461ecfd45ef2c2ac00878c20c89c40475"},{"bytes":4546,"object":2,"ops":33,"range":[43329,45120],"readerKey":"d4f268f916af82e803f73b7b13352ebb","sha256":"d98449b3d6e2ce51b701e23987a2ae7046e9594cf7e2cdafbc48508ef56b72a8"}]}];
const release = JSON.parse(load("spdx-3290-tag").source_text);
const alphabet = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/";
const encoded = load(spec.source).body_base64.replace(/=+$/u, "");
const pdf = new Uint8Array(Math.floor(encoded.length * 6 / 8));
let accumulator = 0;
let available = 0;
let offset = 0;
for (const char of encoded) {
    const symbol = alphabet.indexOf(char);
    if (symbol < 0) throw new Error("Invalid source Base64");
    accumulator = (accumulator << 6) | symbol;
    available += 6;
    if (available >= 8) {
        available -= 8;
        pdf[offset++] = (accumulator >>> available) & 255;
    }
}
function inflatePage(stream, expectedSize) {
    const output = new Uint8Array(expectedSize);
    const widthOrder = [16, 17, 18, 0, 8, 7, 9, 6, 10, 5, 11, 4, 12, 3, 13, 2, 14, 1, 15];
    const lengthBases = [3, 4, 5, 6, 7, 8, 9, 10, 11, 13, 15, 17, 19, 23, 27, 31, 35, 43, 51, 59,
        67, 83, 99, 115, 131, 163, 195, 227, 258];
    let bit = 16;
    let written = 0;
    const read = width => {
        let value = 0;
        for (let i = 0; i < width; i++) {
            if (bit >= (stream.length - 4) * 8) throw new Error("Truncated Flate stream");
            value |= ((stream[bit >> 3] >> (bit & 7)) & 1) << i;
            bit++;
        }
        return value;
    };
    function decoder(widths) {
        const count = Array(16).fill(0);
        const next = Array(16).fill(0);
        const tables = count.map(() => new Map());
        for (const width of widths) if (width) count[width]++;
        for (let width = 1; width <= 15; width++) next[width] = (next[width - 1] + count[width - 1]) << 1;
        widths.forEach((width, symbol) => {
            if (width) tables[width].set(next[width]++, symbol);
        });
        return () => {
            let code = 0;
            for (let width = 1; width <= 15; width++) {
                code = (code << 1) | read(1);
                if (tables[width].has(code)) return tables[width].get(code);
            }
            throw new Error("Invalid Flate symbol");
        };
    }
    if ((stream[0] & 15) !== 8 || ((stream[0] << 8) | stream[1]) % 31 || (stream[1] & 32)) {
        throw new Error("Invalid PDF Flate stream header");
    }
    let final = false;
    while (!final) {
        final = read(1) === 1;
        const kind = read(2);
        if (kind === 0) {
            bit = (bit + 7) & ~7;
            const count = read(16);
            if ((count ^ read(16)) !== 65535 || written + count > output.length) throw new Error("Invalid stored block");
            for (let i = 0; i < count; i++) output[written++] = read(8);
            continue;
        }
        let literal;
        let distance;
        if (kind === 1) {
            literal = decoder(Array.from({length: 288}, (_, i) => i < 144 ? 8 : i < 256 ? 9 : i < 280 ? 7 : 8));
            distance = decoder(Array(32).fill(5));
        } else if (kind === 2) {
            const literalCount = read(5) + 257;
            const distanceCount = read(5) + 1;
            const codeCount = read(4) + 4;
            const codeWidths = Array(19).fill(0);
            for (let i = 0; i < codeCount; i++) codeWidths[widthOrder[i]] = read(3);
            const nextWidth = decoder(codeWidths);
            const widths = [];
            while (widths.length < literalCount + distanceCount) {
                const code = nextWidth();
                if (code <= 15) {
                    widths.push(code);
                    continue;
                }
                if (code === 16 && !widths.length) throw new Error("Invalid Flate width repetition");
                const repeat = code === 16 ? 3 + read(2) : code === 17 ? 3 + read(3) : 11 + read(7);
                const previous = code === 16 ? widths.at(-1) : 0;
                for (let i = 0; i < repeat; i++) widths.push(previous);
            }
            if (widths.length !== literalCount + distanceCount) throw new Error("Unexpected Flate table size");
            literal = decoder(widths.slice(0, literalCount));
            distance = decoder(widths.slice(literalCount));
        } else {
            throw new Error("Invalid Flate block type");
        }
        for (;;) {
            const symbol = literal();
            if (symbol === 256) break;
            if (symbol < 256) {
                if (written >= output.length) throw new Error("Output exceeds the pinned page length");
                output[written++] = symbol;
                continue;
            }
            const slot = symbol - 257;
            if (slot >= lengthBases.length) throw new Error("Invalid Flate length");
            const length = lengthBases[slot] + read(slot < 8 || slot === 28 ? 0 : (slot >> 2) - 1);
            const gapSlot = distance();
            if (gapSlot > 29) throw new Error("Invalid Flate distance");
            const extra = (gapSlot >> 1) - 1;
            const gap = gapSlot < 4 ? gapSlot + 1 : 1 + ((2 + (gapSlot & 1)) << extra) + read(extra);
            if (gap > written || written + length > output.length) throw new Error("Invalid Flate back-reference");
            for (let i = 0; i < length; i++) {
                output[written] = output[written - gap];
                written++;
            }
        }
    }
    let s1 = 1;
    let s2 = 0;
    for (const byte of output) {
        s1 = (s1 + byte) % 65521;
        s2 = (s2 + s1) % 65521;
    }
    const checksum = ((s2 << 16) | s1) >>> 0;
    const expected = new DataView(stream.buffer, stream.byteOffset, stream.byteLength).getUint32(stream.length - 4);
    if (written !== output.length || checksum !== expected) throw new Error("Flate output differs from the pinned page");
    return String.fromCharCode(...output);
}
function openPublicReaderStream(bytes, readerKey) {
    const key = Uint8Array.from(readerKey.match(/../g), octet => Number.parseInt(octet, 16));
    const state = Uint8Array.from({length: 256}, (_, i) => i);
    let cursor = 0;
    for (let i = 0; i < state.length; i++) {
        cursor = (cursor + state[i] + key[i % key.length]) & 255;
        [state[i], state[cursor]] = [state[cursor], state[i]];
    }
    let i = 0;
    cursor = 0;
    return Uint8Array.from(bytes, byte => {
        i = (i + 1) & 255;
        cursor = (cursor + state[i]) & 255;
        [state[i], state[cursor]] = [state[cursor], state[i]];
        return byte ^ state[(state[i] + state[cursor]) & 255];
    });
}
const pages = spec.streams.map(page =>
    inflatePage(openPublicReaderStream(pdf.subarray(...page.range), page.readerKey), page.bytes));
const literal = /\(((?:\\[\s\S]|[^\\()])*)\)/gu;
function visible(page) {
    const operators = [...page.matchAll(/\[([^\]]*)\]\s*TJ|\(((?:\\[\s\S]|[^\\()])*)\)\s*Tj/gu)];
    const strings = operators.flatMap(row => row[2] !== undefined ? [row[2]] : [...row[1].matchAll(literal)].map(match => match[1]));
    const text = strings.join("").replace(/\\([0-7]{1,3}|[\\()])/gu, (_, raw) =>
        /^[0-7]/u.test(raw) ? String.fromCharCode(Number.parseInt(raw, 8)) : raw);
    return {text, operators: operators.length};
}
const extracted = pages.map(visible);
const compact = body => body.replace(/[ \t\r\n\f\v]+/gu, " ").replace(/^ | $/gu, "");
const actual = compact(extracted.map(page => page.text).join(" "));
const fixed = compact(load(spec.detail).source_text).replace("open- source", "open-source");
const words = body => body.toLowerCase().match(/[\p{L}\p{N}]+/gu) ?? [];
text("NOTICE-OBSERVATION " + JSON.stringify({
    [spec.identifier]: {
        releasePin: release.tag === "v3.29.0" && release.object.sha === "31ba1a50e5397e00a304dbadc76531740e89ee48",
        normalizedMatch: actual === fixed,
        alteredControlRejected: actual.replace("Version 1.1.0", "Version 1.2.0") !== fixed,
        pdfBytesAndOperators: pdf.length === 54394 && extracted.every((page, i) => page.operators === spec.streams[i].ops),
        visibleTitleAndAddress: actual.startsWith("EGENIX.COM PUBLIC LICENSE AGREEMENT Version 1.1.0") &&
            actual.endsWith("D-40764 Langenfeld Germany"),
        characterCount: actual.length === 4200,
        tokenCounts: [words(actual).length, words(fixed).length],
    },
}));
