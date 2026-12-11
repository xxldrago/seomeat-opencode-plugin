import assert from "node:assert/strict";
import test from "node:test";
import { mkdtempSync, readFileSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { pathToFileURL } from "node:url";

// The browser modules use extensionless internal imports, which Node's type
// stripping cannot resolve directly. Copy the two dependency-free sources to a
// temporary directory, point the import at the explicit .ts file and load them.
let exportModulePromise;
function loadExportModule() {
  exportModulePromise ??= (async () => {
    const directory = mkdtempSync(join(tmpdir(), "bar-seomeat-export-"));
    writeFileSync(join(directory, "xlsx.ts"), readFileSync(new URL("../lib/xlsx.ts", import.meta.url)));
    const source = readFileSync(new URL("../lib/seomeat-export.ts", import.meta.url), "utf8")
      .replace('from "./xlsx"', 'from "./xlsx.ts"');
    writeFileSync(join(directory, "seomeat-export.ts"), source);
    return import(pathToFileURL(join(directory, "seomeat-export.ts")).href);
  })();
  return exportModulePromise;
}

const fixture = () => ({
  meta: { queries: ["впн для ютуба", "впн youtube"], serpQuery: "впн для ютуба" },
  terms: [
    {
      term: "впн", sites: 2, ownCount: 1, medianCount: 3, importance: 90,
      zones: {
        title: { available: true, sites: 2, ownCount: 1, medianCount: 2, importance: 88, benchmarkWords: 900, ownWords: 400 },
        text: { available: true, sites: 2, ownCount: 4, medianCount: 3, importance: 70, benchmarkWords: 900, ownWords: 400 },
      },
    },
  ],
  ngrams: [{ phrase: "впн для ютуба", sites: 2, ownCount: 1, medianCount: 2, importance: 95 }],
  documents: [
    { url: "https://one.example/", name: "One", title: "One", position: 1, words: 500, qualityScore: 90, visibleCharacters: 3_200, keyTfidfScore: 80, ours: false },
    { url: "https://ours.example/", name: "Ours", title: "Ours", words: 300, qualityScore: 100, visibleCharacters: 1_800, keyTfidfScore: 50, ours: true },
  ],
});

const DIRECTIVE = /^[A-Za-zА-Яа-яЁё0-9_-]+:\s*[+-]?\s*(?:\d+(?:[.,]\d+)?|[.,]\d+)$/;

function readStoredZip(bytes) {
  const entries = new Map();
  const view = new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength);
  const decoder = new TextDecoder();
  let offset = 0;
  while (offset + 4 <= bytes.length && view.getUint32(offset, true) === 0x04034b50) {
    const size = view.getUint32(offset + 18, true);
    const nameLength = view.getUint16(offset + 26, true);
    const extraLength = view.getUint16(offset + 28, true);
    const name = decoder.decode(bytes.subarray(offset + 30, offset + 30 + nameLength));
    const dataStart = offset + 30 + nameLength + extraLength;
    entries.set(name, decoder.decode(bytes.subarray(dataStart, dataStart + size)));
    offset = dataStart + size;
  }
  return entries;
}

test("the SEOMEAT export has the recognized sheet names and headers", async () => {
  const { buildSeomeatSheets } = await loadExportModule();
  const sheets = buildSeomeatSheets(fixture());
  assert.deepEqual(sheets.map((sheet) => sheet.name), [
    "Конкуренты", "Блиц оценка", "Зональный анализ", "Средние объемы", "Рекомендованные фразы",
  ]);
  const byName = Object.fromEntries(sheets.map((sheet) => [sheet.name, sheet.rows]));
  assert.deepEqual(byName["Зональный анализ"][0], ["words", "importance", "our_coverage", "competitors_coverage", "delta", "recommendation"]);
  assert.deepEqual(byName["Рекомендованные фразы"][0], [
    "phrase", "importance", "final_score", "phrase_freq_competitors_median", "phrase_freq_our",
    "phrase_freq_partial_competitors_median", "phrase_freq_partial_our", "doc_df_top", "doc_df_all", "df_gap",
  ]);
});

test("zonal rows keep importance, signed deltas and strict zone directives", async () => {
  const { buildSeomeatSheets } = await loadExportModule();
  const rows = buildSeomeatSheets(fixture()).find((sheet) => sheet.name === "Зональный анализ").rows.slice(1);
  const title = rows.find((row) => row[5].startsWith("T:"));
  const text = rows.find((row) => row[5].startsWith("TXT:"));
  assert.deepEqual(title, ["впн", 88, 1, 2, 1, "T:+1"]);
  assert.deepEqual(text, ["впн", 70, 4, 3, -1, "TXT:-1"]);
  for (const row of rows) assert.match(row[5], DIRECTIVE, `bad directive: ${row[5]}`);
});

test("phrases, competitors and blitz carry the plugin fields", async () => {
  const { buildSeomeatSheets } = await loadExportModule();
  const byName = Object.fromEntries(buildSeomeatSheets(fixture()).map((sheet) => [sheet.name, sheet.rows]));
  const phrase = byName["Рекомендованные фразы"][1];
  assert.equal(phrase[0], "впн для ютуба");
  assert.equal(phrase[1], 95);
  assert.equal(phrase[2], 95);
  assert.equal(phrase[7], 2);
  assert.equal(phrase[8], 2);
  const competitors = byName["Конкуренты"].slice(1);
  assert.deepEqual(competitors.map((row) => row[7]), [0, 1]);
  assert.deepEqual(competitors.map((row) => row[3]), [1, ""]);
  const blitz = byName["Блиц оценка"].slice(1);
  assert.deepEqual(blitz.map((row) => row[2]), [3_200, 1_800]);
  assert.deepEqual(blitz.map((row) => row[6]), [0, 1]);
});

test("optional sheets disappear when the analysis has no rows for them", async () => {
  const { buildSeomeatSheets } = await loadExportModule();
  const empty = { ...fixture(), ngrams: [], terms: [] };
  assert.deepEqual(buildSeomeatSheets(empty).map((sheet) => sheet.name), ["Конкуренты", "Блиц оценка"]);
});

test("the XLSX archive is a deterministic stored ZIP with workbook parts", async () => {
  const { buildSeomeatXlsx } = await loadExportModule();
  const first = buildSeomeatXlsx(fixture());
  const second = buildSeomeatXlsx(fixture());
  assert.equal(Buffer.from(first).equals(Buffer.from(second)), true);
  assert.equal(Buffer.from(first).subarray(0, 2).toString(), "PK");
  const entries = readStoredZip(first);
  assert.ok(entries.has("[Content_Types].xml"));
  assert.ok(entries.has("xl/workbook.xml"));
  assert.match(entries.get("xl/workbook.xml"), /Зональный анализ/);
  assert.match(entries.get("xl/worksheets/sheet3.xml"), /recommendation/);
});
