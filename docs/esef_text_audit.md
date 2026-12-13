# ESEF text quality audit

Audit date: 2026-12-13.

Scope: all currently stored rows whose `source_type=annual_report_esef`.
No API call, embedding, index rewrite or paid service was used.

## 1. Corpus and package lengths

| Ticker | Filing IDs / local package IDs | Characters | Passages | Characters/passages |
|---|---|---:|---:|---:|
| AC.PA | 142:621265_20260327 | 1,978,931 | 1,317 | 1,502.6 |
| ACA.PA | 305:621299_20260327, 305:621392_20260327 | 5,375,649 | 3,561 | 1,509.6 |
| AI.PA | 126:617165_20260305, air_liquide_urd_2025.xbri | 4,222,080 | 3,100 | 1,362.0 |
| BN.PA | 124:616831_20260304 | 2,124,893 | 1,544 | 1,376.2 |
| BNP.PA | 303:619743_20260319 | 3,748,212 | 2,498 | 1,500.5 |
| BNP.PA | 303:619755_20260319, bnp_paribas_urd_2025.zip | 6,769,132 | 4,472 | 1,513.7 |
| BVI.PA | 156:621533_20260330 | 1,852,777 | 1,228 | 1,508.8 |
| CA.PA | 146:621042_20260326 | 2,397,315 | 1,593 | 1,504.9 |
| CAP.PA | 183:620359_20260323 | 2,708,572 | 1,975 | 1,371.4 |
| CS.PA | 136:619656_20260319 | 2,464,795 | 1,661 | 1,483.9 |
| DG.PA | 124:616121_20260227 | 2,417,534 | 1,795 | 1,346.8 |
| DSY.PA | 105:622033_20260331 | 1,835,649 | 1,390 | 1,320.6 |
| EL.PA | 152:617368_20260306 | 2,583,774 | 1,881 | 1,373.6 |
| EN.PA | 134:619630_20260319 | 2,704,037 | 1,905 | 1,419.4 |
| ENGI.PA | 269:618617_20260312 | 2,413,806 | 1,605 | 1,503.9 |
| FGR.PA | 151:621258_20260327 | 1,538,771 | 1,027 | 1,498.3 |
| GLE.PA | 300:618850_20260313 | 3,253,541 | 2,169 | 1,500.0 |
| HO.PA | 125:622496_20260402 | 1,566,648 | 1,149 | 1,363.5 |
| KER.PA | 299:625120_20260421 | 1,916,206 | 1,385 | 1,383.5 |
| LR.PA | 370:623156_20260408 | 1,866,316 | 1,237 | 1,508.7 |
| MC.PA | 156:622038_20260331, lvmh_urd_2025.xbri | 3,926,474 | 2,606 | 1,506.7 |
| ML.PA | 305:622865_20260403 | 1,863,145 | 1,246 | 1,495.3 |
| OR.PA | 144:619472_20260318 | 1,992,512 | 1,324 | 1,504.9 |
| ORA.PA | 177:622708_20260402, 177:622727_20260402 | 3,372,619 | 2,314 | 1,457.5 |
| PUB.PA | 118:626790_20260430 | 1,649,890 | 1,190 | 1,386.5 |
| RI.PA | 140:645982_20260916 | 2,126,277 | 1,542 | 1,378.9 |
| RMS.PA | 136:619651_20260319 | 2,017,202 | 1,338 | 1,507.6 |
| RNO.PA | 281:619462_20260318 | 2,578,145 | 1,718 | 1,500.7 |
| SAF.PA | 132:621254_20260327 | 2,249,992 | 1,496 | 1,504.0 |
| SAN.PA | 240:614705_20260217, sanofi_urd_2025.zip | 4,937,426 | 3,542 | 1,394.0 |
| SGO.PA | 116:618274_20260311 | 1,945,874 | 1,421 | 1,369.4 |
| SU.PA | 298:621272_20260327 | 3,056,328 | 2,311 | 1,322.5 |
| TTE.PA | 298:621412_20260327, totalenergies_urd_2025.zip | 7,458,186 | 4,986 | 1,495.8 |
| URW.PA | 277:620796_20260325 | 1,901,850 | 1,417 | 1,342.2 |
| VIE.PA | 316:619762_20260319 | 2,793,746 | 2,041 | 1,368.8 |

Total package-table characters: 99,608,304.
Total package-table passages: 68,984.
Median characters per passage: 1,518.

Top five packages by extracted characters:

1. TotalEnergies: 7,458,186 characters / 4,986 passages.
2. BNP Paribas English/local: 6,769,132 / 4,472.
3. Crédit Agricole duplicate filing aliases: 5,375,649 / 3,561.
4. Sanofi: 4,937,426 / 3,542.
5. Air Liquide: 4,222,080 / 3,100.

Bottom five:

1. Eiffage: 1,538,771 / 1,027.
2. Bouygues: 1,566,648 / 1,149.
3. Publicis: 1,649,890 / 1,190.
4. Dassault Systèmes: 1,835,649 / 1,390.
5. Bureau Veritas: 1,852,777 / 1,228.

Explanation: the spread is mainly report size and language split.
Large reports contain more narrative, ESRS tables and English/English-twin material.
Small reports may have shorter HTML text, fewer passages or fewer appendices.
Duplicate filing IDs for ACA and ORA and local/package aliases for Air Liquide,
BNP, LVMH, Sanofi and TotalEnergies explain why some package rows merge.

## 2. Hidden, header and XBRL leakage

Raw-package scan:

| Element | Count in source HTML |
|---|---:|
| `ix:hidden` | 0 |
| `ix:header` | 27 |
| `display:none`/hidden attributes | 117 |
| `xbrli:context` / context tags | 1,628 |
| `xbrli:unit` / unit tags | 74 |
| Exact passages containing `xbrli:unit`, `xbrli:context`, `unitRef`, `contextRef`, `ix:hidden`, or `ix:header` | 0 |

No exact XBRL marker text was found in an indexed passage.
An exact snippet cross-check found no passages confirmed affected by
`ix:hidden` or display-none text. This does not prove that every style-hidden
element is visually excluded; it is a false-positive-limited exact check.
The contexts and units are confined to the source package's XBRL header.
They should remain excluded from visible text extraction.

## 3. Repetition and boilerplate

- Exact chunk hash duplicate rows: 18,822 rows, in 9,392 groups.
- 18,796 exact repeated rows are within one package.
- 26 exact repeated rows are across two or more package keys.
- Share of passages in exact duplicate groups: 27.2846%.
- Normalized exact duplicate passages: 19,018 rows / 27.5687%.
- 300-character normalized-prefix duplicate candidates: 19,740 rows /
  28.6153%.
- Boilerplate candidates: 270 passages / 0.3914%.
- Low-text passages: 34 / 0.0493%.

The most likely causes are repeated footers, cover language, standard table
headings, duplicate filings and source aliases. The 26 across-package exact
rows are a small amount but should preserve only one indexed content/vector
while retaining all filing aliases for citation.

## 4. Numeric-heavy passages and table flattening

Definition: digits plus `.,;%():/+-` are more than 60% of characters.
Numeric-heavy passages: 85 / 68,984 (0.1232%).

Examples:

1. `0.40%\n34%\n1\n67\n7%\n1\n0.50 to < 0.75%\n4\n372\n65%\n248`

2. `.................\n373\nNote 18Instruments financiers...`

3. `sny-2025-12-31-2-fr`

Table text is flattened without reconstructed row/column structure.
Page numbers and headings are also frequently missing. A flat table can become
one dense sequence of percentages, labels and amounts, making exact numeric
retrieval possible but semantic table interpretation unreliable.

## 5. Language and section headings

Stored heuristic labels:

- French: 42,954 passages.
- English: 951.
- Uncertain: 17,842.
- Unknown: 7,237.

The heuristic is weak for long numeric tables and large numbers of entities:
its highest source result is 42,954 French, but 25,079 passages are uncertain
or unknown. Persisted heading metadata is absent; `page_label` and source
section are not available for these annual-report passages. Proxy: 23,414
passages (33.9412%) have no newline in their first 200 characters. This is not
proof that they have no heading, only that the passage has no heading-line
boundary in that prefix.

## 6. BM25 sanity check

Ten local queries were checked. The same `bm25_search` implementation was used
with the ESEF filter and with no source filter.

| Query | Filtered top 5, locator and top snippet | Unfiltered top 5 / effect |
|---|---|---|
| LVMH revenue 2025 | 2 BNP aliases, 2 BNP insurance/table passages, 1 URW passage; top: `is equal to ... daily trading revenue (EU MR4)` | LVMH 2025/2026 press-release passages enter top 5. ESEF share becomes mostly irrelevant for this query. |
| Sanofi net sales 2025 | URW currency table, 2 duplicate BNP passages, URW table, BNP table | Sanofi PDF press-release passages occupy all top 5. |
| BNP Paribas risk factor | 3 duplicated BNP risk passages | All top 5 remain BNP ESEF/annual-report aliases; ESEF dominates by content fit. |
| Governance board of directors | 5 duplicate BNP governance passages | Same 5 ESEF aliases remain. |
| Dassault Systèmes operating profit | 3 Dassault governance/share passages, 2 BNP passages | ESEF results give way to Dassault press filing at ranks 3 and 5; the query is more relevant in filings. |
| Air Liquide climate risks | URW and BNP climate passages | Unfiltered top 5 adds Air Liquide PDF/filing passages at ranks 2-3 and keeps BNP/URW. |
| TotalEnergies carbon emissions | 4 duplicate TotalEnergies passages, 1 further TTE passage | Unfiltered top 5 adds TotalEnergies BWR filing passages at ranks 1-2. |
| Hermès cash flow | Kering, Vinci, Pernod, Orange | Unfiltered top 5 is mostly Hermès/French press and BWR cash-flow passages. |
| Crédit Agricole ESG | 5 Crédit Agricole ESG passages | The same ESG passages dominate in both modes. |
| Vinci debt | 2 Vinci passages, 2 BNP debt passages, 1 BNP Tier 2 passage | Unfiltered top 5 is dominated by recent VINCI/interim filings rather than annual reports. |

The first 200-character snippets confirm these results are lexically close but
not always semantically equivalent. In particular:

- LVMH revenue BM25 can return a BNP trading-revenue passage.
- Sanofi net-sales BM25, with the ESEF filter, returns other issuers and currency
  tables instead of Sanofi.
- Hermès cash flow filtered BM25 returns Kering/Vinci/Orange, but unfiltered
  BM25 finds press-release or interim-filing Hermès passages.
- Vinci debt filtered BM25 mixes Vinci and BNP debt passages.

The unfiltered corpus has 90,531 rows. BM25 median latency was 20.830 seconds
and p95 21.001 seconds over 10 pilot queries. This is too slow for interactive
use without a text index or tighter candidate prefiltering.

The cached dense subset contains 28,350 vectors, covering 31.32% of the 90,531
corpus rows. Dense cached-only timing over the available vectors was 0.664 ms
median and 0.821 ms p95 for 28,350 dot-product candidates. It is not a semantic
measurement at 90k rows because 62,181 corpus rows have no cached vector.
No dense query was paid or generated for these 10 queries.

## 7. Recommended cleaning and indexing rules

The following are recommendations only; no rule is applied by this audit.

1. Deduplicate exact passage text for ranking while retaining all source aliases.
   Evidence: 18,822 rows in exact duplicate groups.
2. Keep low-text passages flagged, but do not silently exclude them. Evidence:
   34 passages.
3. Keep boilerplate-candidate passages initially and tag them. Evidence:
   270 passages.
4. Keep numeric-heavy passages; add a table/numeric quality flag instead of
   dropping them. Evidence: 85 passages.
5. Do not exclude contexts or units: no exact XBRL markers were found in the
   indexed text, and there were 1,628 context tags / 74 unit tags in raw HTML.
6. Preserve `ix:hidden` and `display:none` exclusions by cleaning visible HTML
   before extraction, not by deleting whole tables. Raw HTML contained 117
   hidden/display-none patterns and 27 ix headers.
7. Preserve section-page provenance. Section headings are not stored on ESEF
   passages today. Add `section_heading`, `heading_path` and maybe a page/section
   anchor to future extraction.
8. Do not use the same ESEF extractor unchanged for the Sanofi
   `240:614709_20260217` package. It is a US-GAAP/SEC-style inline XBRL HTML
   with `xbrl.sec.gov`/FASB namespaces. Use a separate `annual_report_sec_inline`
   source type and the same visible-text cleanup rules, validated after approval.
9. Add near-duplicate thresholds only after preserving a canonical passage.
   Proposed audit thresholds: exact hash first, then 300-character prefix.
   Do not use prefix deduplication alone across unrelated issuers.

## Audit conclusion

The ESEF index expands coverage substantially, but it is not clean enough for
ranked search without quality flags and a real text index. The visible XBRL
markers are not leaking, exact cross-package duplicate impact is small, and
normalized exact/near duplicates are concentrated mainly in repeated report
structure. The largest measured defects are large report volume, weak language
classification, 20-second unindexed BM25 scans and missing heading provenance.
