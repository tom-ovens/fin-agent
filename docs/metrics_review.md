# Financial metric mappings awaiting review

These five issuer-extension concept mappings remain `reviewed: false` in
[`config/metrics.yaml`](../config/metrics.yaml). The English labels below are
the exact labels returned by Arelle from the taxonomy/extension labels in the
local sample packages. The descriptions restate only those labels; they do not
assert equivalence to generic IFRS metrics.

| Ticker | Metric key | Exact concept(s) | Basis | Exact English taxonomy label | Label-based description |
| --- | --- | --- | --- | --- | --- |
| BNP.PA | `bank_revenues_from_continuing_activities` | `bnpp:RevenuesFromContinuingActivities` | `bank_specific` | “Revenues from continuing activities” | Revenues for continuing activities. |
| BNP.PA | `gross_operating_income` | `bnpp:GrossOperatingIncomeFromContinuingActivities` | `bank_specific` | “Gross operating income from continuing activities” | Gross operating income for continuing activities. |
| MC.PA | `lvmh_operating_result_after_associates` | `LVM:ProfitLossFromOperatingActivitiesAfterShareOfProfitLossOfAssociatesAndJointVentures`<br>`LVM:ProfitLossFromOperatingActivitiesAfterShareOfProfitLossOfAssociatesAndJointVenturesInOperatingActivity` | `ifrs_extension` | “Profit (loss) from operating activities after share of profit (loss) of associates and joint ventures in operating activity” | Profit (loss) from operating activities after share of profit (loss) of associates and joint ventures in operating activity. |
| TTE.PA | `revenue_excluding_excise_tax` | `tot:RevenueFromContractsWithCustomersExcludingExciseTax` | `adjusted` | “Revenue From Contracts With Customers Excluding Excise Tax” | Revenue from contracts with customers excluding excise tax. |

`ifrs_extension` distinguishes LVMH company-extension concepts from standard
IFRS taxonomy concepts while retaining their IFRS-style profit/loss definition.
The two associates-and-joint-ventures concepts have the same English label and
the same FY2025 sample value (17,099,000,000 EUR), but distinct QNames and
locators. They share one metric key under the explicit
`allow_multiple_concepts` exception; both facts and locators remain stored.
Validation flags them if their values differ for the same filing, period,
context, and unit. This shared mapping remains `reviewed: false`.

The LVMH recurring operating-result mapping is `reviewed: true` as requested;
its exact concept is `LVM:ProfitLossFromOperatingActivitiesRecurringIncludingShareOfProfitOfEquityAccountedInvestees`,
with the taxonomy label “Profit (loss) from operating activities, recurring,
including share of profit of equity accounted investees”. This mapping status
does not constitute a manual verification of extracted values.

BNP Paribas' continuing-activities revenues and gross operating income remain
separate bank-specific measures; neither is treated as generic IFRS revenue or
generic IFRS operating profit. TotalEnergies' IFRS revenue (including excise
taxes, described as “sales” in its press release) remains separate from this
extension concept excluding excise taxes.

The Sanofi concepts `ifrs-full:RevenueFromSaleOfGoods` and
`ifrs-full:OtherRevenue` are mapped to separate `net_sales` and
`other_revenue` keys. `ifrs-full:Revenue` was not present in the parsed Sanofi
package, so no computed total revenue mapping is defined.
