# Financial facts review sample (phase 3b-1)

The rows below were extracted from the five local 2025 ESEF annual-report
packages using Arelle 2.48.1 and the current exact-QName registry. They are
reported in the package's original units and currencies; amounts are not
rescaled for display. Every row has an exact package/report locator. These
values have **not** been manually checked against the printed statements.
`mapping_reviewed` describes the registry mapping, not the accuracy of the
extracted value.

All rows cover the duration 2025-01-01 through 2025-12-31.

The two LVMH concepts mapped to `lvmh_operating_result` have
the same FY2025 value, 17099000000 EUR, with distinct source locators. Both
facts are preserved and the mapping is `reviewed: true` following confirmation
of the French row label. Validation flags differing values when filing,
period, context, and unit match. In the XHTML table around line 65941, the
French row labels are (verbatim): preceding row, “Autres produits et charges
opérationnels”; target row, “Résultat opérationnel”; following row, “Coût de
la dette financière nette”.

| Ticker | Metric | Concept QName | Value | Unit | Mapping reviewed? | Source locator |
| --- | --- | --- | ---: | --- | --- | --- |
| AI.PA | `revenue` | `ifrs-full:RevenueFromContractsWithCustomers` | 26940200000 | `iso4217:EUR` | yes | `LOCAL:air_liquide_urd_2025.xbri::air_liquide_urd_2025.xbri!/airliquide-2025-12-31-1-fr/reports/airliquide-2025-12-31-1-fr.xhtml#line=59&fact=f-2&index=86091&context=c-2` |
| AI.PA | `group_share_net_result` | `ifrs-full:ProfitLossAttributableToOwnersOfParent` | 3517900000 | `iso4217:EUR` | yes | `LOCAL:air_liquide_urd_2025.xbri::air_liquide_urd_2025.xbri!/airliquide-2025-12-31-1-fr/reports/airliquide-2025-12-31-1-fr.xhtml#line=59&fact=f-38&index=86549&context=c-2` |
| AI.PA | `basic_eps` | `ifrs-full:BasicEarningsLossPerShare` | 6.1 | `iso4217:EUR/xbrli:shares` | yes | `LOCAL:air_liquide_urd_2025.xbri::air_liquide_urd_2025.xbri!/airliquide-2025-12-31-1-fr/reports/airliquide-2025-12-31-1-fr.xhtml#line=59&fact=f-40&index=86582&context=c-2` |
| BNP.PA | `interest_revenue` | `ifrs-full:RevenueFromInterest` | 71532000000 | `iso4217:EUR` | yes | `LOCAL:bnp_paribas_urd_2025.zip::bnp_paribas_urd_2025.zip!/bnp-2025-12-31-1-en/reports/bnp-2025-12-31-1-en.html#line=1&fact=fc_176028&index=22889&context=C4` |
| BNP.PA | `insurance_revenue` | `ifrs-full:InsuranceRevenue` | 10270000000 | `iso4217:EUR` | yes | `LOCAL:bnp_paribas_urd_2025.zip::bnp_paribas_urd_2025.zip!/bnp-2025-12-31-1-en/reports/bnp-2025-12-31-1-en.html#line=1&fact=fc_176044&index=22983&context=C4` |
| BNP.PA | `bank_revenues_from_continuing_activities` | `bnpp:RevenuesFromContinuingActivities` | 51223000000 | `iso4217:EUR` | no | `LOCAL:bnp_paribas_urd_2025.zip::bnp_paribas_urd_2025.zip!/bnp-2025-12-31-1-en/reports/bnp-2025-12-31-1-en.html#line=1&fact=fc_176056&index=23060&context=C4` |
| BNP.PA | `gross_operating_income` | `bnpp:GrossOperatingIncomeFromContinuingActivities` | 19849000000 | `iso4217:EUR` | no | `LOCAL:bnp_paribas_urd_2025.zip::bnp_paribas_urd_2025.zip!/bnp-2025-12-31-1-en/reports/bnp-2025-12-31-1-en.html#line=1&fact=fc_176062&index=23097&context=C4` |
| BNP.PA | `group_share_net_result` | `ifrs-full:ProfitLossAttributableToOwnersOfParent` | 12225000000 | `iso4217:EUR` | yes | `LOCAL:bnp_paribas_urd_2025.zip::bnp_paribas_urd_2025.zip!/bnp-2025-12-31-1-en/reports/bnp-2025-12-31-1-en.html#line=1&fact=fc_176088&index=23227&context=C4` |
| BNP.PA | `basic_eps` | `ifrs-full:BasicEarningsLossPerShare` | 10.29 | `iso4217:EUR/xbrli:shares` | yes | `LOCAL:bnp_paribas_urd_2025.zip::bnp_paribas_urd_2025.zip!/bnp-2025-12-31-1-en/reports/bnp-2025-12-31-1-en.html#line=1&fact=fc_176090&index=23238&context=C4` |
| MC.PA | `revenue` | `ifrs-full:Revenue` | 80807000000 | `iso4217:EUR` | yes | `LOCAL:lvmh_urd_2025.xbri::lvmh_urd_2025.xbri!/IOG4E947OATN0KJYSD45-2025-12-31-1-fr/reports/IOG4E947OATN0KJYSD45-2025-12-31-1-fr.xhtml#line=65793&fact=f1__s1__3__5&index=29642&context=ctx-1` |
| MC.PA | `lvmh_recurring_operating_result` | `LVM:ProfitLossFromOperatingActivitiesRecurringIncludingShareOfProfitOfEquityAccountedInvestees` | 17755000000 | `iso4217:EUR` | yes | `LOCAL:lvmh_urd_2025.xbri::lvmh_urd_2025.xbri!/IOG4E947OATN0KJYSD45-2025-12-31-1-fr/reports/IOG4E947OATN0KJYSD45-2025-12-31-1-fr.xhtml#line=65903&fact=f1__s1__3__11&index=29722&context=ctx-1` |
| MC.PA | `lvmh_operating_result` | `LVM:ProfitLossFromOperatingActivitiesAfterShareOfProfitLossOfAssociatesAndJointVenturesInOperatingActivity` | 17099000000 | `iso4217:EUR` | yes | `LOCAL:lvmh_urd_2025.xbri::lvmh_urd_2025.xbri!/IOG4E947OATN0KJYSD45-2025-12-31-1-fr/reports/IOG4E947OATN0KJYSD45-2025-12-31-1-fr.xhtml#line=65941&fact=f1__s1__3__13&index=29749&context=ctx-1` |
| MC.PA | `lvmh_operating_result` | `LVM:ProfitLossFromOperatingActivitiesAfterShareOfProfitLossOfAssociatesAndJointVentures` | 17099000000 | `iso4217:EUR` | yes | `LOCAL:lvmh_urd_2025.xbri::lvmh_urd_2025.xbri!/IOG4E947OATN0KJYSD45-2025-12-31-1-fr/reports/IOG4E947OATN0KJYSD45-2025-12-31-1-fr.xhtml#line=68832&fact=f1__s5__3__5&index=31963&context=ctx-1` |
| MC.PA | `group_share_net_result` | `ifrs-full:ProfitLossAttributableToOwnersOfParent` | 10878000000 | `iso4217:EUR` | yes | `LOCAL:lvmh_urd_2025.xbri::lvmh_urd_2025.xbri!/IOG4E947OATN0KJYSD45-2025-12-31-1-fr/reports/IOG4E947OATN0KJYSD45-2025-12-31-1-fr.xhtml#line=66089&fact=f1__s1__3__21&index=29856&context=ctx-1` |
| MC.PA | `basic_eps` | `ifrs-full:BasicEarningsLossPerShare` | 21.86 | `iso4217:EUR/xbrli:shares` | yes | `LOCAL:lvmh_urd_2025.xbri::lvmh_urd_2025.xbri!/IOG4E947OATN0KJYSD45-2025-12-31-1-fr/reports/IOG4E947OATN0KJYSD45-2025-12-31-1-fr.xhtml#line=66110&fact=f1__s1__3__22&index=29872&context=ctx-1` |
| SAN.PA | `net_sales` | `ifrs-full:RevenueFromSaleOfGoods` | 43626000000 | `iso4217:EUR` | yes | `LOCAL:sanofi_urd_2025.zip::sanofi_urd_2025.zip!/sny-2025-12-31-2-fr/reports/sny-2025-12-31-2-fr.xhtml#line=111&fact=f-9&index=82742&context=c-1` |
| SAN.PA | `other_revenue` | `ifrs-full:OtherRevenue` | 3090000000 | `iso4217:EUR` | yes | `LOCAL:sanofi_urd_2025.zip::sanofi_urd_2025.zip!/sny-2025-12-31-2-fr/reports/sny-2025-12-31-2-fr.xhtml#line=111&fact=f-123&index=149933&context=c-1` |
| SAN.PA | `group_share_net_result` | `ifrs-full:ProfitLossAttributableToOwnersOfParent` | 7813000000 | `iso4217:EUR` | yes | `LOCAL:sanofi_urd_2025.zip::sanofi_urd_2025.zip!/sny-2025-12-31-2-fr/reports/sny-2025-12-31-2-fr.xhtml#line=111&fact=f-189&index=150836&context=c-1` |
| SAN.PA | `basic_eps` | `ifrs-full:BasicEarningsLossPerShare` | 6.4 | `iso4217:EUR/xbrli:shares` | yes | `LOCAL:sanofi_urd_2025.zip::sanofi_urd_2025.zip!/sny-2025-12-31-2-fr/reports/sny-2025-12-31-2-fr.xhtml#line=111&fact=f-204&index=151037&context=c-1` |
| TTE.PA | `revenue` | `ifrs-full:RevenueFromContractsWithCustomers` | 201196000000 | `iso4217:USD` | yes | `LOCAL:totalenergies_urd_2025.zip::totalenergies_urd_2025.zip!/529900S21EQ1BO4ESM68-2025-12-31-1-fr/reports/529900S21EQ1BO4ESM68-2025-12-31-1-fr.xhtml#line=71817&fact=tag_32488680184971744&index=97599&context=C35090090865791636` |
| TTE.PA | `revenue_excluding_excise_tax` | `tot:RevenueFromContractsWithCustomersExcludingExciseTax` | 182344000000 | `iso4217:USD` | no | `LOCAL:totalenergies_urd_2025.zip::totalenergies_urd_2025.zip!/529900S21EQ1BO4ESM68-2025-12-31-1-fr/reports/529900S21EQ1BO4ESM68-2025-12-31-1-fr.xhtml#line=71851&fact=tag_32488680189502601&index=97637&context=C35090090865791636` |
| TTE.PA | `group_share_net_result` | `ifrs-full:ProfitLossAttributableToOwnersOfParent` | 13127000000 | `iso4217:USD` | yes | `LOCAL:totalenergies_urd_2025.zip::totalenergies_urd_2025.zip!/529900S21EQ1BO4ESM68-2025-12-31-1-fr/reports/529900S21EQ1BO4ESM68-2025-12-31-1-fr.xhtml#line=72106&fact=tag_32488680221768398&index=97931&context=C35090090865791636` |
| TTE.PA | `basic_eps` | `ifrs-full:BasicEarningsLossPerShare` | 5.84 | `iso4217:USD/xbrli:shares` | yes | `LOCAL:totalenergies_urd_2025.zip::totalenergies_urd_2025.zip!/529900S21EQ1BO4ESM68-2025-12-31-1-fr/reports/529900S21EQ1BO4ESM68-2025-12-31-1-fr.xhtml#line=72140&fact=tag_32488680223521552&index=97969&context=C35090090865791636` |

## FY2025 consolidated coverage

The statuses below are based on extracted facts for FY2025 duration metrics and
the 2025-12-31 instant for balance-sheet metrics. `Present` means at least one
non-nil consolidated fact was found; none of these five packages was
dimensioned-only for the listed measures.

| Ticker | Assets | Equity | Equity attributable to owners | Operating cash flow | IFRS operating result |
| --- | --- | --- | --- | --- | --- |
| AI.PA | present | present | present | present | present |
| BNP.PA | present | present | present | present | present |
| MC.PA | present | present | present | present | absent |
| SAN.PA | present | present | present | present | present |
| TTE.PA | present | present | present | present | absent |

Both Parquet tables now include comparative periods from the selected local
packages: AI.PA and BNP.PA have facts ending in 2023–2025; MC.PA, SAN.PA, and
TTE.PA have facts ending in 2022–2025. `facts-show` defaults to the latest
available period for the selected ticker and metric; `--period` selects an
earlier year or end date.

LVMH's operating result is represented by the three separate extension
concepts shown above, not by `ifrs-full:ProfitLossFromOperatingActivities`.
Sanofi's package does not contain `ifrs-full:Revenue`; its two tagged revenue
concepts remain separate as `net_sales` and `other_revenue`, with no computed
total.

## EPS source attributes

These are the Arelle-extracted raw attributes and stored values for the same
FY2025 facts. `sign=None` means the source fact has no sign attribute. They
have not been compared with external sources.

| Ticker | Value stored | Raw text | Scale | Decimals | Format | Sign |
| --- | ---: | --- | ---: | --- | --- | --- |
| AI.PA | 6.1 | `6,10` | 0 | `2` | `ixt:num-comma-decimal` | none |
| TTE.PA | 5.84 | `5,84` | 0 | `2` | `ixt:num-comma-decimal` | none |

BNP Paribas has no generic `revenue` mapping here: its interest revenue,
insurance revenue, continuing-activities revenue, and gross operating income
remain separate bank measures. Sanofi's `net_sales` and `other_revenue` rows
come from distinct IFRS concepts and are not summed by this extractor.
TotalEnergies' `revenue` includes excise taxes (the press release calls this
“sales”), while `revenue_excluding_excise_tax` excludes them. The
`mapping_reviewed` column reflects the registry's review flag; it is not a
validation of reported values.
