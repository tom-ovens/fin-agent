# Financial facts exploration (phase 3b)

**Status: exploration only.** This report records findings from the five local ESEF packages and five sample results PDFs. No production code was changed, no dependency was installed, and no LLM was called.

## 1. ESEF / Inline XBRL package inspection

The five source files were checked by their file signatures and parsed directly from their archives. All five start with the ZIP signature `50 4b 03 04`; the `.xbri` suffix does not indicate a different container format.

| Company | Local package | Entries | Main report and inline facts | Company extension schema | Package metadata |
| --- | --- | ---: | --- | --- | --- |
| Air Liquide | [air_liquide_urd_2025.xbri](../data/raw/filings/air_liquide_urd_2025.xbri) | 9 | `reports/airliquide-2025-12-31-1-fr.xhtml`; 361 numeric and 154 non-numeric Inline XBRL facts | `airliquide-2025-12-31.xsd` | `catalog.xml`, `taxonomyPackage.xml`, `reportPackage.json` |
| BNP Paribas | [bnp_paribas_urd_2025.zip](../data/raw/filings/bnp_paribas_urd_2025.zip) | 14 | `reports/bnp-2025-12-31-1-en.html`; 774 numeric and 144 non-numeric facts | `bnpp-2025-12-31.xsd` | `catalog.xml`, `taxonomyPackage.xml`; no `reportPackage.json` |
| LVMH | [lvmh_urd_2025.xbri](../data/raw/filings/lvmh_urd_2025.xbri) | 11 | `reports/IOG4E947OATN0KJYSD45-2025-12-31-1-fr.xhtml`; 586 numeric and 111 non-numeric facts | `IOG4E947OATN0KJYSD45-2025-12-31.xsd` | `catalog.xml`, `taxonomyPackage.xml`, `reportPackage.json` |
| Sanofi | [sanofi_urd_2025.zip](../data/raw/filings/sanofi_urd_2025.zip) | 10 | `reports/sny-2025-12-31-2-fr.xhtml`; 877 numeric and 121 non-numeric facts | `sny-2025-12-31.xsd` | `catalog.xml`, `taxonomyPackage.xml`, `reportPackage.json` |
| TotalEnergies | [totalenergies_urd_2025.zip](../data/raw/filings/totalenergies_urd_2025.zip) | 9 | `reports/529900S21EQ1BO4ESM68-2025-12-31-1-fr.xhtml`; 646 numeric and 136 non-numeric facts | `529900S21EQ1BO4ESM68-2025-12-31.xsd` | `catalog.xml`, `taxonomyPackage.xml`; no `reportPackage.json` |

Each package contains a main report with `ix:nonFraction` and `ix:nonNumeric` elements, a `META-INF/catalog.xml`, a `META-INF/taxonomyPackage.xml`, and one company extension schema. `reportPackage.json` is present for Air Liquide, LVMH, and Sanofi, but not in the BNP Paribas and TotalEnergies archives. Its absence did not prevent identifying the reports or their extension schemas.

All five reports use the IFRS taxonomy namespace dated `2024-03-27` and a company extension namespace: `airliquide`, `bnpp`, `LVM`, `sny`, or `tot`. The ESEF common namespace is declared in some reports, but the concepts actually used are principally IFRS and issuer-extension concepts. The package `taxonomyPackage.xml` and `catalog.xml` should be used to resolve taxonomies; namespace prefixes alone are not stable identifiers.

### Periods, contexts, units, and inline numeric conventions

| Company | Contexts (dimensioned) | Duration periods | Instant periods | Units observed |
| --- | ---: | --- | --- | --- |
| Air Liquide | 46 (41) | 2024 and 2025 | 2023–2025 | EUR; EUR/shares |
| BNP Paribas | 80 (75) | 2024 and 2025 | 2023–2025 | EUR; EUR/shares |
| LVMH | 84 (77) | 2023–2025 | 2022–2025 | EUR; EUR/shares; shares |
| Sanofi | 68 (61) | 2023–2025 | 2022–2025 | EUR; EUR/shares; shares |
| TotalEnergies | 49 (42) | 2023–2025 | 2022–2025 | USD; USD/shares; EUR/shares; shares |

“Dimensioned” counts contexts containing explicit or typed members, not the number of segment facts. A context’s dimension members must be retained: for example, Air Liquide has `ifrs-full:ComponentsOfEquityAxis` members. The core revenue, net-profit, operating-result, assets/equity, cash-flow, and EPS facts listed below were also found in undimensioned contexts. Do not treat every dimensioned fact as a segment, or discard dimensions when they are present.

The following were observed in the numeric facts:

- `scale="6"` is common for amounts displayed in millions; `scale="0"` also occurs. Preserve the source `scale` attribute and apply it only after the Inline XBRL transformation.
- `sign="-"` occurs in all five reports. A leading minus sign is an attribute and may not appear in the visible digits.
- `decimals` includes values such as `-5`, `-6`, `0`, `2`, and `INF`. It expresses reported precision, not the scale multiplier.
- Transformation formats include `ixt:num-comma-decimal`, `ixt:num-dot-decimal`, and `ixt:fixed-zero`. Do not parse the displayed text as a locale-independent float.
- For example, an Air Liquide `ifrs-full:RevenueFromContractsWithCustomers` fact for the 2025 duration has visible text `26 940,2`, unit EUR, `scale="6"`, `decimals="-5"`, and `format="ixt:num-comma-decimal"`. The text, transform, scale, sign, and decimals all need to be preserved or interpreted.
- Repeated facts occur. Grouping by `(name, contextRef, unitRef)` found repeated groups in all packages: 25 for Air Liquide, 16 for BNP Paribas, 23 for LVMH, 63 for Sanofi, and 15 for TotalEnergies. Most had identical source representations. One BNP Paribas group for `bnpp:ImpactOfInternalTransactionsOnMinorityShareholders` contained both an empty string and `-` under `ixt:fixed-zero`; transformation-aware duplicate handling is needed before calling this a conflicting value.

### Core concept inventory

These are exact concept names found in the numeric Inline XBRL facts. They are evidence of tagged facts in these reports, not a final business-metric mapping.

| Company | Revenue / top line | Operating result | Net result |
| --- | --- | --- | --- |
| Air Liquide | `ifrs-full:RevenueFromContractsWithCustomers` | `ifrs-full:ProfitLossFromOperatingActivities` | `ifrs-full:ProfitLoss`; `ifrs-full:ProfitLossAttributableToOwnersOfParent` |
| BNP Paribas | `bnpp:RevenuesFromContinuingActivities`; `ifrs-full:RevenueFromInterest`; `ifrs-full:InsuranceRevenue` | `bnpp:GrossOperatingIncomeFromContinuingActivities`; `ifrs-full:ProfitLossFromOperatingActivities` | `ifrs-full:ProfitLoss`; `ifrs-full:ProfitLossAttributableToOwnersOfParent` |
| LVMH | `ifrs-full:Revenue` | `LVM:ProfitLossFromOperatingActivitiesRecurringIncludingShareOfProfitOfEquityAccountedInvestees`; `LVM:ProfitLossFromOperatingActivitiesAfterShareOfProfitLossOfAssociatesAndJointVentures`; `LVM:ProfitLossFromOperatingActivitiesAfterShareOfProfitLossOfAssociatesAndJointVenturesInOperatingActivity` | `ifrs-full:ProfitLoss`; `ifrs-full:ProfitLossAttributableToOwnersOfParent` |
| Sanofi | `ifrs-full:RevenueFromSaleOfGoods`; `ifrs-full:OtherRevenue` | `ifrs-full:ProfitLossFromOperatingActivities` | `ifrs-full:ProfitLoss`; `ifrs-full:ProfitLossFromContinuingOperations`; `ifrs-full:ProfitLossAttributableToOwnersOfParent` |
| TotalEnergies | `ifrs-full:RevenueFromContractsWithCustomers`; `tot:RevenueFromContractsWithCustomersExcludingExciseTax` | No dedicated operating-profit / operating-income concept was found in the parsed numeric facts | `ifrs-full:ProfitLoss`; `ifrs-full:ProfitLossAttributableToOwnersOfParent` |

All five reports also contain numeric facts for `ifrs-full:Assets`, `ifrs-full:Equity` (and, where tagged, `ifrs-full:EquityAttributableToOwnersOfParent`), `ifrs-full:CashFlowsFromUsedInOperatingActivities`, and `ifrs-full:BasicEarningsLossPerShare`.

Important mapping caveats:

- **BNP Paribas:** interest revenue, insurance revenue, and the issuer’s `RevenuesFromContinuingActivities` are distinct concepts. Its bank-oriented gross operating income should not be equated automatically with generic IFRS operating profit.
- **LVMH:** the operating measures are issuer extensions and include recurring / equity-accounted-investee distinctions. Keep the concepts separate until their definitions are reviewed.
- **Sanofi:** the IFRS revenue and operating-profit facts are present, but are not the same measure as the press release’s non-IFRS “business” measures. Basic EPS and continuing/discontinued-operation EPS concepts are separately tagged.
- **TotalEnergies:** the parsed package has tagged revenue and other core metrics, but no dedicated operating-profit concept was found by this scan. The PDF contains an adjusted net operating income table; its text extraction does not reliably associate every value with the right column.
- `ifrs-full:ProfitLoss` and `ifrs-full:ProfitLossAttributableToOwnersOfParent` are different measures. Queries for group-share net income should use an explicitly reviewed mapping, not assume they are interchangeable.

## 2. Parsing options

The same LVMH XHTML report (14,120,011 decompressed bytes, 697 Inline XBRL facts) was parsed with two XML libraries in one exploratory run:

| Approach | Observed test | Dependency / complexity | Correctness and maintenance |
| --- | --- | --- | --- |
| Python `xml.etree.ElementTree` | Strict XML parse succeeded; 697 facts found. Parse time was 0.241 s in this run. | Standard library; no added dependency. | Suitable for a small XML fixture or simple inspection. Production would still need taxonomy resolution, Inline XBRL transformations, units, dimensions, duplicate handling, and validation implemented and maintained locally. |
| `lxml` XML parser | Strict XML parse succeeded; same 697 facts found. Parse time was 0.092 s in this run. `lxml` 6.2.1 is available in this environment but is not declared in [pyproject.toml](../pyproject.toml). | The CPython 3.12 Windows wheel was 4,067,467 bytes (about 4.1 MB). It is an additional project dependency if selected. | Convenient namespace-aware XML processing; like ElementTree, it does not by itself interpret Inline XBRL transformations, scale, units, taxonomy concepts, or XBRL dimensions. |
| Arelle | Not installed or benchmarked. Its documentation describes support for Inline XBRL, XBRL dimensions, taxonomy packages, and ESEF validation. | The `arelle-release` 2.48.1 PyPI wheel was 6,229,663 bytes (about 6.2 MB), before its dependencies; the distribution declares multiple dependencies, including `lxml`. Integration and configuration are more involved than a small XML parser. | Best fit for applying XBRL semantics and taxonomy-aware validation without reimplementing them. Still requires an explicit dependency decision and validation against these issuer packages. |

The timings are a single parse-only experiment, not a benchmark or memory comparison. Arelle references: [official documentation](https://arelle.readthedocs.io/en/latest/), [ESEF support](https://arelle.readthedocs.io/en/latest/esef.html), and [PyPI package metadata](https://pypi.org/project/arelle-release/).

**Recommendation:** use Arelle for production XBRL fact interpretation after approval to add it and its dependencies. Keep a small package-inspection layer and fixtures for testing. A custom `lxml` parser would be lighter, but it would make this project responsible for Inline XBRL transformations, taxonomy semantics, and edge cases that were observed in the samples.

## 3. Results-release PDF experiment

PyMuPDF extracted text from each digital PDF without OCR. Physical page indices provide a workable citation locator, and short page-local excerpts often contain both a metric label and nearby figures. However, keyword matching alone was not selective: the broad metric terms matched 31/32 Air Liquide pages, 26/29 BNP Paribas pages, 10/11 LVMH pages, 21/26 Sanofi pages, and 12/13 TotalEnergies pages. Tables and multi-column layouts can still reorder labels and values.

| PDF | Pages / extracted characters | Page-local examples found |
| --- | --- | --- |
| [Air Liquide H1 2025 PDF](../data/raw/filings/air_liquide_earnings_h1_2025.pdf) | 32 / 122,556 | Page 1: “Group Revenue 13,722”, recurring operating income 2,737, group-share net profit 1,801, EPS 3.12. Page 4 contains strategic-plan target language. |
| [BNP Paribas Q3 2025 PDF](../data/raw/filings/bnp_paribas_earnings_q3_2025.pdf) | 29 / 88,346 | Page 1: revenues 12,569, gross operating income 4,959, and net income 3,044. Page 3 describes operating income of 4,040. The press release also has forward-looking net-income and EPS targets. |
| [LVMH H1 2025 PDF](../data/raw/filings/lvmh_earnings_h1_2025.pdf) | 11 / 50,252 | Page 1: revenue €40 billion, profit from recurring operations €9 billion, group-share net profit €5.7 billion. Page 6 has a consolidated income-statement table; page 4 has an outlook section. |
| [Sanofi Q2 2025 PDF](../data/raw/filings/sanofi_earnings_q2_2025.pdf) | 26 / 120,625 | Page 1 contains business operating income €2,461m, IFRS net income €3,939m, business EPS €1.59, reported IFRS EPS €3.24, and 2025 sales guidance. |
| [TotalEnergies Q4 2025 PDF](../data/raw/filings/totalenergies_earnings_q4_2025.pdf) | 13 / 63,512 | Page 1 includes sales 50,624 (M$), consolidated net income 2,928, and EPS $1.31. An adjusted net operating income table appears on page 9, but text order makes column/value association unreliable. No guidance keyword was found by this scan. |

The figures above are copied from the extracted local PDF text; they demonstrate retrieval, not a financial-data validation. The differing “business”, “recurring”, and IFRS measures are exactly why the metric basis must be included in the output.

### Retrieval, extraction schema, and validation

1. Split extracted text by physical page and retain page number and, when detected, the printed page label. Use issuer-specific aliases and metric-label patterns to rank candidate pages/passages; preserve nearby table headings and layout blocks rather than flattening the whole report.
2. Send only the candidate passages to an LLM, with the instruction to extract no figure that is not explicitly supported. Use strict Pydantic models with extra fields forbidden.
3. Validate each proposed numeric result locally. The required snippet must be verbatim after whitespace normalization, must contain the reported number, and must come from the cited physical page. Parse the number and unit deterministically; reject or flag missing/ambiguous periods. Do not accept the LLM’s confidence score as validation.
4. When a comparable XBRL fact exists for the same metric basis, period, currency, and unit, cross-check it. Keep mismatches as flagged observations; do not silently replace one source with the other.

Suggested strict output shape for numeric figures:

| Field | Type / rule |
| --- | --- |
| `metric` | Required canonical metric name, with measure basis such as `IFRS`, `business`, or `recurring` |
| `value` | Required `Decimal` |
| `unit` | Required; e.g. `EUR million`, `USD/share`, or `%` |
| `period` | Required explicit period text, with normalized start/end dates when available |
| `page_number` | Required positive physical PDF page number |
| `supporting_snippet` | Required verbatim source text containing the number |
| `source_filing_id` / `source_locator` | Required filing identity and page locator |

Qualitative guidance is not a numeric financial fact. Store it as a separate strict `GuidanceClaim` shape with a required statement, period, physical page, and verbatim supporting snippet rather than manufacturing a numeric `value` or `unit`.

**Token estimate:** the table below uses the rough estimate of four characters per token. “Five pages” means the pages with the highest metric-term density in this exploratory scan, not a validated retrieval result.

| PDF | Full extracted text (estimated input tokens) | Five highest-density pages (estimated input tokens) |
| --- | ---: | ---: |
| Air Liquide H1 2025 | 30,639 | 5,815 |
| BNP Paribas Q3 2025 | 22,086 | 4,095 |
| LVMH H1 2025 | 12,563 | 5,884 |
| Sanofi Q2 2025 | 30,156 | 7,376 |
| TotalEnergies Q4 2025 | 15,878 | 7,003 |

These are character-based estimates, not measured tokenizer counts. Add prompt/schema and generated JSON tokens; no model/provider was selected, so no dollar cost is stated. The keyword-hit counts show that candidate ranking needs refinement before treating the five-page estimates as a reliable budget.

## 4. Proposed `financial_facts` schema

Keep the requested query fields and add enough source detail to preserve original XBRL meaning.

| Column | Suggested type | Purpose |
| --- | --- | --- |
| `fact_id` | string | Stable row identifier; retain distinct source facts and corrections |
| `ticker`, `isin` | string | Exact issuer mapping from the filing/universe |
| `period_start`, `period_end` | nullable date / date | XBRL duration or instant period; `period_start` is null for an instant |
| `period_type` | string | `instant` or `duration`; store a verified label such as FY/H1/Q separately |
| `metric` | string | Reviewed canonical metric; keep IFRS, adjusted, business, and recurring bases distinct |
| `value` | decimal | Normalized value after transformation, sign, and scale |
| `currency`, `unit` | nullable string / string | Preserve the unit from the source; do not infer currency from ticker |
| `scale`, `decimals` | nullable integer / string | Source Inline XBRL attributes; allow `decimals="INF"` |
| `concept_qname`, `taxonomy_namespace` | string | Exact concept and taxonomy version/namespace |
| `context_id`, `dimensions` | string / JSON map | Source context and fully qualified dimension/member values |
| `raw_value`, `source_sign`, `unit_ref` | nullable string | Original lexical representation and attributes for audit |
| `source_filing_id` | string | Link to the existing filing record |
| `source_locator` | string | Report path and fact/context locator for XBRL, or physical page for PDF |
| `extraction_method` | string | Parser/model name and version; distinguish deterministic XBRL from PDF extraction |
| `confidence` | categorical string | Deterministic review status such as high / medium / low, not an uncalibrated model probability |
| `revision_status`, `supersedes_fact_id` | nullable string | Preserve original, restated, corrected, and superseding observations |

Do not impose uniqueness on `(ticker, metric, period_end)` alone. The same period can have distinct concepts, units, dimensions, accounting bases, filings, and restatements. A source-level identity should include the filing, exact concept, context/dimensions, unit, and source fact identity (or a raw-value hash when the source has no stable fact ID). Preserve repeated source facts until transformation-aware deduplication has classified them.

## 5. Quality rules, edge cases, and coverage

- **Restatements and corrections:** preserve original and corrected filings/facts, link the superseding record, and flag changed values. Never overwrite historical facts just because a later report repeats or restates a prior period.
- **Period alignment:** store XBRL instant/duration dates as reported. Distinguish fiscal year, half-year, quarter, and calendar period only when the filing or validated period logic supports it.
- **Currency, unit, and scale:** normalize the Inline XBRL transform, then sign and scale using `Decimal`; retain raw attributes. Do not combine EUR, USD, shares, per-share amounts, or percentages. Avoid currency conversion in the extraction layer.
- **Dimensions and segments:** retain fully qualified axis/member values. Do not sum segments or treat dimensional facts as consolidated unless the axis and members establish that interpretation and the metric is additive.
- **Duplicate facts:** compare normalized values and units, not only raw strings. Identical repeated facts may be deduplicated while retaining all locators; conflicting facts require a validation flag and review.
- **Banks and insurers:** BNP Paribas uses interest, insurance, and bank-oriented revenue concepts. Treat its reported top line and gross operating income as explicitly mapped bank metrics, not generic industrial revenue/operating profit.
- **Per-share facts:** use their per-share unit and precision; never apply amount scaling as though they were currency totals.
- **PDF checks:** require the cited snippet to support the number, unit, period, and page. Compare to XBRL only when accounting basis and period match; otherwise mark as not directly comparable.

Coverage in the five parsed annual-report packages:

| Company | Revenue/top line | Operating metric | Net result | Assets / equity | Operating cash flow | Basic EPS |
| --- | --- | --- | --- | --- | --- | --- |
| Air Liquide | Available | IFRS operating profit available; recurring OIR is a separate reported basis | Available | Available | Available | Available |
| BNP Paribas | Available with bank-specific concepts | Gross operating income and IFRS operating profit are distinct | Available | Available | Available | Available |
| LVMH | Available | Available as issuer-extension recurring measures; mapping is unresolved | Available | Available | Available | Available |
| Sanofi | Available as IFRS revenue concepts | IFRS operating profit available; business operating income is distinct | Available | Available | Available | Available |
| TotalEnergies | Available, including an issuer extension excluding excise tax | No dedicated operating-profit concept found in this parse; review the PDF/table or taxonomy labels | Available | Available | Available | Available |

## 6. Open decisions and implementation plan

Open decisions before implementation:

1. Approve Arelle and its transitive dependencies, or accept the ongoing maintenance risk of a custom Inline XBRL implementation.
2. Define canonical metrics for issuer-specific measures (Air Liquide OIR, BNP Paribas gross operating income, LVMH recurring operating results, and Sanofi business operating income).
3. Decide whether user-facing queries default to consolidated facts and expose segment/dimensional facts only when requested.
4. Decide whether qualitative guidance lives in a separate table or remains searchable only in the existing filing chunks.
5. Select an LLM provider/model and budget before estimating monetary cost or enabling live extraction.

Suggested small steps:

1. Approve the parser and metric registry; define Pydantic models and the Parquet schema.
2. Add tiny, local Inline XBRL fixtures covering extension concepts, comma/dot transforms, scale, sign, decimals, units, periods, dimensions, nil facts, and duplicate facts.
3. Implement deterministic XBRL parsing and storage; test idempotency, exact provenance, dimension retention, corrections, and DuckDB queries.
4. Add page-candidate retrieval for PDFs and strict schema validation. Test with fixture PDFs and mocked LLM responses only; no real LLM calls in tests.
5. Build a manually reviewed evaluation set from the five local companies. Measure concept coverage, period/unit accuracy, snippet support, and XBRL/PDF mismatches before exposing the facts as an agent tool.

The test suite should not make network calls. The existing downloaded packages can be used as optional local smoke tests, not as the only unit-test fixtures.
