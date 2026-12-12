# Regulated filings exploration

## Scope and evidence

This report records the source research and implementation boundary for phase 3a. The sources reviewed were the [DILA AMF documentation directory](https://echanges.dila.gouv.fr/OPENDATA/AMF/0%20Presentation%20et%20documentation%20flux%20AMF/), including the [API presentation](https://echanges.dila.gouv.fr/OPENDATA/AMF/0%20Presentation%20et%20documentation%20flux%20AMF/DILA_API-INFO-FINANCIERE_Presentation_20250325.pdf), [INFO-FINANCIERE presentation](https://echanges.dila.gouv.fr/OPENDATA/AMF/0%20Presentation%20et%20documentation%20flux%20AMF/DILA_INFO-FINANCIERE_Presentation_20250325.pdf), [flux notices](https://echanges.dila.gouv.fr/OPENDATA/AMF/0%20Presentation%20et%20documentation%20flux%20AMF/DILA-Notices_relatives_au_Flux_AMF_20250409.pdf), and [AMF XML schema](https://echanges.dila.gouv.fr/OPENDATA/AMF/0%20Presentation%20et%20documentation%20flux%20AMF/Schema_XSD_donnees_AMF.xsd). The [BDIF RSS subscriptions page](https://bdif.amf-france.org/en/abonnements-via-rss) and the [Info-Financiere search API](https://www.info-financiere.gouv.fr/api/records/1.0/search/?dataset=flux-amf-new-prod) were also checked.

The AMF supplies regulated information to DILA for publication through Info-Financiere. Numbered directories in the AMF flow are dissemination-code partitions, not document classes: the XSD carries the issuer dissemination code (`IDI_COD_DIF`), while document type is represented separately. For example, sampled directory `101` contained a Sartorius Stedim inside-information release; directory `200` contained an additional-information annual-report document for Société Financière de la Nef. The directory number alone does not identify a filing type.

## What the flow contains

The documentation and API classify filings using document metadata, rather than the numbered directory:

| Information class | Examples observed/documented |
| --- | --- |
| Periodic information | Annual and half-year financial reports, notices that financial documents are available, and payments-to-governments reports |
| Ongoing/permanent information | Inside information, voting-rights and share-capital notices, and issuer own-share transactions |
| Other/additional information | Registration documents and prospectus-related information, among other document subtypes |

These flows cover listed issuers' regulated periodic and ongoing disclosures, including annual and half-year reporting and some results releases. They are not a guarantee of complete coverage of voluntary quarterly sales releases.

The flow pairs structured XML metadata with an attachment. The documentation describes XML with ZIP or XHTML attachment formats; the notices describe the XML+ZIP and XML+XHTML formats as the exclusive formats from 2022. Sample annual-report packages included XHTML and XBRL-related files, while sampled results releases were PDFs. Info-Financiere also exposes searchable metadata through its API. DILA describes the flow as continuously available (24/7/7); this is not a promise that every issuer publishes each kind of voluntary release.

### Identifiers and metadata

The XSD and API records provide useful filing-level provenance:

- Issuer name and ISIN are required by the schema. Ticker, market, LEI, and AMF identifiers are available where supplied; they are not all consistently populated.
- The schema does not define a SIREN field. Do not infer one from a name or ticker.
- `INF_TIT_INF` carries the information title; `INF_STP_INF` carries document type/subtype codes; `INF_DAT_EMT` carries a date/time; language and dissemination attributes are also present.
- `UIN_IDT_UIN` identifies the information notice. `IDI_COD_DIF` identifies the issuer's dissemination code. Attachments are named in `INF_FIC_NOM`.
- Status and predecessor/correction fields (`INF_UPG_STS`, `INF_UPG_REL`) can describe updates or replacement relationships. Preserve these relationships rather than treating a correction as an unrelated new filing.

Recommended primary filing identity: dissemination code + UIN. Keep a content hash as a secondary duplicate check, and retain correction/status links. The attachment filename is not a reliable unique identifier.

## BDIF RSS

The BDIF page provides RSS subscriptions for the listed information categories. The observed English feed URLs are:

| Category | Feed URL |
| --- | --- |
| All information | `https://bdif.amf-france.org/back/api/v1/rss?lang=en` |
| Directors' disclosures | `https://bdif.amf-france.org/back/api/v1/rss?lang=en&typesInfo=DD` |
| Final terms | `https://bdif.amf-france.org/back/api/v1/rss?lang=en&typesInfo=FT` |
| Takeover bids | `https://bdif.amf-france.org/back/api/v1/rss?lang=en&typesInfo=OPA` |
| Thresholds/shareholder matters | `https://bdif.amf-france.org/back/api/v1/rss?lang=en&typesInfo=SPDE` |
| Net short positions | `https://bdif.amf-france.org/back/api/v1/rss?lang=en&typesInfo=VAD` |
| Prospectuses and other information documents | `https://bdif.amf-france.org/back/api/v1/rss?lang=en&typesInfo=VISA` |

The items observed contain `title`, `link`, `description`, `pubDate`, `guid`, and `dc:date`. RSS is usable to detect new items in the categories it exposes. The category list does not provide dedicated annual-report, half-year-report, URD, or inside-information subscriptions; use the Info-Financiere API/AMF flow for broad filing-type coverage, with RSS as a lightweight notification channel rather than the canonical archive.

## Reuse and request etiquette

The DILA documentation states that the information is reusable under the French Open Licence 2.0. Its attribution instructions require identifying the parent dataset, the complete download URL, filename, and file date. See the [Open Licence 2.0 text](https://www.etalab.gouv.fr/wp-content/uploads/2017/04/ETALAB-Licence-Ouverte-v2.0.pdf) and the DILA notices linked above. Preserve this attribution with every downloaded document.

No numeric rate limit was found in the reviewed DILA/BDIF documentation. The DILA `robots.txt` path returned 404 during the check; the BDIF robots path returned the application shell rather than a usable robots policy. Those observations do not grant permission to crawl without limits. Prefer the documented API/feed, send a descriptive User-Agent, cache responses, use conditional requests where supported, pace requests conservatively, and back off on errors. Check source-specific terms before using issuer IR sites.

## Linking filings to the CAC 40 universe

Use the ISIN from [the project universe](../data/universe/cac40.csv) as the primary join key. Normalize issuer names only as a cross-check; use the AMF ticker and market as additional evidence, not as a substitute for an identifier. A match should be marked verified only when the record's issuer identity is consistent with the current company. Never manufacture an ISIN, SIREN, or AMF identifier.

A bulk exact-ISIN search of the current 40-row universe found AMF-index records for 38 ISINs. This establishes index presence, not a fully validated current issuer mapping:

- Five were checked against current issuer records and sampled filings: Air Liquide (`FR0000120073`), BNP Paribas (`FR0000131104`), LVMH (`FR0000121014`), Sanofi (`FR0000120578`), and TotalEnergies (`FR0000120271`).
- Airbus (`AIR.PA`, `NL0000235190`) is **unresolved**. The indexed matches are historical and include legacy EADS naming; one record associates the ISIN with `SES WORLD SKIES`. Do not automatically link those records to current Airbus filings without reconciling the issuer identity.
- No exact ISIN match was found in this index check for **ArcelorMittal** (`MT.AS`, `LU1598757687`) or **Stellantis** (`STLAP.PA`, `NL00150001Q9`).

The AMF's CAC 40 facet also includes legacy constituents and must not be used as the current universe. The later exact-name reconciliation outcomes are recorded under [implementation status](#implementation-status).

## Sample documents and PDF extraction

Ten samples (five annual-report packages and five results releases) are retained under the git-ignored [`data/raw/filings/`](../data/raw/filings/) directory. The report packages are 2025 universal registration/annual reports; results releases cover the periods shown below.

| Issuer | Annual-report package | Results-release PDF |
| --- | --- | --- |
| Air Liquide | [`air_liquide_urd_2025.xbri`](../data/raw/filings/air_liquide_urd_2025.xbri) | [`air_liquide_earnings_h1_2025.pdf`](../data/raw/filings/air_liquide_earnings_h1_2025.pdf) |
| BNP Paribas | [`bnp_paribas_urd_2025.zip`](../data/raw/filings/bnp_paribas_urd_2025.zip) | [`bnp_paribas_earnings_q3_2025.pdf`](../data/raw/filings/bnp_paribas_earnings_q3_2025.pdf) |
| LVMH | [`lvmh_urd_2025.xbri`](../data/raw/filings/lvmh_urd_2025.xbri) | [`lvmh_earnings_h1_2025.pdf`](../data/raw/filings/lvmh_earnings_h1_2025.pdf) |
| Sanofi | [`sanofi_urd_2025.zip`](../data/raw/filings/sanofi_urd_2025.zip) | [`sanofi_earnings_q2_2025.pdf`](../data/raw/filings/sanofi_earnings_q2_2025.pdf) |
| TotalEnergies | [`totalenergies_urd_2025.zip`](../data/raw/filings/totalenergies_urd_2025.zip) | [`totalenergies_earnings_q4_2025.pdf`](../data/raw/filings/totalenergies_earnings_q4_2025.pdf) |

The initial comparison used `pypdf` and PyMuPDF 2.2 (`pymupdf`) in the local `.venv`; those raw extracted character counts were:

| PDF | Pages | pypdf characters | PyMuPDF characters |
| --- | ---: | ---: | ---: |
| Air Liquide H1 2025 | 32 | 91,812 | 122,556 |
| BNP Paribas Q3 2025 | 29 | 67,950 | 88,346 |
| LVMH H1 2025 | 11 | 27,975 | 50,252 |
| TotalEnergies Q4 2025 | 13 | 24,242 | 63,512 |
| Sanofi Q2 2025 | 26 | 80,670 | 120,625 |

These counts measure extracted text volume, not accuracy. Both libraries produced searchable text from the digitally generated PDFs and exposed table values, but neither produced dependable structured tables; numeric cells and adjacent prose can be interleaved or reordered, especially in multi-column layouts. PyMuPDF's geometry-sorted extraction was useful on multi-column pages but did not make table structure reliable. Printed page labels such as Air Liquide `PAGE 2/32` and LVMH `1/11` were present in both outputs. On inspected BNP pages, PyMuPDF retained footer page numbers that were absent from pypdf output. For citations, retain the physical 1-based PDF page index and, separately where available, the printed page label. The implementation uses `pymupdf>=1.26,<2` as its runtime dependency; `pypdf` is not required. The structured XHTML/XBRL content in URD packages should be preferred over PDF extraction when available.

## Quarterly releases and investor-relations coverage

Quarterly reports are voluntary in France; the AMF/DILA flow contains examples of issuer results releases, including the sampled periods above, but this does not establish complete or consistent coverage of voluntary quarterly sales releases. An absence from a particular feed is not evidence that an issuer did not publish results.

For reliable coverage, maintain a reviewed source registry for each company containing its official investor-relations financial-results/press-release archive, results calendar, any official RSS/API endpoint, terms, and polling policy. These issuer pages are needed as a fallback for voluntary quarterly sales releases that are absent from the AMF flow. No common, verified IR endpoint for all 40 companies was established here; page URLs should be collected and checked issuer by issuer rather than guessed.

## Phase 3a implementation design

### Filing model and provider

Use a typed `Filing` record containing:

- stable internal ID and source record ID;
- source/provider, issuer name, matched ticker (optional until verified), ISIN, LEI, and AMF identifiers where present;
- original title, normalized `doc_type`/subtype, source language, reporting period, `published_at`, and `fetched_at`;
- metadata URL, attachment/source URL, attachment filename, media type, local raw path, and content hash;
- source status/correction relationship and attribution/license metadata.

Define a `FilingsProvider` interface for listing metadata and retrieving an attachment. Implement AMF/DILA first, with an issuer-IR provider as a separate source. Keep HTTP and parsing inside providers; leave issuer matching, normalization, storage, and extraction independently testable.

### Storage, extraction, and deduplication

- Preserve downloaded source files unchanged under `data/raw/filings/{source}/{ticker-or-unmatched}/{year}/`; retain the original filename and provenance.
- Store normalized metadata separately, for example in `data/parquet/filings.parquet`. Do not mix filings with price/news tables.
- For PDFs, emit page-aware text chunks with physical `page_number` (1-based), optional printed page label, ticker, doc type, reporting period, publication time, source URL, extractor/version, and content hash. For XHTML/XBRL, chunk by document headings/sections and retain a source locator; do not invent page numbers for content without pagination.
- Deduplicate AMF records on dissemination code + UIN, using attachment hash as a secondary check. Preserve correction/replacement links and statuses. For IR-only records, use the canonical source URL and publication date plus attachment hash, while retaining distinct revisions.
- Apply attribution and source-specific reuse terms to retained source documents and derived extracts.

### Open questions before implementation

1. Reconcile all 40 universe entries to current AMF issuer identities; resolve Airbus, ArcelorMittal, and Stellantis before enabling automatic joins.
2. Decide whether incomplete AMF coverage is acceptable for the first release or whether each issuer's IR archive must be onboarded before reporting completeness.
3. Validate source-specific reuse terms and practical request limits for each IR site.
4. Choose extraction behavior for tables and scanned PDFs; the two tested text extractors do not reliably reconstruct table geometry, and OCR would require a separately approved dependency.
5. Define retention and storage policy for original attachments and extracted text, including corrections and duplicate versions.

## Implementation status

Phase 3a now implements the Info-Financiere metadata provider, exact-ISIN
reconciliation and review output, raw attachment storage, idempotent Parquet
metadata/chunk storage, and PyMuPDF page extraction for PDFs. XHTML/XBRL
attachments remain raw-only with extraction deferred. Run
`uv run finagent reconcile-universe` before
`uv run finagent ingest-filings --since YYYY-MM-DD`; only `amf_verified`
companies are eligible for ingestion. Validation reports per-ticker filing
coverage and explicitly labels IR-only and unverified issuers as not covered.
An exact-ISIN candidate can be manually approved with
`uv run finagent reconcile-universe --approve ISIN` after reviewing the
candidate CSV; this approval is recorded in `reconciliation_note`. The three
designated IR-only ISINs cannot be approved through that override.

The 2026-12-12 reconciliation initially marked 32 issuers `amf_verified`,
five `amf_unverified`, and the three designated issuers `ir_only`. The owner
approved LVMH and the four legal-name proposals (Hermès, Michelin,
Saint-Gobain, and Veolia); all 37 issuers with verified AMF mappings are now
`amf_verified`, and the three designated issuers remain `ir_only`. The four
approved mappings use exact ISINs, consistent LEIs, and official legal-name
evidence recorded in the universe. Michelin's mapping covers only current ISIN
`FR001400AJ45`; historical `FR0000121261` records remain separate. Airbus
returned only legacy/mismatched names (`EADS`, `SES WORLD SKIES`);
ArcelorMittal and Stellantis returned no exact-ISIN records.
