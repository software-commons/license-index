// Verify a fixed publisher archive and inspect its exact license member in memory.
const fs = require("node:fs");
const { createHash } = require("node:crypto");
const { gunzipSync } = require("node:zlib");

const archiveSha = "f61a1160d6e2ebbda2ad353c8e82f62ab4312f97fde23c6c2c982d25e0014f99";
const licenseSha = "6ecc1687808b7d66b24f874755abfed7464d9751ed0001cd4e8e5d9bf397ff8a";
const member = "unrar/license.txt";
const sha = bytes => createHash("sha256").update(bytes).digest("hex");

function exact(condition, error) {
    if (!condition) {
        throw new Error(error);
    }
}

function inspect(compressed) {
    exact(compressed.length === 281897 && sha(compressed) === archiveSha, "The publisher archive differs from its exact pin");
    const tar = gunzipSync(compressed, { maxOutputLength: 8 * 1024 * 1024 });
    let offset = 0;
    let license;
    while (offset + 512 <= tar.length) {
        const header = tar.subarray(offset, offset + 512);
        if (header.every(byte => byte === 0)) {
            break;
        }
        const name = header.toString("utf8", 0, 100).replace(/\0.*$/s, "");
        const sizeField = header.toString("ascii", 124, 136).replace(/\0/g, "").trim();
        exact(/^[0-7]+$/.test(sizeField), "Invalid TAR entry size");
        const size = Number.parseInt(sizeField, 8);
        const start = offset + 512;
        exact(start + size <= tar.length, "Invalid TAR entry boundary");
        if (name === member) {
            exact(license === undefined && (header[156] === 48 || header[156] === 0) && size === 1976,
                "Invalid publisher license entry");
            license = tar.subarray(start, start + size);
        }
        offset = start + Math.ceil(size / 512) * 512;
    }
    exact(license !== undefined && sha(license) === licenseSha, "The publisher license member differs from its exact pin");
    return { archive_sha256: archiveSha, archive_bytes: compressed.length, member, member_sha256: licenseSha,
        member_bytes: license.length, release: "7.3.2", method_sha256: sha(fs.readFileSync(__filename)) };
}

module.exports = { inspect };

if (require.main === module) {
    process.stdout.write(JSON.stringify(inspect(fs.readFileSync(0))) + "\n");
}
