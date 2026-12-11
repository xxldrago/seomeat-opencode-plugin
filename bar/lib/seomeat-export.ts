/**
 * SEOMEAT task-report export.
 *
 * Builds an XLSX workbook with the sheet names and headers that the SEOMEAT
 * OpenCode plugin (`seo_tz.py`) recognizes as `task_report_extended`:
 * Конкуренты, Блиц оценка, Зональный анализ, Средние объемы,
 * Рекомендованные фразы.
 *
 * Delta semantics follow the plugin contract:
 * `delta = competitor_average - our_page`.
 * Positive means deficit, negative means excess coverage.
 */
import { buildXlsx, type XlsxCell, type XlsxSheet } from "./xlsx";

export type SeomeatZone = "title" | "h1" | "headings" | "text" | "anchors" | "media" | "ui";

type ZoneMetrics = {
  available: boolean;
  sites: number;
  ownCount: number;
  medianCount: number;
  importance: number;
  benchmarkWords?: number;
  ownWords?: number;
};

type SemanticRow = {
  sites: number;
  ownCount: number;
  medianCount: number;
  importance: number;
  zones?: Partial<Record<SeomeatZone | "all", ZoneMetrics>>;
};

export type SeomeatTermRow = SemanticRow & { term: string };
export type SeomeatNgramRow = SemanticRow & { phrase: string };
export type SeomeatDocumentRow = {
  url: string;
  name: string;
  title?: string;
  position?: number;
  words: number;
  qualityScore?: number;
  visibleCharacters?: number;
  keyTfidfScore: number;
  ours: boolean;
};
export type SeomeatExportInput = {
  meta: { queries: string[]; serpQuery: string };
  terms: SeomeatTermRow[];
  ngrams: SeomeatNgramRow[];
  documents: SeomeatDocumentRow[];
};

const ZONES: Array<[SeomeatZone, string, string]> = [
  ["title", "T", "Title"],
  ["h1", "H1", "H1"],
  ["headings", "H", "H2–H6"],
  ["text", "TXT", "Текст"],
  ["anchors", "A", "Ссылки"],
  ["media", "MEDIA", "Media"],
  ["ui", "UI", "UI"],
];

function finite(value: number | undefined | null, fallback = 0) {
  return typeof value === "number" && Number.isFinite(value) ? value : fallback;
}

function round1(value: number) {
  return Math.round(value * 10) / 10;
}

function signed(value: number) {
  if (value === 0) return "0";
  return `${value > 0 ? "+" : ""}${value}`;
}

function competitorRows(input: SeomeatExportInput): XlsxCell[][] {
  return [
    ["url", "title", "coverage", "avg_position", "intent_score", "strength", "category", "is_user_page"],
    ...input.documents.map((document) => [
      document.url,
      document.title || document.name,
      document.ours ? "" : 1,
      document.position ?? "",
      "",
      document.qualityScore ?? "",
      "",
      document.ours ? 1 : 0,
    ]),
  ];
}

function blitzRows(input: SeomeatExportInput): XlsxCell[][] {
  return [
    ["url", "strength", "symbols", "tfidf_similarity", "sbert_similarity", "hybrid_similarity", "is_user_page"],
    ...input.documents.map((document) => [
      document.url,
      document.qualityScore ?? "",
      document.visibleCharacters ?? document.words,
      document.keyTfidfScore,
      "",
      "",
      document.ours ? 1 : 0,
    ]),
  ];
}

function zonalRows(input: SeomeatExportInput): XlsxCell[][] {
  const rows: XlsxCell[][] = [
    ["words", "importance", "our_coverage", "competitors_coverage", "delta", "recommendation"],
  ];
  for (const term of input.terms) {
    for (const [zone, code] of ZONES) {
      const metrics = term.zones?.[zone];
      if (!metrics?.available) continue;
      const sites = finite(metrics.sites);
      const own = finite(metrics.ownCount);
      const median = finite(metrics.medianCount);
      if (sites === 0 && own === 0 && median === 0) continue;
      const delta = round1(median - own);
      rows.push([
        term.term,
        round1(finite(metrics.importance)),
        own,
        median,
        delta,
        `${code}:${signed(delta)}`,
      ]);
    }
  }
  return rows;
}

function volumeRows(input: SeomeatExportInput): XlsxCell[][] {
  const rows: XlsxCell[][] = [
    ["zone", "competitors_lens", "our_lens", "delta_lens", "competitors_words", "our_words", "delta_words", "comment"],
  ];
  for (const [zone, code, label] of ZONES) {
    const sample = input.terms.find((term) => {
      const metrics = term.zones?.[zone];
      return metrics?.available && typeof metrics.benchmarkWords === "number";
    })?.zones?.[zone];
    if (!sample) continue;
    const competitorWords = finite(sample.benchmarkWords);
    const ownWords = finite(sample.ownWords);
    rows.push([
      code, "", "", "",
      competitorWords,
      ownWords,
      round1(competitorWords - ownWords),
      `${label}: медиана конкурентов и объём вашей страницы`,
    ]);
  }
  return rows;
}

function phraseRows(input: SeomeatExportInput): XlsxCell[][] {
  return [
    [
      "phrase", "importance", "final_score",
      "phrase_freq_competitors_median", "phrase_freq_our",
      "phrase_freq_partial_competitors_median", "phrase_freq_partial_our",
      "doc_df_top", "doc_df_all", "df_gap",
    ],
    ...input.ngrams.map((row) => {
      const importance = round1(finite(row.importance));
      return [
        row.phrase,
        importance,
        importance,
        finite(row.medianCount),
        finite(row.ownCount),
        "",
        "",
        finite(row.sites),
        finite(row.sites),
        "",
      ];
    }),
  ];
}

export function buildSeomeatSheets(input: SeomeatExportInput): XlsxSheet[] {
  const candidates: Array<[string, XlsxCell[][]]> = [
    ["Конкуренты", competitorRows(input)],
    ["Блиц оценка", blitzRows(input)],
    ["Зональный анализ", zonalRows(input)],
    ["Средние объемы", volumeRows(input)],
    ["Рекомендованные фразы", phraseRows(input)],
  ];
  return candidates
    .filter(([, rows]) => rows.length > 1)
    .map(([name, rows]) => ({ name, rows }));
}

export function buildSeomeatXlsx(input: SeomeatExportInput): Uint8Array<ArrayBuffer> {
  return buildXlsx(buildSeomeatSheets(input));
}

export function seomeatFileName(serpQuery: string) {
  const slug = serpQuery
    .normalize("NFKC")
    .toLowerCase()
    .replace(/[^\p{L}\p{N}]+/gu, "-")
    .replace(/^-+|-+$/g, "")
    .slice(0, 60);
  return `task-report-${slug || "page"}.xlsx`;
}
