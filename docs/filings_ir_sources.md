# Filing coverage: reconciliation and IR source research

Research snapshot: 2026-12-12. The LVMH mapping and the four v2 proposals for Hermès, Michelin, Saint-Gobain, and Veolia have been approved and applied. Their exact-ISIN, LEI, and legal-name evidence remains documented below and in the universe. No filings were downloaded, no archive was scraped, no SEC provider was implemented, and no dependency was added. Airbus IR access remains blocked; no additional Airbus requests were made after that restriction was set.

## A. AMF name mismatches

Exact-ISIN candidates were queried from the public Info-Financiere AMF index and compared with the current universe. LEIs below were consistent across the reviewed candidate records; some older records omit LEI. Dissemination codes are not document types. Sample dates show that these are active current issuers, but recency alone does not establish identity.

| Company / universe ISIN | AMF issuer name / ISIN | LEI | Codes observed | Recent sample records | Verdict |
| --- | --- | --- | --- | --- | --- |
| Hermès / `FR0000052292` | `HERMES INTERNATIONAL` / exact | `969500Y4IJGHJE2MTJ13` | `MKW` | Third Quarter 2026 Revenue (2026-10-22); 2026 Half-year Financial Report (2026-07-29); voting-rights notice (2026-12-10) | `approved` |
| LVMH / `FR0000121014` | `LVMH MOET HENNESSY-LOUIS VUITTON` / exact | `IOG4E947OATN0KJYSD45` | `307`, `MKW` | Share transactions disclosure (2026-12-08); 2026 Interim dividend (2026-11-27) | `approved` |
| Michelin / `FR001400AJ45` | `COMPAGNIE GENERALE DES ETABLISSEMENTS MICHELIN` / exact | `549300SOSI58J6VIW052` | `307`, `MKW` | Capital reduction / cancellation of treasury shares (2026-12-10); own-share trading notice (2026-11-26) | `approved` |
| Saint-Gobain / `FR0000125007` | `COMPAGNIE DE SAINT-GOBAIN` / exact | `NFONVGN05Z0FMN5PEC35` | `ECO` | Sale agreement announcement (2026-12-10); share-buyback notice (2026-12-07) | `approved` |
| Veolia / `FR0000124141` | `VEOLIA ENVIRONNEMENT` / exact | `969500LENY69X51OOT31` | `BWR` | Inside-information/news release (2026-12-07); voting-rights notice (2026-12-03) | `approved` |

For the four approved mappings, legal names are identical to the AMF candidate names after simple normalization. GLEIF LEIs and Annuaire legal-entity records were retrieved on 2026-12-12; their URLs and the approved mapping evidence are recorded in [`filings_reconciliation_proposals_v2.csv`](../data/universe/filings_reconciliation_proposals_v2.csv) and in `legal_name_source` in the universe. The matching rule remains exact ISIN + consistent LEI + normalized legal-name equality; no fuzzy matching was added. Michelin's historical `FR0000121261` records remain separate from its current `FR001400AJ45` mapping.

LVMH and the four proposed mappings are now `amf_verified` by owner approval. Michelin's mapping is limited to current ISIN `FR001400AJ45`; historical `FR0000121261` records remain separate.

## B. Airbus, ArcelorMittal, and Stellantis

### AMF-index result and regulator claims

The exact-ISIN Info-Financiere check produced historical Airbus matches, but no exact-ISIN records for ArcelorMittal or Stellantis. Of the 40 current universe ISINs, the index therefore has records for 38: the 32 already verified, five name-mismatch cases above, and Airbus historical hits. This is an index-presence count, not a count of verified current issuer mappings.

- **Airbus (`NL0000235190`):** the 19 reviewed indexed records are historical (2007-2010), under `EADS` or `SES WORLD SKIES`. EADS may represent predecessor-era records, but the current mapping is not approved. The `SES WORLD SKIES` association is unrelated and must not be linked to Airbus. The current Airbus site identifies Airbus SE as registered in the Netherlands in its [Terms of Use](https://www.airbus.com/en/terms-of-use). I did not verify a company-specific Dutch AFM register entry.
- **ArcelorMittal (`LU1598757687`):** no exact-ISIN AMF result. SEC EDGAR identifies it as a foreign issuer, shows a Luxembourg address, and has recent 6-K filings plus annual 20-F records. The company's IR pages could not be retrieved by the available direct fetch (403), so its own IR terms, robots policy, and formats were not verified. I did not verify a company-specific Dutch AFM record.
- **Stellantis (`NL00150001Q9`):** no exact-ISIN AMF result. Its SEC CIK `1605484` was verified; an earlier browser view showed recent 6-K entries, but a repeated direct request for the candidate Atom endpoint returned 403, so a reusable endpoint was not confirmed. Its official IR site offers periodic financial reports and a financial calendar. The claim that it files with the Dutch AFM was not verified from a company-specific AFM entry; do not rely on that claim yet.

Airbus was not found in the SEC company-ticker lookup used for this check. This is not proof that no Airbus-related SEC filings exist; it means no current Airbus EDGAR mapping was established here.

### Successfully fetched official source URLs

Status codes reflect successful page/API retrieval during this investigation. For the Stellantis pages, web retrieval succeeded while direct scripted requests to the site returned 403; treat that difference as an automation-access constraint, not as permission to circumvent it.

| Issuer / source | URL | Status | What it establishes |
| --- | --- | ---: | --- |
| Airbus investor overview | [airbus.com/en/investors](https://www.airbus.com/en/investors) | 200 | Investor results, reports, and upcoming-events navigation |
| Airbus financial results | [airbus.com/en/investors/financial-results](https://www.airbus.com/en/investors/financial-results) | 200 | Annual, half-year, Q1, and nine-month releases/statements; PDF and ESEF ZIP links |
| Airbus annual reports | [airbus.com/en/investors/annual-reports](https://www.airbus.com/en/investors/annual-reports) | 200 | Annual report/financial statement PDFs and ESEF packages |
| Airbus financial events calendar | [airbus.com/en/investors/upcoming-events-presentations](https://www.airbus.com/en/investors/upcoming-events-presentations) | 200 | Past and future financial disclosure dates |
| Airbus press-release archive | [airbus.com/en/newsroom/press-releases](https://www.airbus.com/en/newsroom/press-releases) | 200 | HTML archive; current releases include dated summaries and links |
| Airbus terms | [airbus.com/en/terms-of-use](https://www.airbus.com/en/terms-of-use) | 200 | Prohibits extracting or reusing site content absent specific authorization |
| Airbus robots policy | [airbus.com/robots.txt](https://www.airbus.com/robots.txt) | 200 | Some paths are disallowed; `/en/terms-of-use` is disallowed; no numeric rate limit found |
| Stellantis investor overview | [stellantis.com/en/investors](https://www.stellantis.com/en/investors) | 200 | Financial calendar: FY, Q1, Q2, Q3, and AGM dates |
| Stellantis financial reports | [stellantis.com/en/investors/reporting/financial-reports](https://www.stellantis.com/en/investors/reporting/financial-reports) | 200 | 3-, 6-, and 9-month interim PDFs, annual reports, and ESEF ZIP packages |
| Stellantis press releases | [stellantis.com/en/news/press-releases](https://www.stellantis.com/en/news/press-releases) | 200 | Dated HTML press-release archive, including Q3 financial results |
| Stellantis events | [stellantis.com/en/news/recent-events](https://www.stellantis.com/en/news/recent-events) | 200 | Events archive; the requested `/en/investors/events` path redirects here |
| Stellantis robots policy | [stellantis.com/robots.txt](https://www.stellantis.com/robots.txt) | 200 | `User-agent: * Allow: /`, with several tracking-parameter exclusions |
| SEC fair-access policy | [sec.gov/os/accessing-edgar-data](https://www.sec.gov/os/accessing-edgar-data) | 200 | Max 10 requests/second; scripted requests must identify the user/company and include a real contact email in `User-Agent` |
| SEC company tickers data | [sec.gov/files/company_tickers.json](https://www.sec.gov/files/company_tickers.json) | 200 | Looked up the SEC company identifiers; Stellantis `1605484`, ArcelorMittal `1243429`; no Airbus match was found |
| SEC ArcelorMittal 6-K Atom feed | [SEC EDGAR 6-K feed](https://www.sec.gov/cgi-bin/browse-edgar?action=getcompany&CIK=0001243429&type=6-K%25&dateb=&owner=exclude&start=0&count=10&output=atom) | 200 | Recent event-driven foreign-issuer reports; latest observed filing date 2026-12-11 |
| Info-Financiere AMF index | [Info-Financiere records API](https://www.info-financiere.gouv.fr/api/explore/v2.1/catalog/datasets/flux-amf-new-prod/records) | 200 | Exact-ISIN candidate searches and historical Airbus associations |

The SEC pages also showed ArcelorMittal annual 20-F records dated 2026-03-06, 2025-03-10, and 2024-02-28. EDGAR 20-F/6-K records provide structured metadata and filing documents; this research did not download or inspect the filings' attached documents. The SEC policy is an access policy, not a blanket content-reuse license. No SEC-specific license grant was established here.

A repeat direct request for the Stellantis SEC 6-K Atom route returned 403, as did a direct request to an ArcelorMittal SEC archive root. The earlier Stellantis browser view is evidence that filings were displayed there, but not a verified endpoint for automated use. Do not retry with evasive techniques; confirm an approved User-Agent and endpoint first.

### Document availability and cadence

| Company | Verified document types/formats | Observed cadence |
| --- | --- | --- |
| Airbus | Official investor pages list annual reports and financial statements (PDF), annual ESEF ZIP, half-year results/statements (PDF), Q1 and nine-month results/statements (PDF), and HTML press releases. | FY, Q1, half-year, and nine-month reporting; releases are dated. No official RSS/API was found in the checked pages. |
| ArcelorMittal | SEC EDGAR Atom index for 6-K, and 20-F annual-filing records. The filings' attached formats were not inspected; the company's own IR content was inaccessible to the direct fetch used. | 6-K is event-driven and frequent (multiple recent filings); 20-F is annual. No official IR RSS/API was verified. |
| Stellantis | Official financial-report page lists annual and interim PDFs (3-, 6-, and 9-month periods) and annual ESEF ZIP; press-release archive is HTML. Earlier browser evidence showed 6-K filings, but direct repeat access to the candidate Atom endpoint returned 403. | Financial calendar lists Q1, Q2, Q3, full-year, and AGM events; interim reports are available for 3/6/9 months. No official IR RSS/API was found in the checked pages. |

The Airbus and Stellantis investor pages show voluntary quarterly/quarterly-period reporting in addition to annual and half-year material. This is company-specific practice, not evidence that quarterly releases are generally present in the AMF flow.

The issuer pages label annual ZIP packages as ESEF, but the packages were not downloaded or opened in this exploration; their internal XBRL/iXBRL contents are therefore not independently confirmed. EDGAR Atom is XML metadata. The attached filing formats were not downloaded or inspected.

### Access, terms, and robots

- **Airbus:** its Terms of Use expressly prohibit extracting or reusing all or part of site content without authorization. The robots file disallows some paths (including its terms page), but does not state a request rate. Public availability of a PDF/ESEF link is not permission to bulk-fetch it. Do not poll or ingest Airbus IR content until rights and permitted access are confirmed.
- **Stellantis:** robots permits general crawling but excludes certain tracking-parameter URLs. The checked official pages did not expose a clear reuse license or API/feed. Direct scripted access returned 403, despite successful page retrieval through the web reader. Do not work around the 403; obtain terms/access guidance before automation.
- **ArcelorMittal:** direct requests to its official IR pages returned 403, so neither its terms nor robots policy could be verified. Do not automate its IR site based on this evidence.
- **SEC EDGAR:** obey its current fair-access policy: no more than 10 requests/second and a descriptive `User-Agent` that includes a real contact email. This project has no approved contact email yet, so automated EDGAR polling is blocked until one is supplied. Cache and pace below the ceiling; the ceiling is not a recommended target rate.
- **Attribution:** store the source URL, retrieval time, filing date/accession, and original filename for EDGAR/issuer documents. The Info-Financiere/AMF feed has its own Open Licence 2.0 attribution rules described in [`filings_exploration.md`](./filings_exploration.md).

### Source registry

[`config/filings_sources.yaml`](../config/filings_sources.yaml) contains three disabled `ir_only` entries. Airbus has `terms_checked: false` and an authorization-required note. The SEC entries preserve the CIKs and approval state, but their endpoint URLs are intentionally empty because SEC API documentation and provider work are deferred at your request.

| Ticker | Candidate source | Candidate URLs | Poll interval proposal | Notes |
| --- | --- | --- | --- | --- |
| `AIR.PA` | `issuer_ir` | Airbus financial results, annual reports, and events pages above | `weekly`, disabled | Authorization required; no fetching, polling, ingestion, or legacy AMF linking. |
| `MT.AS` | `sec_edgar` | No JSON endpoint configured yet | `daily`, disabled | CIK `1243429` is recorded; JSON endpoint research and provider deferred. Previously inspected HTML/Atom URLs are not configured. |
| `STLAP.PA` | `sec_edgar` | No JSON endpoint configured yet | `daily`, disabled | CIK `1605484` is recorded; JSON endpoint research and provider deferred. Previously inspected HTML/Atom URLs are not configured. |

SEC implementation is paused. When resumed, investigate the documented JSON endpoints and implement Stellantis first, then reuse the provider for ArcelorMittal. Airbus remains blocked until written authorization permits its content use.

## Decisions needed from the owner

1. Airbus requires written authorization before any IR access; it remains disabled and `terms_checked: false`.
2. SEC EDGAR implementation is deferred. Before resuming, configure a compliant `SEC_USER_AGENT` and verify the current documented API endpoints.
3. No company-specific Dutch AFM register entry was verified; no further AFM-register work is planned.
