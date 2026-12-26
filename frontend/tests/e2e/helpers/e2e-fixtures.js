/**
 * Shared fixture paths for Pro UI E2E (repo samples with tiny fallbacks).
 */

const path = require('path');
const fs = require('fs');

const TINY_PNG_BASE64 =
  'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg==';

const TINY_PDF_BYTES = Buffer.from(
  [
    '%PDF-1.4',
    '1 0 obj<</Type/Catalog/Pages 2 0 R>>endobj',
    '2 0 obj<</Type/Pages/Kids[3 0 R]/Count 1>>endobj',
    '3 0 obj<</Type/Page/MediaBox[0 0 3 3]>>endobj',
    'xref',
    '0 4',
    '0000000000 65535 f ',
    '0000000009 00000 n ',
    '0000000052 00000 n ',
    '0000000101 00000 n ',
    'trailer<</Size 4/Root 1 0 R>>',
    'startxref',
    '149',
    '%%EOF',
  ].join('\n'),
  'utf8',
);

function repoRootFromHere() {
  return path.join(__dirname, '..', '..', '..', '..');
}

function ensureFixtureDir() {
  const dir = path.join(__dirname, '..', 'fixtures');
  if (!fs.existsSync(dir)) {
    fs.mkdirSync(dir, { recursive: true });
  }
  return dir;
}

function sampleImagePath() {
  const candidate = path.join(
    repoRootFromHere(),
    'test_data',
    'testfiles',
    'invoices',
    'sample-invoice.png',
  );
  if (fs.existsSync(candidate)) {
    return candidate;
  }
  const fallback = path.join(ensureFixtureDir(), 'tiny.png');
  if (!fs.existsSync(fallback)) {
    fs.writeFileSync(fallback, Buffer.from(TINY_PNG_BASE64, 'base64'));
  }
  return fallback;
}

function samplePdfPath() {
  const candidate = path.join(
    repoRootFromHere(),
    'test_data',
    'testfiles',
    'GeneralFiles',
    'bank_statement_sample.pdf',
  );
  if (fs.existsSync(candidate)) {
    return candidate;
  }
  const fallback = path.join(ensureFixtureDir(), 'tiny.pdf');
  if (!fs.existsSync(fallback)) {
    fs.writeFileSync(fallback, TINY_PDF_BYTES);
  }
  return fallback;
}

module.exports = {
  sampleImagePath,
  samplePdfPath,
  TINY_PDF_BYTES,
  TINY_PNG_BYTES: Buffer.from(TINY_PNG_BASE64, 'base64'),
  buildStoredZip,
  zipEntryNames,
};

const CRC_TABLE = (() => {
  const table = new Uint32Array(256);
  for (let n = 0; n < 256; n++) {
    let c = n;
    for (let k = 0; k < 8; k++) c = (c & 1) ? (0xedb88320 ^ (c >>> 1)) : (c >>> 1);
    table[n] = c >>> 0;
  }
  return table;
})();

function crc32(buf) {
  let crc = 0xffffffff;
  for (let i = 0; i < buf.length; i++) crc = CRC_TABLE[(crc ^ buf[i]) & 0xff] ^ (crc >>> 8);
  return (crc ^ 0xffffffff) >>> 0;
}

/**
 * Minimal STORED (uncompressed) ZIP writer for the mocked GET /tasks/{id}/proofpack
 * response. `entries` = [{ name, data: Buffer | string }].
 */
function buildStoredZip(entries) {
  const locals = [];
  const centrals = [];
  let offset = 0;
  for (const entry of entries) {
    const name = Buffer.from(entry.name, 'utf8');
    const data = Buffer.isBuffer(entry.data) ? entry.data : Buffer.from(String(entry.data), 'utf8');
    const crc = crc32(data);

    const local = Buffer.alloc(30);
    local.writeUInt32LE(0x04034b50, 0);
    local.writeUInt16LE(20, 4);
    local.writeUInt16LE(0, 6);
    local.writeUInt16LE(0, 8);
    local.writeUInt16LE(0, 10);
    local.writeUInt16LE(0x21, 12);
    local.writeUInt32LE(crc, 14);
    local.writeUInt32LE(data.length, 18);
    local.writeUInt32LE(data.length, 22);
    local.writeUInt16LE(name.length, 26);
    local.writeUInt16LE(0, 28);
    locals.push(local, name, data);

    const central = Buffer.alloc(46);
    central.writeUInt32LE(0x02014b50, 0);
    central.writeUInt16LE(20, 4);
    central.writeUInt16LE(20, 6);
    central.writeUInt16LE(0, 8);
    central.writeUInt16LE(0, 10);
    central.writeUInt16LE(0, 12);
    central.writeUInt16LE(0x21, 14);
    central.writeUInt32LE(crc, 16);
    central.writeUInt32LE(data.length, 20);
    central.writeUInt32LE(data.length, 24);
    central.writeUInt16LE(name.length, 28);
    central.writeUInt16LE(0, 30);
    central.writeUInt16LE(0, 32);
    central.writeUInt16LE(0, 34);
    central.writeUInt16LE(0, 36);
    central.writeUInt32LE(0, 38);
    central.writeUInt32LE(offset, 42);
    centrals.push(central, name);

    offset += local.length + name.length + data.length;
  }
  const centralSize = centrals.reduce((sum, part) => sum + part.length, 0);
  const eocd = Buffer.alloc(22);
  eocd.writeUInt32LE(0x06054b50, 0);
  eocd.writeUInt16LE(0, 4);
  eocd.writeUInt16LE(0, 6);
  eocd.writeUInt16LE(entries.length, 8);
  eocd.writeUInt16LE(entries.length, 10);
  eocd.writeUInt32LE(centralSize, 12);
  eocd.writeUInt32LE(offset, 16);
  eocd.writeUInt16LE(0, 20);
  return Buffer.concat([...locals, ...centrals, eocd]);
}

/** Central-directory entry names of a zip buffer (asserted by UI-EN-05). */
function zipEntryNames(buffer) {
  const names = [];
  const signature = Buffer.from([0x50, 0x4b, 0x01, 0x02]);
  let pos = 0;
  while ((pos = buffer.indexOf(signature, pos)) !== -1) {
    const nameLength = buffer.readUInt16LE(pos + 28);
    names.push(buffer.subarray(pos + 46, pos + 46 + nameLength).toString('utf8'));
    pos += 46 + nameLength;
  }
  return names;
}
