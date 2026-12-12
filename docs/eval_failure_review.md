# Phase 4-1 retrieval pilot: failure review

This review covers the full indexed corpus. Gold labels remain unchanged.
The default variant is `hybrid_small` (`k=60`).

## pilot-02

Which two business segments did EssilorLuxottica say were both growing at double-digit rates in Q1 2026?

### Expected gold

- `MKW:117358_20260422#p1#c0` | doc page `1` | language `en`
  Q1 2026 REVENUE Revenue rising 10.8% in Q1 Third consecutive quarter of double-digit growth • Group revenue at Euro 7,127 million in Q1, up 10.8% at constant exchange rates1 and +4.1% at current rates

### Top results

#### bm25

1. `MKW:117358_20260422#p1#c0` | page `1` | language `en` | equivalent: same gold parent chunk
   Q1 2026 REVENUE Revenue rising 10.8% in Q1 Third consecutive quarter of double-digit growth • Group revenue at Euro 7,127 million in Q1, up 10.8% at constant exchange rates1 and +4.1% at current rates
2. `MKW:117358_20260422#p2#c0` | page `2` | language `en`
   Highlights The year began with double-digit growth, with revenue increasing by 10.8% (+4.1% at current exchange rates). Professional Solutions and Direct to Consumer segments contributed equally to th
3. `MKW:117358_20260422#p3#c0` | page `3` | language `en`
   North America North America posted revenue of Euro 3,125 million, up 12.5% compared to the first quarter of 2025 (+1.5% at current exchange rates), with both Professional Solutions and Direct to Consu

#### dense_small

1. `MKW:114264_20260211#p20#c0` | page `20` | language `en`
   o be an important lever. Direct to Consumer The Direct to Consumer segment recorded revenue of €14,891 million, up 10.3% at constant exchange rates1 compared to 2024 (+6.7% at current exchange rates).
2. `MKW:114841_20260728#p3#c0` | page `3` | language `en`
   7,692             7,175            +8.7%            +7.2% In the first semester of the year EssilorLuxottica grew at the pace of 9.7% in revenue at constant exchange rates1, following the solid growth
3. `MKW:118946_20261020#p2#c0` | page `2` | language `en`
   the quarter, delivering double-digit growth. Latin America grew mid-single digit, while North America advanced low-single digit and EMEA was just slightly positive. The traditional business delivered 

#### dense_large

1. `MKW:117358_20260422#p1#c0` | page `1` | language `en` | equivalent: same gold parent chunk
   Q1 2026 REVENUE Revenue rising 10.8% in Q1 Third consecutive quarter of double-digit growth • Group revenue at Euro 7,127 million in Q1, up 10.8% at constant exchange rates1 and +4.1% at current rates
2. `MKW:114264_20260211#p23#c0` | page `23` | language `en`
   Sunglass Hut achieved double-digit comparable-store sales3 growth, driven by the success of AI-glasses. Optegra, consolidated since October 2025, provided an uplift to the fourth quarter. Asia-Pacific
3. `MKW:117358_20260422#p3#c0` | page `3` | language `en`
   at a double-digit pace, despite unfavourable weather conditions, helped by the strong performance of Ray-Ban in both digital and analogue glasses. E-commerce rose high-single digit in the period. EMEA

#### hybrid_small

1. `MKW:118946_20261020#p2#c0` | page `2` | language `en`
   Highlights In the third quarter of the year, the Group’s revenue grew 9.0%, or 7.2% at constant exchange rates1. The top line performance was supported by the steady growth of the traditional business
2. `MKW:117358_20260422#p1#c0` | page `1` | language `en` | equivalent: same gold parent chunk
   Q1 2026 REVENUE Revenue rising 10.8% in Q1 Third consecutive quarter of double-digit growth • Group revenue at Euro 7,127 million in Q1, up 10.8% at constant exchange rates1 and +4.1% at current rates
3. `MKW:114264_20260211#p21#c1` | page `21` | language `en`
   EMEA posted revenue of €2,681 million, up 15.7% at constant exchange rates1 compared to the fourth quarter of 2024 (+13.7% at current exchange rates), propelled by double-digit growth in both the Prof

#### hybrid_large

1. `MKW:117358_20260422#p1#c0` | page `1` | language `en` | equivalent: same gold parent chunk
   Q1 2026 REVENUE Revenue rising 10.8% in Q1 Third consecutive quarter of double-digit growth • Group revenue at Euro 7,127 million in Q1, up 10.8% at constant exchange rates1 and +4.1% at current rates
2. `MKW:117358_20260422#p3#c0` | page `3` | language `en`
   North America North America posted revenue of Euro 3,125 million, up 12.5% compared to the first quarter of 2025 (+1.5% at current exchange rates), with both Professional Solutions and Direct to Consu
3. `MKW:114264_20260211#p23#c0` | page `23` | language `en`
   Sunglass Hut achieved double-digit comparable-store sales3 growth, driven by the success of AI-glasses. Optegra, consolidated since October 2025, provided an uplift to the fourth quarter. Asia-Pacific

Equivalent-gold column: bm25:MKW:117358_20260422#p1#c0 (same gold parent chunk), dense_large:MKW:117358_20260422#p1#c0 (same gold parent chunk), hybrid_small:MKW:117358_20260422#p1#c0 (same gold parent chunk), hybrid_large:MKW:117358_20260422#p1#c0 (same gold parent chunk)

Verdict (fill in): label wrong | other passage also valid | system failure | unclear


## pilot-03

Quel chiffre d'affaires le groupe a-t-il réalisé au T1 2026, et quelle croissance l'Amérique du Nord a-t-elle enregistrée?

### Expected gold

- `MKW:117358_20260422#p1#c0` | doc page `1` | language `en`
  Q1 2026 REVENUE Revenue rising 10.8% in Q1 Third consecutive quarter of double-digit growth • Group revenue at Euro 7,127 million in Q1, up 10.8% at constant exchange rates1 and +4.1% at current rates

### Top results

#### bm25

1. `MKW:137358_20260422#p3#c0` | page `3` | language `fr`
   Chiffre d'affaires du Groupe par zone géographique À taux de change À taux de change  En millions d’euros                              T1 2026       T1 2025       constants 1         courants  Amériqu
2. `MKW:137358_20260422#p2#c0` | page `2` | language `fr`
   t to Consumer Le segment Direct to Consumer a enregistré un chiffre d'affaires de 3 764 millions d'euros, en hausse de +10,7 % par rapport au premier trimestre 2025 (+4,2 % à taux de change courants).
3. `MKW:137358_20260422#p1#c0` | page `1` | language `fr`
   CHIFFRE D’AFFAIRES T1 2026 Chiffre d'affaires en hausse de +10,8 % au premier trimestre Troisième trimestre consécutif de croissance à deux chiffres •  Chiffre d'affaires du Groupe à 7 127 millions d'

#### dense_small

1. `MKW:137358_20260422#p3#c0` | page `3` | language `fr`
   Chiffre d'affaires du Groupe par zone géographique À taux de change À taux de change  En millions d’euros                              T1 2026       T1 2025       constants 1         courants  Amériqu
2. `MKW:137358_20260422#p2#c0` | page `2` | language `fr`
   Faits marquants L'année a débuté avec une croissance à deux chiffres, le chiffre d'affaires affichant une hausse de +10,8 % (+4,1 % à taux de change courants). Les segments Professional Solutions et D
3. `MKW:138946_20261020#p3#c0` | page `3` | language `fr`
   Chiffre d'affaires du troisième trimestre par zone géographique À taux de change  À taux de change  En millions d’euros                                      T3 2026          T3 2025         constants 

#### dense_large

1. `MKW:114841_20260728#p17#c0` | page `17` | language `en`
   Q2 2026       Q2 2025   exchange rates1   exchange rates North America                                                    3,249             3,104               7.2 %               4.7 % EMEA          
2. `152:639895_20260729#p13#c0` | page `13` | language `fr`
   Pacifique La région Asie-Pacifique a enregistré un chiffre d’affaires de 1 853 millions d’euros, en hausse de +13,4 % à taux de change constants¹ par rapport à 2025 (+8,9 % à taux de change courants).
3. `MKW:134841_20260728#p19#c0` | page `19` | language `fr`
   Pacifique La région Asie-Pacifique a enregistré un chiffre d’affaires de 1 853 millions d’euros, en hausse de +13,4 % à taux de change constants¹ par rapport à 2025 (+8,9 % à taux de change courants).

#### hybrid_small

1. `MKW:137358_20260422#p3#c0` | page `3` | language `fr`
   Chiffre d'affaires du Groupe par zone géographique À taux de change À taux de change  En millions d’euros                              T1 2026       T1 2025       constants 1         courants  Amériqu
2. `MKW:137358_20260422#p2#c0` | page `2` | language `fr`
   t to Consumer Le segment Direct to Consumer a enregistré un chiffre d'affaires de 3 764 millions d'euros, en hausse de +10,7 % par rapport au premier trimestre 2025 (+4,2 % à taux de change courants).
3. `152:639895_20260729#p42#c0` | page `42` | language `fr`
   (463) RÉSULTAT NET                                                                                   1 453 Acquisitions des immobilisations incorporelles et corporelles                330           23

#### hybrid_large

1. `MKW:114841_20260728#p17#c0` | page `17` | language `en`
   Q2 2026       Q2 2025   exchange rates1   exchange rates North America                                                    3,249             3,104               7.2 %               4.7 % EMEA          
2. `MKW:137358_20260422#p3#c0` | page `3` | language `fr`
   Chiffre d'affaires du Groupe par zone géographique À taux de change À taux de change  En millions d’euros                              T1 2026       T1 2025       constants 1         courants  Amériqu
3. `152:639895_20260729#p13#c0` | page `13` | language `fr`
   Pacifique La région Asie-Pacifique a enregistré un chiffre d’affaires de 1 853 millions d’euros, en hausse de +13,4 % à taux de change constants¹ par rapport à 2025 (+8,9 % à taux de change courants).

Equivalent-gold column: none

Verdict (fill in): label wrong | other passage also valid | system failure | unclear


## pilot-06

Pourquoi le communiqué de Bouygues précise-t-il que les résultats du premier trimestre ne sont pas représentatifs de ceux du semestre et de l'année?

### Expected gold

- `MKW:130357_20260507#p1#c0` | doc page `1` | language `fr`
  Paris, le 7 mai 2026 COMMUNIQUÉ DE PRESSE Solidité des résultats du Groupe au 1er trimestre 2026, perspectives annuelles confirmées Bouriaud Réfection de l’étanchéité du pont Alexandre-III à Paris – C

### Top results

#### bm25

1. `MKW:130357_20260507#p1#c0` | page `1` | language `fr` | equivalent: same gold parent chunk
   Paris, le 7 mai 2026 COMMUNIQUÉ DE PRESSE Solidité des résultats du Groupe au 1er trimestre 2026, perspectives annuelles confirmées Bouriaud Réfection de l’étanchéité du pont Alexandre-III à Paris – C
2. `134:640445_20260731#p69#c0` | page `69` | language `fr`
   Note 14     Différends et litiges Les sociétés du groupe Bouygues sont engagées dans diverses procédures et réclamations dans le cours normal de leurs activités. Les risques ont été évalués sur la bas
3. `134:640445_20260731#p17#c0` | page `17` | language `fr`
   Le chiffre d’affaires de Colas s’élève à 6,6 milliards d’euros, en baisse de 4% sur un an (-2% à périmètre et change constants). Il intègre des effets de change négatifs d’environ 90 millions d’euros.

#### dense_small

1. `MKW:130357_20260507#p2#c0` | page `2` | language `fr`
   Le conseil d’administration de Bouygues s’est réuni le 6 mai 2026 sous la présidence de Martin Bouygues et a arrêté les comptes du premier trimestre 2026. CHIFFRES-CLÉS (millions d’euros)             
2. `MKW:130357_20260507#p11#c0` | page `11` | language `fr`
   Les comptes ont fait l’objet d’un examen limité des commissaires aux comptes et le rapport correspondant a été émis.                Retrouvez l’intégralité des comptes et annexes sur le site www.bouyg
3. `MKW:136769_20260226#p13#c0` | page `13` | language `fr`
   Les comptes ont été audités et un rapport avec une certification sans réserve a été émis par les commissaires aux                                                  comptes.                Retrouvez l’i

#### dense_large

1. `MKW:130357_20260507#p1#c0` | page `1` | language `fr` | equivalent: same gold parent chunk
   Comme chaque année, les résultats du Groupe au premier trimestre ne sont pas représentatifs de ceux du premier semestre et de l’année, du fait principalement de la saisonnalité des activités de Colas.
2. `MKW:130357_20260507#p2#c0` | page `2` | language `fr`
   Le conseil d’administration de Bouygues s’est réuni le 6 mai 2026 sous la présidence de Martin Bouygues et a arrêté les comptes du premier trimestre 2026. CHIFFRES-CLÉS (millions d’euros)             
3. `134:640445_20260731#p66#c0` | page `66` | language `uncertain`
   1            (3)            1         (72) EBITDA APRÈS LOYER 2ᵉᵐᵉ TRIMESTRE 2026                      224           99            (1)        268        539        112            (10)      1 231 Bouyg

#### hybrid_small

1. `MKW:130357_20260507#p2#c0` | page `2` | language `fr`
   soit une progression       de 8 millions d’euros sur un an. Cette amélioration est portée principalement par Equans. Comme         attendu, les ROCA de TF1 et Bouygues Telecom sont en repli sur un an.
2. `MKW:130357_20260507#p1#c0` | page `1` | language `fr` | equivalent: same gold parent chunk
   Paris, le 7 mai 2026 COMMUNIQUÉ DE PRESSE Solidité des résultats du Groupe au 1er trimestre 2026, perspectives annuelles confirmées Bouriaud Réfection de l’étanchéité du pont Alexandre-III à Paris – C
3. `MKW:130357_20260507#p6#c0` | page `6` | language `fr`
   •   Le chiffre d’affaires de Bouygues Construction atteint 2,6 milliards d’euros, en augmentation de 2% sur       un an (+5% à périmètre et change constants). Il intègre des effets de change négatifs 

#### hybrid_large

1. `MKW:130357_20260507#p1#c0` | page `1` | language `fr` | equivalent: same gold parent chunk
   Paris, le 7 mai 2026 COMMUNIQUÉ DE PRESSE Solidité des résultats du Groupe au 1er trimestre 2026, perspectives annuelles confirmées Bouriaud Réfection de l’étanchéité du pont Alexandre-III à Paris – C
2. `MKW:130357_20260507#p2#c0` | page `2` | language `fr`
   soit une progression       de 8 millions d’euros sur un an. Cette amélioration est portée principalement par Equans. Comme         attendu, les ROCA de TF1 et Bouygues Telecom sont en repli sur un an.
3. `134:640445_20260731#p69#c0` | page `69` | language `fr`
   Note 14     Différends et litiges Les sociétés du groupe Bouygues sont engagées dans diverses procédures et réclamations dans le cours normal de leurs activités. Les risques ont été évalués sur la bas

Equivalent-gold column: bm25:MKW:130357_20260507#p1#c0 (same gold parent chunk), dense_large:MKW:130357_20260507#p1#c0 (same gold parent chunk), hybrid_small:MKW:130357_20260507#p1#c0 (same gold parent chunk), hybrid_large:MKW:130357_20260507#p1#c0 (same gold parent chunk)

Verdict (fill in): label wrong | other passage also valid | system failure | unclear


## pilot-09

What sales did Thales report for FY2025, and how did they change year over year?

### Expected gold

- `ECO:081122_20260303#p1#c0` | doc page `1` | language `en`
  PRESS RELEASE                                                                     March 3, 2026 - 7:00am CET                                                                             Meudon Thales r

### Top results

#### bm25

1. `ECO:082682_20260723#p12#c0` | page `12` | language `en`
   PRESS RELEASE                                                                                                              July 23, 2026                                                                
2. `ECO:081122_20260303#p16#c0` | page `16` | language `en`
   PRESS RELEASE                                                                     March 3, 2026 - 7:00am CET                                                                             Meudon Appendic
3. `ECO:081122_20260303#p7#c0` | page `7` | language `en`
   in air traffic benefited aftermarket services. In addition, the Space business also recorded growth in organic sales, driven in particular by the OEN (Observation, Exploration and Navigation) segment.

#### dense_small

1. `ECO:081122_20260303#p1#c0` | page `1` | language `en` | equivalent: same gold parent chunk
   PRESS RELEASE                                                                     March 3, 2026 - 7:00am CET                                                                             Meudon Thales r
2. `ECO:081122_20260303#p7#c0` | page `7` | language `en`
   mature markets11                              17,429         16,303         +6.9%         +7.8% Of which emerging markets11                             4,707          4,273        +10.2%        +12.9%
3. `ECO:082682_20260723#p1#c0` | page `1` | language `uncertain`
   Conversion rate into free operating cash flow between 100% and 110% Thales’ Board of Directors (Euronext Paris: HO) met on July 22, 2026 to review the financial statements for the first half of 20267.

#### dense_large

1. `ECO:081122_20260303#p2#c0` | page `2` | language `en`
   7% Net cash (debt) at end of period6                                (1,618)        (3,044)       +1,425 Dividend per share7                                              3.90          3.70        +0.20
2. `ECO:081122_20260303#p1#c0` | page `1` | language `en` | equivalent: same gold parent chunk
   PRESS RELEASE                                                                     March 3, 2026 - 7:00am CET                                                                             Meudon Thales r
3. `ECO:083519_20261022#p2#c0` | page `2` | language `fr`
   grâce à un positionnement unique sur ses marchés et à des perspectives favorables. »                                                     Patrice Caine, Président-directeur général Prises de commandes 

#### hybrid_small

1. `ECO:081122_20260303#p7#c0` | page `7` | language `en`
   in air traffic benefited aftermarket services. In addition, the Space business also recorded growth in organic sales, driven in particular by the OEN (Observation, Exploration and Navigation) segment.
2. `ECO:082685_20260723#p17#c0` | page `17` | language `en`
   Outlook for the current year The performance in the first half of the year confirms the path of sustainable and profitable growth on which Thales  is firmly positioned. Thanks to favourable commercial
3. `ECO:082682_20260723#p10#c0` | page `10` | language `en`
   PRESS RELEASE                                                                                                              July 23, 2026                                                                

#### hybrid_large

1. `ECO:081122_20260303#p2#c0` | page `2` | language `en`
   7% Net cash (debt) at end of period6                                (1,618)        (3,044)       +1,425 Dividend per share7                                              3.90          3.70        +0.20
2. `ECO:082682_20260723#p12#c0` | page `12` | language `en`
   PRESS RELEASE                                                                                                              July 23, 2026                                                                
3. `ECO:081122_20260303#p1#c0` | page `1` | language `en` | equivalent: same gold parent chunk
   PRESS RELEASE                                                                     March 3, 2026 - 7:00am CET                                                                             Meudon Thales r

Equivalent-gold column: dense_small:ECO:081122_20260303#p1#c0 (same gold parent chunk), dense_large:ECO:081122_20260303#p1#c0 (same gold parent chunk), hybrid_large:ECO:081122_20260303#p1#c0 (same gold parent chunk)

Verdict (fill in): label wrong | other passage also valid | system failure | unclear


## pilot-10

What adjusted net income, Group share, and net income from continuing operations, Group share, did Thales report for 2025?

### Expected gold

- `ECO:081122_20260303#p1#c0` | doc page `1` | language `en`
  PRESS RELEASE                                                                     March 3, 2026 - 7:00am CET                                                                             Meudon Thales r

### Top results

#### bm25

1. `ECO:081122_20260303#p19#c0` | page `19` | language `en`
   Effective income tax rate*                            22.8%   —    —    —    —        20.4%  Net income from continuing operations                 932     482     399        (3)       2         1,812 
2. `ECO:081122_20260303#p18#c0` | page `18` | language `en`
   —    —           (28) Finance costs on pensions and other long-term                                                              (44)    —    —    —      (12)    —           (56)  employee benefits In
3. `ECO:081122_20260303#p1#c0` | page `1` | language `en` | equivalent: same gold parent chunk
   PRESS RELEASE                                                                     March 3, 2026 - 7:00am CET                                                                             Meudon Thales r

#### dense_small

1. `ECO:081122_20260303#p10#c0` | page `10` | language `en`
   PRESS RELEASE                                                                     March 3, 2026 - 7:00am CET                                                                             Meudon Adjusted
2. `ECO:082685_20260723#p4#c0` | page `4` | language `en`
   he Group reported an Adjusted EBIT of €1,372 million for the first half of 2026, compared with €1,248 million in the first half of 2025, up +9.9% (+11.4% on an organic basis). The Adjusted EBIT margin
3. `ECO:081122_20260303#p2#c0` | page `2` | language `en`
   t of this contribution on Naval Group, of which Thales’ share amounted to €8 million (recognized under Adjusted EBIT). Excluding this impact of €75 million, Adjusted net income, Group share was up 9%.

#### dense_large

1. `ECO:081122_20260303#p2#c0` | page `2` | language `en`
   t of this contribution on Naval Group, of which Thales’ share amounted to €8 million (recognized under Adjusted EBIT). Excluding this impact of €75 million, Adjusted net income, Group share was up 9%.
2. `ECO:081122_20260303#p1#c0` | page `1` | language `en` | equivalent: same gold parent chunk
   PRESS RELEASE                                                                     March 3, 2026 - 7:00am CET                                                                             Meudon Thales r
3. `ECO:082685_20260723#p9#c0` | page `9` | language `en`
   77 Average number of shares (thousands)               205,818    —    —    —    —    —      205,818 Net income, Group share per share (in €)                 3,22    —    —    —    —    —          4,26

#### hybrid_small

1. `ECO:081122_20260303#p10#c0` | page `10` | language `en`
   PRESS RELEASE                                                                     March 3, 2026 - 7:00am CET                                                                             Meudon Adjusted
2. `ECO:081122_20260303#p2#c0` | page `2` | language `en`
   PRESS RELEASE                                                                     March 3, 2026 - 7:00am CET                                                                             Meudon Key figu
3. `ECO:082685_20260723#p6#c0` | page `6` | language `en`
   Presentation of financial information Accounting policies Thales’ condensed interim consolidated financial statements for the six months ended 30 June 2026 have been prepared in accordance with the pr

#### hybrid_large

1. `ECO:081122_20260303#p1#c0` | page `1` | language `en` | equivalent: same gold parent chunk
   PRESS RELEASE                                                                     March 3, 2026 - 7:00am CET                                                                             Meudon Thales r
2. `ECO:081122_20260303#p2#c0` | page `2` | language `en`
   PRESS RELEASE                                                                     March 3, 2026 - 7:00am CET                                                                             Meudon Key figu
3. `ECO:082685_20260723#p9#c0` | page `9` | language `en`
   Adjusted income statement, EBIT and adjusted net income – H1 2025 Consolidated                                              Adjusted                                                                    

Equivalent-gold column: bm25:ECO:081122_20260303#p1#c0 (same gold parent chunk), dense_large:ECO:081122_20260303#p1#c0 (same gold parent chunk), hybrid_large:ECO:081122_20260303#p1#c0 (same gold parent chunk)

Verdict (fill in): label wrong | other passage also valid | system failure | unclear


## pilot-11

What dividend per share did Thales's board propose?

### Expected gold

- `ECO:081122_20260303#p3#c0` | doc page `3` | language `en`
  PRESS RELEASE                                                                     March 3, 2026 - 7:00am CET                                                                             Meudon In this 

### Top results

#### bm25

1. `ECO:081122_20260303#p13#c0` | page `13` | language `en`
   PRESS RELEASE                                                                     March 3, 2026 - 7:00am CET                                                                             Meudon Proposed
2. `ECO:081122_20260303#p3#c0` | page `3` | language `en` | equivalent: same gold parent chunk
   PRESS RELEASE                                                                     March 3, 2026 - 7:00am CET                                                                             Meudon In this 
3. `ECO:082685_20260723#p40#c0` | page `40` | language `en`
   35       464,490 c) Parent Company dividend distribution For the years 2024 and 2025, dividends per share amounted respectively to €3.70 and €3.90. Dividends paid in 2025 and 2026 are described below:

#### dense_small

1. `ECO:081122_20260303#p13#c0` | page `13` | language `en`
   PRESS RELEASE                                                                     March 3, 2026 - 7:00am CET                                                                             Meudon Proposed
2. `ECO:081122_20260303#p3#c0` | page `3` | language `en` | equivalent: same gold parent chunk
   PRESS RELEASE                                                                     March 3, 2026 - 7:00am CET                                                                             Meudon In this 
3. `ECO:081123_20260303#p13#c0` | page `13` | language `uncertain`
   COMMUNIQUÉ DE PRESSE                                                                                     3 mars 2026, à 7h00                                                                            

#### dense_large

1. `ECO:081122_20260303#p3#c0` | page `3` | language `en` | equivalent: same gold parent chunk
   PRESS RELEASE                                                                     March 3, 2026 - 7:00am CET                                                                             Meudon In this 
2. `ECO:081122_20260303#p2#c0` | page `2` | language `en`
   7% Net cash (debt) at end of period6                                (1,618)        (3,044)       +1,425 Dividend per share7                                              3.90          3.70        +0.20
3. `ECO:082685_20260723#p9#c0` | page `9` | language `en`
   77 Average number of shares (thousands)               205,818    —    —    —    —    —      205,818 Net income, Group share per share (in €)                 3,22    —    —    —    —    —          4,26

#### hybrid_small

1. `ECO:081122_20260303#p13#c0` | page `13` | language `en`
   PRESS RELEASE                                                                     March 3, 2026 - 7:00am CET                                                                             Meudon Proposed
2. `ECO:081122_20260303#p3#c0` | page `3` | language `en` | equivalent: same gold parent chunk
   PRESS RELEASE                                                                     March 3, 2026 - 7:00am CET                                                                             Meudon In this 
3. `ECO:082685_20260723#p40#c0` | page `40` | language `en`
   35       464,490 c) Parent Company dividend distribution For the years 2024 and 2025, dividends per share amounted respectively to €3.70 and €3.90. Dividends paid in 2025 and 2026 are described below:

#### hybrid_large

1. `ECO:081122_20260303#p3#c0` | page `3` | language `en` | equivalent: same gold parent chunk
   PRESS RELEASE                                                                     March 3, 2026 - 7:00am CET                                                                             Meudon In this 
2. `ECO:081122_20260303#p2#c0` | page `2` | language `en`
   PRESS RELEASE                                                                     March 3, 2026 - 7:00am CET                                                                             Meudon Key figu
3. `ECO:081122_20260303#p1#c0` | page `1` | language `en`
   PRESS RELEASE                                                                     March 3, 2026 - 7:00am CET                                                                             Meudon Thales r

Equivalent-gold column: bm25:ECO:081122_20260303#p3#c0 (same gold parent chunk), dense_small:ECO:081122_20260303#p3#c0 (same gold parent chunk), dense_large:ECO:081122_20260303#p3#c0 (same gold parent chunk), hybrid_small:ECO:081122_20260303#p3#c0 (same gold parent chunk), hybrid_large:ECO:081122_20260303#p3#c0 (same gold parent chunk)

Verdict (fill in): label wrong | other passage also valid | system failure | unclear


## pilot-12

What FY2025 sales did Thales report, and what dividend per share did the board later propose?

### Expected gold

- `ECO:081122_20260303#p1#c0` | doc page `1` | language `en`
  PRESS RELEASE                                                                     March 3, 2026 - 7:00am CET                                                                             Meudon Thales r
- `ECO:081122_20260303#p3#c0` | doc page `3` | language `en`
  PRESS RELEASE                                                                     March 3, 2026 - 7:00am CET                                                                             Meudon In this 

### Top results

#### bm25

1. `ECO:081122_20260303#p13#c0` | page `13` | language `en`
   PRESS RELEASE                                                                     March 3, 2026 - 7:00am CET                                                                             Meudon Proposed
2. `ECO:081122_20260303#p3#c0` | page `3` | language `en` | equivalent: same gold parent chunk
   PRESS RELEASE                                                                     March 3, 2026 - 7:00am CET                                                                             Meudon In this 
3. `ECO:082685_20260723#p40#c0` | page `40` | language `en`
   35       464,490 c) Parent Company dividend distribution For the years 2024 and 2025, dividends per share amounted respectively to €3.70 and €3.90. Dividends paid in 2025 and 2026 are described below:

#### dense_small

1. `ECO:081122_20260303#p13#c0` | page `13` | language `en`
   PRESS RELEASE                                                                     March 3, 2026 - 7:00am CET                                                                             Meudon Proposed
2. `ECO:081122_20260303#p3#c0` | page `3` | language `en` | equivalent: same gold parent chunk
   PRESS RELEASE                                                                     March 3, 2026 - 7:00am CET                                                                             Meudon In this 
3. `ECO:081122_20260303#p1#c0` | page `1` | language `en` | equivalent: same gold parent chunk
   PRESS RELEASE                                                                     March 3, 2026 - 7:00am CET                                                                             Meudon Thales r

#### dense_large

1. `ECO:081122_20260303#p2#c0` | page `2` | language `en`
   7% Net cash (debt) at end of period6                                (1,618)        (3,044)       +1,425 Dividend per share7                                              3.90          3.70        +0.20
2. `ECO:081122_20260303#p3#c0` | page `3` | language `en` | equivalent: same gold parent chunk
   PRESS RELEASE                                                                     March 3, 2026 - 7:00am CET                                                                             Meudon In this 
3. `ECO:081122_20260303#p1#c0` | page `1` | language `en` | equivalent: same gold parent chunk
   PRESS RELEASE                                                                     March 3, 2026 - 7:00am CET                                                                             Meudon Thales r

#### hybrid_small

1. `ECO:081122_20260303#p13#c0` | page `13` | language `en`
   PRESS RELEASE                                                                     March 3, 2026 - 7:00am CET                                                                             Meudon Proposed
2. `ECO:081122_20260303#p3#c0` | page `3` | language `en` | equivalent: same gold parent chunk
   PRESS RELEASE                                                                     March 3, 2026 - 7:00am CET                                                                             Meudon In this 
3. `ECO:082685_20260723#p40#c0` | page `40` | language `en`
   35       464,490 c) Parent Company dividend distribution For the years 2024 and 2025, dividends per share amounted respectively to €3.70 and €3.90. Dividends paid in 2025 and 2026 are described below:

#### hybrid_large

1. `ECO:081122_20260303#p3#c0` | page `3` | language `en` | equivalent: same gold parent chunk
   PRESS RELEASE                                                                     March 3, 2026 - 7:00am CET                                                                             Meudon In this 
2. `ECO:081122_20260303#p2#c0` | page `2` | language `en`
   PRESS RELEASE                                                                     March 3, 2026 - 7:00am CET                                                                             Meudon Key figu
3. `ECO:081122_20260303#p1#c0` | page `1` | language `en` | equivalent: same gold parent chunk
   PRESS RELEASE                                                                     March 3, 2026 - 7:00am CET                                                                             Meudon Thales r

Equivalent-gold column: bm25:ECO:081122_20260303#p3#c0 (same gold parent chunk), dense_small:ECO:081122_20260303#p3#c0 (same gold parent chunk), dense_small:ECO:081122_20260303#p1#c0 (same gold parent chunk), dense_large:ECO:081122_20260303#p3#c0 (same gold parent chunk), dense_large:ECO:081122_20260303#p1#c0 (same gold parent chunk), hybrid_small:ECO:081122_20260303#p3#c0 (same gold parent chunk), hybrid_large:ECO:081122_20260303#p3#c0 (same gold parent chunk), hybrid_large:ECO:081122_20260303#p1#c0 (same gold parent chunk)

Verdict (fill in): label wrong | other passage also valid | system failure | unclear


## pilot-13

Quelle était la valeur de l'order intake 2025 de Thales et comment se comparait-elle à 2024?

### Expected gold

- `ECO:081122_20260303#p2#c0` | doc page `2` | language `en`
  t of this contribution on Naval Group, of which Thales’ share amounted to €8 million (recognized under Adjusted EBIT). Excluding this impact of €75 million, Adjusted net income, Group share was up 9%.

### Top results

#### bm25

1. `ECO:081123_20260303#p9#c0` | page `9` | language `fr`
   contre 1 432 M€ en 2024 soit une croissance de +14,1 % à périmètre et change constants tirée par la dynamique de chiffre d’affaires. La marge de ce secteur est stable à 13,2 %, contre 13,1 % en 2024. 
2. `ECO:081122_20260303#p6#c0` | page `6` | language `en`
   PRESS RELEASE                                                                     March 3, 2026 - 7:00am CET                                                                             Meudon which sa
3. `ECO:081123_20260303#p16#c0` | page `16` | language `fr`
   COMMUNIQUÉ DE PRESSE                                                                                     3 mars 2026, à 7h00                                                                            

#### dense_small

1. `ECO:083519_20261022#p2#c1` | page `2` | language `uncertain`
   A 11 552 M€, les prises de commandes d’un montant unitaire inférieur à 100 M€ sont en croissance de +1 % par rapport aux neufs premiers mois de 2025. Les prises de commandes d’une valeur unitaire infé
2. `ECO:081122_20260303#p4#c0` | page `4` | language `en`
   constant scope and exchange rates. The book-to-bill ratio stood at 1.14 in 2025 (1.23 in 2024), and 1.17 excluding the Cyber & Digital business, where order intake is structurally very close to sales.
3. `ECO:082683_20260723#p3#c0` | page `3` | language `fr`
   s matures9                                9 264          7 031         +32 %         +33 % Dont marchés émergents9                              3 207          3 321             (3) %             (2) %

#### dense_large

1. `ECO:081122_20260303#p2#c0` | page `2` | language `en` | equivalent: same gold parent chunk
   7% Net cash (debt) at end of period6                                (1,618)        (3,044)       +1,425 Dividend per share7                                              3.90          3.70        +0.20
2. `ECO:081122_20260303#p1#c0` | page `1` | language `en`
   PRESS RELEASE                                                                     March 3, 2026 - 7:00am CET                                                                             Meudon Thales r
3. `ECO:083519_20261022#p2#c0` | page `2` | language `fr`
   grâce à un positionnement unique sur ses marchés et à des perspectives favorables. »                                                     Patrice Caine, Président-directeur général Prises de commandes 

#### hybrid_small

1. `ECO:081122_20260303#p5#c1` | page `5` | language `en`
   Order intake in emerging markets amounted to €5,774 million, down (6)% at constant scope and exchange rates. This change is mainly explained by a high comparison basis linked to the booking in 2024 of
2. `ECO:081123_20260303#p9#c0` | page `9` | language `fr`
   contre 1 432 M€ en 2024 soit une croissance de +14,1 % à périmètre et change constants tirée par la dynamique de chiffre d’affaires. La marge de ce secteur est stable à 13,2 %, contre 13,1 % en 2024. 
3. `ECO:083519_20261022#p2#c1` | page `2` | language `uncertain`
   A 11 552 M€, les prises de commandes d’un montant unitaire inférieur à 100 M€ sont en croissance de +1 % par rapport aux neufs premiers mois de 2025. Les prises de commandes d’une valeur unitaire infé

#### hybrid_large

1. `ECO:081122_20260303#p2#c0` | page `2` | language `en` | equivalent: same gold parent chunk
   7% Net cash (debt) at end of period6                                (1,618)        (3,044)       +1,425 Dividend per share7                                              3.90          3.70        +0.20
2. `ECO:081123_20260303#p9#c0` | page `9` | language `fr`
   contre 1 432 M€ en 2024 soit une croissance de +14,1 % à périmètre et change constants tirée par la dynamique de chiffre d’affaires. La marge de ce secteur est stable à 13,2 %, contre 13,1 % en 2024. 
3. `ECO:081122_20260303#p1#c0` | page `1` | language `en`
   PRESS RELEASE                                                                     March 3, 2026 - 7:00am CET                                                                             Meudon Thales r

Equivalent-gold column: dense_large:ECO:081122_20260303#p2#c0 (same gold parent chunk), hybrid_large:ECO:081122_20260303#p2#c0 (same gold parent chunk)

Verdict (fill in): label wrong | other passage also valid | system failure | unclear


## pilot-14

What were Hermès' first-half 2026 revenue and recurring operating income?

### Expected gold

- `MKW:114872_20260729#p5#c0` | doc page `5` | language `en`
  KEY FIGURES KEY CONSOLIDATED DATA IN THE FIRST HALF OF 2026 KEY FIGURES KEY CONSOLIDATED DATA IN THE FIRST HALF OF 2026 In millions of euros                                                            

### Top results

#### bm25

1. `MKW:114870_20260729#p9#c0` | page `9` | language `en`
   H1 2026 Results APPENDIX – EXTRACT FROM FIRST HALF CONSOLIDATED ACCOUNTS CONSOLIDATED INCOME STATEMENT In millions of euros                                           H1 2026      H1 2025 Revenue      
2. `MKW:114872_20260729#p9#c0` | page `9` | language `en`
   21.36               21.43 Diluted earnings per share (in euros)                                                                 21.32               21.39 In the first half of 2026, the Group’s consoli
3. `MKW:114872_20260729#p5#c0` | page `5` | language `en` | equivalent: same gold parent chunk
   KEY FIGURES KEY CONSOLIDATED DATA IN THE FIRST HALF OF 2026 KEY FIGURES KEY CONSOLIDATED DATA IN THE FIRST HALF OF 2026 In millions of euros                                                            

#### dense_small

1. `MKW:114319_20260212#p1#c0` | page `1` | language `en`
   Revenue exceeded the €16 billion threshold                  and operating income up 7% Paris, 12 February 2026 The group’s consolidated revenue amounted to €16 billion in 2025, up 9% at constant excha
2. `MKW:115825_20260415#p3#c0` | page `3` | language `en`
   ension of the group’s artisanal model has been recognised in its MSCI rating, with a substantial improvement (AA vs. A). These results reflect the commitments and values of the house. Other highlights
3. `MKW:114870_20260729#p3#c0` | page `3` | language `en`
   H1 2026 Results continues with the extension of the watchmaking facility in Le Noirmont (Switzerland), scheduled for     completion by 2028. •  The Other Hermès sectors (+5%), which include Jewellery 

#### dense_large

1. `MKW:114872_20260729#p5#c0` | page `5` | language `en` | equivalent: same gold parent chunk
   KEY FIGURES KEY CONSOLIDATED DATA IN THE FIRST HALF OF 2026 KEY FIGURES KEY CONSOLIDATED DATA IN THE FIRST HALF OF 2026 In millions of euros                                                            
2. `MKW:111198_20260319#p1#c0` | page `1` | language `uncertain`
   Paris, 19 March 2026 AVAILABILITY OF THE 2025 UNIVERSAL REGISTRATION DOCUMENT              INCLUDING THE ANNUAL FINANCIAL REPORT Hermès International filed its 2025 Universal Registration Document wit
3. `MKW:134872_20260729#p13#c0` | page `13` | language `fr`
   3              3 351              3 327 Résultat financier                                                                  8.1                 90                148 Résultat avant impôt              

#### hybrid_small

1. `MKW:114870_20260729#p1#c0` | page `1` | language `en`
   Half-year information report as at the end of June 2026 Solid sales momentum and excellent results in the first half                          Revenue amounted to €8.2 billion      (+6% in the first qu
2. `MKW:114872_20260729#p7#c0` | page `7` | language `en`
   HALF‑YEAR BUSINESS REPORT HALF‑YEAR HIGHLIGHTS HALF‑YEAR BUSINESS REPORT 2.1   HALF‑YEAR HIGHLIGHTS The group’s consolidated revenue in the first half of 2026 amounted to     In the second quarter, sa
3. `MKW:114319_20260212#p1#c0` | page `1` | language `en`
   Revenue exceeded the €16 billion threshold                  and operating income up 7% Paris, 12 February 2026 The group’s consolidated revenue amounted to €16 billion in 2025, up 9% at constant excha

#### hybrid_large

1. `MKW:114872_20260729#p5#c0` | page `5` | language `en` | equivalent: same gold parent chunk
   KEY FIGURES KEY CONSOLIDATED DATA IN THE FIRST HALF OF 2026 KEY FIGURES KEY CONSOLIDATED DATA IN THE FIRST HALF OF 2026 In millions of euros                                                            
2. `MKW:114870_20260729#p9#c0` | page `9` | language `en`
   H1 2026 Results APPENDIX – EXTRACT FROM FIRST HALF CONSOLIDATED ACCOUNTS CONSOLIDATED INCOME STATEMENT In millions of euros                                           H1 2026      H1 2025 Revenue      
3. `MKW:111198_20260319#p1#c0` | page `1` | language `uncertain`
   Paris, 19 March 2026 AVAILABILITY OF THE 2025 UNIVERSAL REGISTRATION DOCUMENT              INCLUDING THE ANNUAL FINANCIAL REPORT Hermès International filed its 2025 Universal Registration Document wit

Equivalent-gold column: bm25:MKW:114872_20260729#p5#c0 (same gold parent chunk), dense_large:MKW:114872_20260729#p5#c0 (same gold parent chunk), hybrid_large:MKW:114872_20260729#p5#c0 (same gold parent chunk)

Verdict (fill in): label wrong | other passage also valid | system failure | unclear


## pilot-15

What percentage of Hermès' revenue was recurring operating income in H1 2026?

### Expected gold

- `MKW:114872_20260729#p5#c0` | doc page `5` | language `en`
  KEY FIGURES KEY CONSOLIDATED DATA IN THE FIRST HALF OF 2026 KEY FIGURES KEY CONSOLIDATED DATA IN THE FIRST HALF OF 2026 In millions of euros                                                            

### Top results

#### bm25

1. `MKW:114870_20260729#p9#c0` | page `9` | language `en`
   H1 2026 Results APPENDIX – EXTRACT FROM FIRST HALF CONSOLIDATED ACCOUNTS CONSOLIDATED INCOME STATEMENT In millions of euros                                           H1 2026      H1 2025 Revenue      
2. `MKW:114872_20260729#p9#c0` | page `9` | language `en`
   HALF‑YEAR BUSINESS REPORT COMMENTS ON THE CONDENSED CONSOLIDATED HALF‑YEAR FINANCIAL STATEMENTS 2.3   COMMENTS ON THE CONDENSED CONSOLIDATED HALF‑YEAR       FINANCIAL STATEMENTS 2.3.1   INCOME STATEME
3. `MKW:114872_20260729#p13#c0` | page `13` | language `en`
   CONDENSED INTERIM CONSOLIDATED FINANCIAL STATEMENTS AT 30 JUNE 2026 CONSOLIDATED INCOME STATEMENT CONDENSED INTERIM CONSOLIDATED     FINANCIAL STATEMENTS AT 30 JUNE 2026 3.1   CONSOLIDATED INCOME STAT

#### dense_small

1. `MKW:114319_20260212#p1#c0` | page `1` | language `en`
   Revenue exceeded the €16 billion threshold                  and operating income up 7% Paris, 12 February 2026 The group’s consolidated revenue amounted to €16 billion in 2025, up 9% at constant excha
2. `MKW:119207_20261022#p3#c0` | page `3` | language `en`
   Q3 2026 Revenue A sustainable and responsible model True to its sustainable artisanal model, Hermès integrates the management of its environmental impact into a long-term approach. As part of its comm
3. `MKW:114870_20260729#p3#c0` | page `3` | language `en`
   H1 2026 Results continues with the extension of the watchmaking facility in Le Noirmont (Switzerland), scheduled for     completion by 2028. •  The Other Hermès sectors (+5%), which include Jewellery 

#### dense_large

1. `MKW:114872_20260729#p5#c0` | page `5` | language `en` | equivalent: same gold parent chunk
   KEY FIGURES KEY CONSOLIDATED DATA IN THE FIRST HALF OF 2026 KEY FIGURES KEY CONSOLIDATED DATA IN THE FIRST HALF OF 2026 In millions of euros                                                            
2. `MKW:111198_20260319#p1#c0` | page `1` | language `uncertain`
   Paris, 19 March 2026 AVAILABILITY OF THE 2025 UNIVERSAL REGISTRATION DOCUMENT              INCLUDING THE ANNUAL FINANCIAL REPORT Hermès International filed its 2025 Universal Registration Document wit
3. `MKW:134872_20260729#p13#c0` | page `13` | language `fr`
   3              3 351              3 327 Résultat financier                                                                  8.1                 90                148 Résultat avant impôt              

#### hybrid_small

1. `MKW:114319_20260212#p1#c0` | page `1` | language `en`
   Revenue exceeded the €16 billion threshold                  and operating income up 7% Paris, 12 February 2026 The group’s consolidated revenue amounted to €16 billion in 2025, up 9% at constant excha
2. `MKW:114870_20260729#p9#c0` | page `9` | language `en`
   H1 2026 Results APPENDIX – EXTRACT FROM FIRST HALF CONSOLIDATED ACCOUNTS CONSOLIDATED INCOME STATEMENT In millions of euros                                           H1 2026      H1 2025 Revenue      
3. `MKW:114872_20260729#p9#c0` | page `9` | language `en`
   HALF‑YEAR BUSINESS REPORT COMMENTS ON THE CONDENSED CONSOLIDATED HALF‑YEAR FINANCIAL STATEMENTS 2.3   COMMENTS ON THE CONDENSED CONSOLIDATED HALF‑YEAR       FINANCIAL STATEMENTS 2.3.1   INCOME STATEME

#### hybrid_large

1. `MKW:114872_20260729#p5#c0` | page `5` | language `en` | equivalent: same gold parent chunk
   KEY FIGURES KEY CONSOLIDATED DATA IN THE FIRST HALF OF 2026 KEY FIGURES KEY CONSOLIDATED DATA IN THE FIRST HALF OF 2026 In millions of euros                                                            
2. `MKW:114870_20260729#p9#c0` | page `9` | language `en`
   H1 2026 Results APPENDIX – EXTRACT FROM FIRST HALF CONSOLIDATED ACCOUNTS CONSOLIDATED INCOME STATEMENT In millions of euros                                           H1 2026      H1 2025 Revenue      
3. `MKW:111198_20260319#p1#c0` | page `1` | language `uncertain`
   Paris, 19 March 2026 AVAILABILITY OF THE 2025 UNIVERSAL REGISTRATION DOCUMENT              INCLUDING THE ANNUAL FINANCIAL REPORT Hermès International filed its 2025 Universal Registration Document wit

Equivalent-gold column: dense_large:MKW:114872_20260729#p5#c0 (same gold parent chunk), hybrid_large:MKW:114872_20260729#p5#c0 (same gold parent chunk)

Verdict (fill in): label wrong | other passage also valid | system failure | unclear


## pilot-17

What were Michelin's sales in the first half of 2026 and in the first half of 2025, and what was the change?

### Expected gold

- `MKW:134652_20260727#p13#c0` | doc page `13` | language `fr`
  Rapport semestriel d’activité 2026                                                                                                         Évolution des ventes 011.2 ÉVOLUTION DES VENTES + 90         

### Top results

#### bm25

1. `MKW:118860_20260429#p9#c0` | page `9` | language `en`
   he business’s outperformance in the 18-inch and larger market.     The MICHELIN brand gained market share in most regions, and strengthened its presence in digital     channels, particularly in China.
2. `MKW:118860_20260429#p8#c0` | page `8` | language `en`
   Group Change in sales First-quarter 2026 sales and change vs. First quarter 2025 (in € millions and %) Sales                                                                6,167 Total change          
3. `MKW:118860_20260429#p10#c0` | page `10` | language `en`
   Group In the Original Equipment segment, the Group held firm to its sales roadmap despite the low activity level and volumes were in line with expectations, thanks to work carried out to clarify OEM c

#### dense_small

1. `MKW:118860_20260429#p8#c0` | page `8` | language `en`
   Group Change in sales First-quarter 2026 sales and change vs. First quarter 2025 (in € millions and %) Sales                                                                6,167 Total change          
2. `305:639886_20260729#p15#c1` | page `15` | language `fr`
   1.2.1 a)  Consommateur et distribution associée – Analyse des ventes                                                                01 Les ventes du segment Consommateur (Automobile, Deux-    MICHELIN
3. `MKW:134652_20260727#p15#c1` | page `15` | language `fr`
   1.2.1 a)  Consommateur et distribution associée – Analyse des ventes                                                                01 Les ventes du segment Consommateur (Automobile, Deux-    MICHELIN

#### dense_large

1. `305:639886_20260729#p13#c0` | page `13` | language `fr`
   Rapport semestriel d’activité 2026                                                                                                         Évolution des ventes 011.2 ÉVOLUTION DES VENTES + 90         
2. `MKW:134652_20260727#p13#c0` | page `13` | language `fr` | equivalent: same gold parent chunk
   Rapport semestriel d’activité 2026                                                                                                         Évolution des ventes 011.2 ÉVOLUTION DES VENTES + 90         
3. `305:639886_20260729#p34#c0` | page `34` | language `fr`
   01    RapportGestion dessemestrielrisques     d’activité 2026 1.6 PERSPECTIVES 2026    Perspectives    Pour l’ensemble de l’année 2026, les marchés sell-in des    n le marché de Spécialités est attend

#### hybrid_small

1. `MKW:118860_20260429#p8#c0` | page `8` | language `en`
   Group Change in sales First-quarter 2026 sales and change vs. First quarter 2025 (in € millions and %) Sales                                                                6,167 Total change          
2. `MKW:118954_20261020#p1#c0` | page `1` | language `en`
   s in Conveyors. o  The 0.9% positive scope effect primarily reflected the consolidation of Cooley Group, Flexitallic       and TexTech, partly offset by the 2025 divestment of Compact line activities.
3. `MKW:118860_20260429#p9#c0` | page `9` | language `en`
   he business’s outperformance in the 18-inch and larger market.     The MICHELIN brand gained market share in most regions, and strengthened its presence in digital     channels, particularly in China.

#### hybrid_large

1. `MKW:118860_20260429#p9#c0` | page `9` | language `en`
   he business’s outperformance in the 18-inch and larger market.     The MICHELIN brand gained market share in most regions, and strengthened its presence in digital     channels, particularly in China.
2. `MKW:118860_20260429#p5#c0` | page `5` | language `en`
   Group Demand in China expanded by a substantial 9% in the first quarter of 2026, an increase that was in line with the market recovery observed since mid-2025. On-line sales grew strongly, and the pro
3. `305:639886_20260729#p13#c0` | page `13` | language `fr`
   Rapport semestriel d’activité 2026                                                                                                         Évolution des ventes 011.2 ÉVOLUTION DES VENTES + 90         

Equivalent-gold column: dense_large:MKW:134652_20260727#p13#c0 (same gold parent chunk)

Verdict (fill in): label wrong | other passage also valid | system failure | unclear


## pilot-18

Quel chiffre d'affaires total LVMH a-t-il publié au 30 juin 2026?

### Expected gold

- `MKW:134648_20260727#p4#c0` | doc page `4` | language `uncertain`
  356             315                  -                  -                                      Total                                 38 644        39 810           - 3 %           2 % (a) À périmètre 

### Top results

#### bm25

1. `lvmh_urd_2025.xbri#IOG4E947OATN0KJYSD45-2025-12-31-1-fr/reports/IOG4E947OATN0KJYSD45-2025-12-31-1-fr.xhtml#part199` | page `art199` | language `fr`
   9 6 924 358 - 12 % Émissions de GES totales des scopes 1, 2 et 3market-based 5 759 748 6 180 698 6 697 271 - 14 % Chiffre d’affaires(en millions d’euros) Chiffre d’affaires publié 80 807 84 683 86 153
2. `MKW:134648_20260727#p52#c0` | page `52` | language `fr`
   COMPTES CONSOLIDÉS SEMESTRIELS RÉSUMÉS Annexe aux comptes consolidés semestriels résumés La répartition des investissements d’exploitation par zone géographique se présente ainsi : (en millions d’euro
3. `MKW:134648_20260727#p10#c1` | page `10` | language `fr`
   30 juin    31 déc. 30 juin 2026     2025    2025 Ventes (en millions d’euros)                    3 914       8 174    4 082 Résultat opérationnel courant (en millions d’euros)                         

#### dense_small

1. `MKW:134648_20260727#p38#c1` | page `38` | language `fr`
   (en millions d’euros)                                                        Notes      30 juin 2026         31 déc. 2025      30 juin 2025 Capital                                                     
2. `MKW:134651_20260727#p4#c0` | page `4` | language `fr`
   un accord a été également conclu en vue de la cession de ses concessions aéroportuaires de Los Angeles et de San Francisco à Duty Free Americas, et de celle de DFS Okinawa à Avolta. Perspectives 2026 
3. `MKW:134648_20260727#p18#c1` | page `18` | language `fr`
   Le total du bilan consolidé de LVMH à fin juin 2026 s’élève     Les stocks progressent de 1,5 milliard d’euros sur la période en à 141,8 milliards d’euros, en baisse de 0,3 milliard d’euros par      l

#### dense_large

1. `MKW:134648_20260727#p4#c0` | page `4` | language `fr` | equivalent: same gold parent chunk
   ﻿ CHIFFRES CLÉS Ventes                                 Variation des ventes par groupe d‘activités    30 juin 2026   30 juin 2025                        Variation (en millions d’euros)                
2. `lvmh_urd_2025.xbri#IOG4E947OATN0KJYSD45-2025-12-31-1-fr/reports/IOG4E947OATN0KJYSD45-2025-12-31-1-fr.xhtml#part925` | page `art925` | language `fr`
   1 (241) Actifs courants 48 179 47 471 708 Actif 142 037 149 190 (7 153) (en millions d’euros) 2025 2024 Variation Capitaux propres 68 949 69 287 (337) Dette financière à plus d’un an 12 418 12 091 327
3. `MKW:134648_20260727#p13#c1` | page `13` | language `uncertain`
   30 juin    31 déc. 30 juin      expérientiel au fil d’un parcours immersif au sein de l’univers 2026     2025    2025    de la Maison. Exemples de ces lieux d’exception, la Maison Louis Vuitton Sanlit

#### hybrid_small

1. `MKW:134648_20260727#p38#c1` | page `38` | language `fr`
   (en millions d’euros)                                                        Notes      30 juin 2026         31 déc. 2025      30 juin 2025 Capital                                                     
2. `lvmh_urd_2025.xbri#IOG4E947OATN0KJYSD45-2025-12-31-1-fr/reports/IOG4E947OATN0KJYSD45-2025-12-31-1-fr.xhtml#part199` | page `art199` | language `fr`
   9 6 924 358 - 12 % Émissions de GES totales des scopes 1, 2 et 3market-based 5 759 748 6 180 698 6 697 271 - 14 % Chiffre d’affaires(en millions d’euros) Chiffre d’affaires publié 80 807 84 683 86 153
3. `MKW:134648_20260727#p52#c0` | page `52` | language `fr`
   COMPTES CONSOLIDÉS SEMESTRIELS RÉSUMÉS Annexe aux comptes consolidés semestriels résumés La répartition des investissements d’exploitation par zone géographique se présente ainsi : (en millions d’euro

#### hybrid_large

1. `MKW:134648_20260727#p52#c0` | page `52` | language `fr`
   COMPTES CONSOLIDÉS SEMESTRIELS RÉSUMÉS Annexe aux comptes consolidés semestriels résumés La répartition des investissements d’exploitation par zone géographique se présente ainsi : (en millions d’euro
2. `MKW:134648_20260727#p4#c0` | page `4` | language `fr` | equivalent: same gold parent chunk
   ﻿ CHIFFRES CLÉS Ventes                                 Variation des ventes par groupe d‘activités    30 juin 2026   30 juin 2025                        Variation (en millions d’euros)                
3. `lvmh_urd_2025.xbri#IOG4E947OATN0KJYSD45-2025-12-31-1-fr/reports/IOG4E947OATN0KJYSD45-2025-12-31-1-fr.xhtml#part199` | page `art199` | language `fr`
   9 6 924 358 - 12 % Émissions de GES totales des scopes 1, 2 et 3market-based 5 759 748 6 180 698 6 697 271 - 14 % Chiffre d’affaires(en millions d’euros) Chiffre d’affaires publié 80 807 84 683 86 153

Equivalent-gold column: dense_large:MKW:134648_20260727#p4#c0 (same gold parent chunk), hybrid_large:MKW:134648_20260727#p4#c0 (same gold parent chunk)

Verdict (fill in): label wrong | other passage also valid | system failure | unclear


## pilot-19

Quels étaient le chiffre d'affaires et le résultat net, part du Groupe, de LVMH au premier semestre 2026?

### Expected gold

- `MKW:134648_20260727#p4#c0` | doc page `4` | language `uncertain`
  356             315                  -                  -                                      Total                                 38 644        39 810           - 3 %           2 % (a) À périmètre 
- `MKW:134648_20260727#p5#c0` | doc page `5` | language `uncertain`
  9,9 %        11,8 % 2024     2025    2026                       30/06/25  31/12/25  30/06/26                       30/06/25  31/12/25  30/06/26 (a) Montant global versé au titre de l’exercice,        

### Top results

#### bm25

1. `MKW:134648_20260727#p11#c0` | page `11` | language `fr`
   un an auparavant. Par ailleurs, les effets des réévaluations des minoritaires                        6 019     11 222     5 915        des investissements et placements financiers sont positifs de 447
2. `MKW:134651_20260727#p1#c0` | page `1` | language `fr`
   Accélération de la croissance au 2ème trimestre Résultats semestriels solides . Ventes : 38,6 milliards d’euros . Résultat opérationnel courant : 8,7 milliards d’euros . Cash flow disponible : 4,1 mil
3. `MKW:134648_20260727#p42#c0` | page `42` | language `fr`
   COMPTES CONSOLIDÉS SEMESTRIELS RÉSUMÉS Annexe aux comptes consolidés semestriels résumés Les intérêts minoritaires sont principalement constitués des    Le montant des dividendes versés à Diageo au co

#### dense_small

1. `MKW:134651_20260727#p1#c0` | page `1` | language `fr`
   Accélération de la croissance au 2ème trimestre Résultats semestriels solides . Ventes : 38,6 milliards d’euros . Résultat opérationnel courant : 8,7 milliards d’euros . Cash flow disponible : 4,1 mil
2. `MKW:134648_20260727#p38#c1` | page `38` | language `fr`
   (en millions d’euros)                                                        Notes      30 juin 2026         31 déc. 2025      30 juin 2025 Capital                                                     
3. `lvmh_urd_2025.xbri#IOG4E947OATN0KJYSD45-2025-12-31-1-fr/reports/IOG4E947OATN0KJYSD45-2025-12-31-1-fr.xhtml#part950` | page `art950` | language `fr`
   ière nette et des instruments dérivés de taux associés, soit une charge de 365,6 millions d’euros en 2025, ainsi que les gains sur instruments et opérations de change pour 1,3 million d’euros en 2025.

#### dense_large

1. `MKW:134648_20260727#p4#c0` | page `4` | language `fr` | equivalent: same gold parent chunk
   ﻿ CHIFFRES CLÉS Ventes                                 Variation des ventes par groupe d‘activités    30 juin 2026   30 juin 2025                        Variation (en millions d’euros)                
2. `MKW:134648_20260727#p52#c0` | page `52` | language `fr`
   e et    Parfums et   Montres et  Distribution    Autres et    Éliminations       Total                                  Spiritueux  Maroquinerie  Cosmétiques      Joaillerie     sélective     Holdings
3. `lvmh_urd_2025.xbri#IOG4E947OATN0KJYSD45-2025-12-31-1-fr/reports/IOG4E947OATN0KJYSD45-2025-12-31-1-fr.xhtml#part925` | page `art925` | language `fr`
   1 (241) Actifs courants 48 179 47 471 708 Actif 142 037 149 190 (7 153) (en millions d’euros) 2025 2024 Variation Capitaux propres 68 949 69 287 (337) Dette financière à plus d’un an 12 418 12 091 327

#### hybrid_small

1. `MKW:134651_20260727#p1#c0` | page `1` | language `fr`
   Accélération de la croissance au 2ème trimestre Résultats semestriels solides . Ventes : 38,6 milliards d’euros . Résultat opérationnel courant : 8,7 milliards d’euros . Cash flow disponible : 4,1 mil
2. `MKW:134648_20260727#p11#c0` | page `11` | language `fr`
   un an auparavant. Par ailleurs, les effets des réévaluations des minoritaires                        6 019     11 222     5 915        des investissements et placements financiers sont positifs de 447
3. `MKW:134651_20260727#p2#c0` | page `2` | language `fr`
   Chiffres clés 1er semestre      1er semestre  % variation  % variation En millions d'euros                                        2025            2026           Publiée       Organique Ventes         

#### hybrid_large

1. `MKW:134648_20260727#p11#c0` | page `11` | language `fr`
   un an auparavant. Par ailleurs, les effets des réévaluations des minoritaires                        6 019     11 222     5 915        des investissements et placements financiers sont positifs de 447
2. `MKW:134648_20260727#p4#c0` | page `4` | language `fr` | equivalent: same gold parent chunk
   ﻿ CHIFFRES CLÉS Ventes                                 Variation des ventes par groupe d‘activités    30 juin 2026   30 juin 2025                        Variation (en millions d’euros)                
3. `MKW:134648_20260727#p52#c0` | page `52` | language `fr`
   e et    Parfums et   Montres et  Distribution    Autres et    Éliminations       Total                                  Spiritueux  Maroquinerie  Cosmétiques      Joaillerie     sélective     Holdings

Equivalent-gold column: dense_large:MKW:134648_20260727#p4#c0 (same gold parent chunk), hybrid_large:MKW:134648_20260727#p4#c0 (same gold parent chunk)

Verdict (fill in): label wrong | other passage also valid | system failure | unclear


## pilot-20

Quels groupes d'activités figurent dans le tableau de répartition des ventes de LVMH au premier semestre?

### Expected gold

- `MKW:134648_20260727#p4#c0` | doc page `4` | language `uncertain`
  356             315                  -                  -                                      Total                                 38 644        39 810           - 3 %           2 % (a) À périmètre 

### Top results

#### bm25

1. `MKW:134651_20260727#p5#c0` | page `5` | language `fr`
   ANNEXE Les comptes consolidés résumés du premier semestre 2026 sont inclus dans la version PDF du communiqué. LVMH – Répartition des ventes par groupe d’activités et par trimestre Ventes 2026 (en mill
2. `MKW:134648_20260727#p8#c0` | page `8` | language `fr`
   COMMENTAIRES SUR L’ACTIVITÉ ET LES COMPTES CONSOLIDÉS SEMESTRIELS DU GROUPE LVMH Commentaires sur le compte de résultat consolidé 1.  COMMENTAIRES SUR LE COMPTE DE RÉSULTAT CONSOLIDÉ 1.1    Analyse de
3. `MKW:134648_20260727#p9#c0` | page `9` | language `fr`
   t 3 % en    La part des ventes réalisées par le Groupe dans ses propres données publiées. Ce groupe d’activités bénéficie des excellentes     boutiques, y compris les ventes réalisées via les sites de

#### dense_small

1. `MKW:134651_20260727#p5#c0` | page `5` | language `fr`
   ANNEXE Les comptes consolidés résumés du premier semestre 2026 sont inclus dans la version PDF du communiqué. LVMH – Répartition des ventes par groupe d’activités et par trimestre Ventes 2026 (en mill
2. `results_pdf:lvmh_earnings_h1_2025.pdf#p2` | page `2` | language `uncertain`
   as follows:                                             First-half          First-half In millions of euros                          % Change                                      2024            2025 
3. `MKW:134648_20260727#p9#c0` | page `9` | language `fr`
   COMMENTAIRES SUR L’ACTIVITÉ ET LES COMPTES CONSOLIDÉS SEMESTRIELS DU GROUPE LVMH Commentaires sur le compte de résultat consolidé Les ventes du groupe d’activités Vins et Spiritueux ressortent     Les

#### dense_large

1. `MKW:114651_20260727#p3#c0` | page `3` | language `en`
   The Maison continued to express its cultural vision through its stores, offering customers unique experiences, such as the new flagships in Beijing and Seoul, which achieved an excellent performance. 
2. `MKW:134648_20260727#p4#c0` | page `4` | language `fr` | equivalent: same gold parent chunk
   ﻿ CHIFFRES CLÉS Ventes                                 Variation des ventes par groupe d‘activités    30 juin 2026   30 juin 2025                        Variation (en millions d’euros)                
3. `lvmh_urd_2025.xbri#IOG4E947OATN0KJYSD45-2025-12-31-1-fr/reports/IOG4E947OATN0KJYSD45-2025-12-31-1-fr.xhtml#part1122` | page `art1122` | language `unknown`
   ance IG 100 % Kendo Hong Kong Limited Hong Kong, Chine IG 100 % Kendo Singapore Limited Singapour IG 100 % Kendo Italia Srl Milan, Italie IG 100 % Parfumerie Amicale Paris, France IG 100 % Buly UK Ltd

#### hybrid_small

1. `MKW:134651_20260727#p5#c0` | page `5` | language `fr`
   ANNEXE Les comptes consolidés résumés du premier semestre 2026 sont inclus dans la version PDF du communiqué. LVMH – Répartition des ventes par groupe d’activités et par trimestre Ventes 2026 (en mill
2. `MKW:134648_20260727#p9#c0` | page `9` | language `fr`
   t 3 % en    La part des ventes réalisées par le Groupe dans ses propres données publiées. Ce groupe d’activités bénéficie des excellentes     boutiques, y compris les ventes réalisées via les sites de
3. `MKW:134648_20260727#p49#c0` | page `49` | language `fr`
   COMPTES CONSOLIDÉS SEMESTRIELS RÉSUMÉS Annexe aux comptes consolidés semestriels résumés 24. INFORMATION SECTORIELLE Les marques et enseignes du Groupe sont organisées en     Maroquinerie pour Louis V

#### hybrid_large

1. `MKW:114651_20260727#p3#c0` | page `3` | language `en`
   The Maison continued to express its cultural vision through its stores, offering customers unique experiences, such as the new flagships in Beijing and Seoul, which achieved an excellent performance. 
2. `MKW:134651_20260727#p5#c0` | page `5` | language `fr`
   ANNEXE Les comptes consolidés résumés du premier semestre 2026 sont inclus dans la version PDF du communiqué. LVMH – Répartition des ventes par groupe d’activités et par trimestre Ventes 2026 (en mill
3. `MKW:134648_20260727#p4#c0` | page `4` | language `fr` | equivalent: same gold parent chunk
   ﻿ CHIFFRES CLÉS Ventes                                 Variation des ventes par groupe d‘activités    30 juin 2026   30 juin 2025                        Variation (en millions d’euros)                

Equivalent-gold column: dense_large:MKW:134648_20260727#p4#c0 (same gold parent chunk), hybrid_large:MKW:134648_20260727#p4#c0 (same gold parent chunk)

Verdict (fill in): label wrong | other passage also valid | system failure | unclear


## pilot-21

Dans quelles zones géographiques le rapport LVMH ventile-t-il les investissements d'exploitation?

### Expected gold

- `MKW:134648_20260727#p52#c0` | doc page `52` | language `uncertain`
  7         5 735          519          (348)       22 717 Total second semestre 2025                       2 771        18 656        4 092       5 396        9 728        1 045         (690)    40 997

### Top results

#### bm25

1. `lvmh_urd_2025.xbri#IOG4E947OATN0KJYSD45-2025-12-31-1-fr/reports/IOG4E947OATN0KJYSD45-2025-12-31-1-fr.xhtml#part946` | page `art946` | language `fr`
   loppement de ses marques, porté par une politique continue d’innovation et d’investissement ainsi que par une exigence extrême de qualité de ses produits, de leur désirabilité et de leur distribution.
2. `MKW:134648_20260727#p20#c2` | page `20` | language `fr`
   dettes financières, ainsi qu’aux placements 2 360 millions d’euros déboursés au premier semestre 2025.     financiers, se sont traduites par un décaissement net de Les acquisitions d’immobilisations c
3. `lvmh_urd_2025.xbri#IOG4E947OATN0KJYSD45-2025-12-31-1-fr/reports/IOG4E947OATN0KJYSD45-2025-12-31-1-fr.xhtml#part931` | page `art931` | language `fr`
   ent (576) (1 925) 1 349 Variation de la trésorerie issue des opérations d’exploitation 18 874 18 924 (50) Investissements d’exploitation (4 567) (5 531) 964 Remboursements des dettes locatives (2 974)

#### dense_small

1. `lvmh_urd_2025.xbri#IOG4E947OATN0KJYSD45-2025-12-31-1-fr/reports/IOG4E947OATN0KJYSD45-2025-12-31-1-fr.xhtml#part93` | page `art93` | language `fr`
   r LVMH. Le Groupe dispose du premier réseau mondial de boutiques exclusives à l’enseigne de ses marques, avec la volonté d’assurer la continuité de l’excellence de l’expérience au plus près du client.
2. `MKW:134651_20260727#p11#c0` | page `11` | language `fr`
   res activités au travers de DFS, Sephora, Le Bon Marché, La Samaritaine, Groupe Les Echos-Le Parisien, Paris Match, Cova, Le Jardin d’Acclimatation, Royal Van Lent, Belmond et les hôtels Cheval Blanc.
3. `lvmh_urd_2025.xbri#IOG4E947OATN0KJYSD45-2025-12-31-1-fr/reports/IOG4E947OATN0KJYSD45-2025-12-31-1-fr.xhtml#part361` | page `art361` | language `fr`
   comptes consolidés. La majorité des acquisitions ou locations de LVMH concerne son réseau de boutiques, boutiques qui sont généralement positionnées dans des bâtiments des centres-villes historiques. 

#### dense_large

1. `MKW:134648_20260727#p52#c0` | page `52` | language `fr` | equivalent: same gold parent chunk
   COMPTES CONSOLIDÉS SEMESTRIELS RÉSUMÉS Annexe aux comptes consolidés semestriels résumés La répartition des investissements d’exploitation par zone géographique se présente ainsi : (en millions d’euro
2. `MKW:134648_20260727#p13#c1` | page `13` | language `uncertain`
   30 juin    31 déc. 30 juin      expérientiel au fil d’un parcours immersif au sein de l’univers 2026     2025    2025    de la Maison. Exemples de ces lieux d’exception, la Maison Louis Vuitton Sanlit
3. `lvmh_urd_2025.xbri#IOG4E947OATN0KJYSD45-2025-12-31-1-fr/reports/IOG4E947OATN0KJYSD45-2025-12-31-1-fr.xhtml#part1122` | page `art1122` | language `unknown`
   ance IG 100 % Kendo Hong Kong Limited Hong Kong, Chine IG 100 % Kendo Singapore Limited Singapour IG 100 % Kendo Italia Srl Milan, Italie IG 100 % Parfumerie Amicale Paris, France IG 100 % Buly UK Ltd

#### hybrid_small

1. `lvmh_urd_2025.xbri#IOG4E947OATN0KJYSD45-2025-12-31-1-fr/reports/IOG4E947OATN0KJYSD45-2025-12-31-1-fr.xhtml#part93` | page `art93` | language `fr`
   r LVMH. Le Groupe dispose du premier réseau mondial de boutiques exclusives à l’enseigne de ses marques, avec la volonté d’assurer la continuité de l’excellence de l’expérience au plus près du client.
2. `lvmh_urd_2025.xbri#IOG4E947OATN0KJYSD45-2025-12-31-1-fr/reports/IOG4E947OATN0KJYSD45-2025-12-31-1-fr.xhtml#part946` | page `art946` | language `fr`
   loppement de ses marques, porté par une politique continue d’innovation et d’investissement ainsi que par une exigence extrême de qualité de ses produits, de leur désirabilité et de leur distribution.
3. `MKW:134648_20260727#p20#c2` | page `20` | language `fr`
   dettes financières, ainsi qu’aux placements 2 360 millions d’euros déboursés au premier semestre 2025.     financiers, se sont traduites par un décaissement net de Les acquisitions d’immobilisations c

#### hybrid_large

1. `MKW:134648_20260727#p52#c0` | page `52` | language `fr` | equivalent: same gold parent chunk
   COMPTES CONSOLIDÉS SEMESTRIELS RÉSUMÉS Annexe aux comptes consolidés semestriels résumés La répartition des investissements d’exploitation par zone géographique se présente ainsi : (en millions d’euro
2. `lvmh_urd_2025.xbri#IOG4E947OATN0KJYSD45-2025-12-31-1-fr/reports/IOG4E947OATN0KJYSD45-2025-12-31-1-fr.xhtml#part946` | page `art946` | language `fr`
   loppement de ses marques, porté par une politique continue d’innovation et d’investissement ainsi que par une exigence extrême de qualité de ses produits, de leur désirabilité et de leur distribution.
3. `MKW:134648_20260727#p13#c1` | page `13` | language `uncertain`
   30 juin    31 déc. 30 juin      expérientiel au fil d’un parcours immersif au sein de l’univers 2026     2025    2025    de la Maison. Exemples de ces lieux d’exception, la Maison Louis Vuitton Sanlit

Equivalent-gold column: dense_large:MKW:134648_20260727#p52#c0 (same gold parent chunk), hybrid_large:MKW:134648_20260727#p52#c0 (same gold parent chunk)

Verdict (fill in): label wrong | other passage also valid | system failure | unclear


## pilot-22

What sales did L'Oréal report for the first half of 2026?

### Expected gold

- `MKW:115054_20260729#p1#c0` | doc page `1` | language `en`
  NEWS RELEASE Clichy, 29 July 2026 at 6.00 p.m. 2026 Half-Year Results STRONG MOMENTUM CONFIRMED    +6.5% ADJUSTED LFL GROWTH, RECORD OPERATING MARGINS •   Sales: 23.77 billion euros, +6.8% like-for-li

### Top results

#### bm25

1. `MKW:115488_20260731#p1#c0` | page `1` | language `en`
   NEWS RELEASE AVAILABILITY OF THE 2026 HALF-YEAR FINANCIAL REPORT Clichy, 31 July 2026 - L’Oréal announces that it has made available to the public and filed with the Autorité des marchés financiers it
2. `MKW:115054_20260729#p2#c0` | page `2` | language `en`
   2026 HALF-YEAR SALES In the first six months, sales amounted to 23.77 billion euros, up +5.8% reported. Like-for-like, i.e. based on a comparable structure and identical exchange rates, sales grew by 
3. `MKW:114530_20260212#p5#c0` | page `5` | language `en`
   SALES Summary by Division PROFESSIONAL PRODUCTS The Professional Products Division posted growth of +7.5% like-for-like and +5.7% reported. It significantly outperformed the professional beauty market

#### dense_small

1. `MKW:115054_20260729#p13#c0` | page `13` | language `en`
   Appendices Appendix 1: L’Oréal group sales 2025/2026 (€ million) 2025               2026 First quarter                           11,734.7             12,152.3 Second quarter                       10,7
2. `MKW:114530_20260212#p13#c0` | page `13` | language `en`
   Appendices Appendix 1: L’Oréal group sales 2024/2025 (€ million) 2024                          2025 Like-for-like      Reported                            €m         €m                                
3. `MKW:134530_20260212#p1#c0` | page `1` | language `fr`
   . Cette transformation ouvre de nouvelles opportunités de croissance, et nous sommes prêts à accélérer davantage. En 2026, malgré  les  incertitudes macroéconomiques, nous sommes  optimistes quant aux

#### dense_large

1. `MKW:115054_20260729#p1#c0` | page `1` | language `en` | equivalent: same gold parent chunk
   NEWS RELEASE Clichy, 29 July 2026 at 6.00 p.m. 2026 Half-Year Results STRONG MOMENTUM CONFIRMED    +6.5% ADJUSTED LFL GROWTH, RECORD OPERATING MARGINS •   Sales: 23.77 billion euros, +6.8% like-for-li
2. `MKW:114530_20260212#p16#c1` | page `16` | language `unknown`
   4,782.9       4,949.6        4,816.1 Income tax                                                                                         254.8         275.1         208.1 Current borrowings and debt   
3. `MKW:139433_20261022#p2#c0` | page `2` | language `fr`
   CHIFFRE D’AFFAIRES AU 30 SEPTEMBRE 2026 Sur les neuf premiers mois, le chiffre d’affaires s’élève à 35,33 milliards d’euros, en hausse de + 7,7 % à     données publiées. À données comparables, c’est-à

#### hybrid_small

1. `MKW:115488_20260731#p1#c0` | page `1` | language `en`
   NEWS RELEASE AVAILABILITY OF THE 2026 HALF-YEAR FINANCIAL REPORT Clichy, 31 July 2026 - L’Oréal announces that it has made available to the public and filed with the Autorité des marchés financiers it
2. `MKW:115054_20260729#p2#c0` | page `2` | language `en`
   2026 HALF-YEAR SALES In the first six months, sales amounted to 23.77 billion euros, up +5.8% reported. Like-for-like, i.e. based on a comparable structure and identical exchange rates, sales grew by 
3. `MKW:115054_20260729#p13#c0` | page `13` | language `en`
   Appendices Appendix 1: L’Oréal group sales 2025/2026 (€ million) 2025               2026 First quarter                           11,734.7             12,152.3 Second quarter                       10,7

#### hybrid_large

1. `MKW:115054_20260729#p1#c0` | page `1` | language `en` | equivalent: same gold parent chunk
   NEWS RELEASE Clichy, 29 July 2026 at 6.00 p.m. 2026 Half-Year Results STRONG MOMENTUM CONFIRMED    +6.5% ADJUSTED LFL GROWTH, RECORD OPERATING MARGINS •   Sales: 23.77 billion euros, +6.8% like-for-li
2. `MKW:115488_20260731#p1#c0` | page `1` | language `en`
   NEWS RELEASE AVAILABILITY OF THE 2026 HALF-YEAR FINANCIAL REPORT Clichy, 31 July 2026 - L’Oréal announces that it has made available to the public and filed with the Autorité des marchés financiers it
3. `MKW:114530_20260212#p16#c1` | page `16` | language `unknown`
   4,782.9       4,949.6        4,816.1 Income tax                                                                                         254.8         275.1         208.1 Current borrowings and debt   

Equivalent-gold column: dense_large:MKW:115054_20260729#p1#c0 (same gold parent chunk), hybrid_large:MKW:115054_20260729#p1#c0 (same gold parent chunk)

Verdict (fill in): label wrong | other passage also valid | system failure | unclear


## pilot-24

Quel niveau de croissance comparable ajustée L'Oréal a-t-elle annoncé au premier semestre 2026?

### Expected gold

- `MKW:115054_20260729#p1#c0` | doc page `1` | language `en`
  NEWS RELEASE Clichy, 29 July 2026 at 6.00 p.m. 2026 Half-Year Results STRONG MOMENTUM CONFIRMED    +6.5% ADJUSTED LFL GROWTH, RECORD OPERATING MARGINS •   Sales: 23.77 billion euros, +6.8% like-for-li

### Top results

#### bm25

1. `MKW:137362_20260422#p9#c1` | page `9` | language `fr`
   Groupe                     + 3,5%      + 2,4%      + 4,2%      + 6,0%      + 4,0%        + 2,2%      + 4,2%      + 5,5%      + 4,4%      + 4,0%  * La croissance à données comparables ajustée se défini
2. `144:640609_20260731#p11#c0` | page `11` | language `fr`
   ra à maintenir ce rythme. Nos équipes sur le terrain continuent de tirer partiLa dynamique vertueuse de notre P&L joue pleinement de l’évolution rapide des modèles de distribution, accélérantson rôle.
3. `MKW:135054_20260729#p1#c0` | page `1` | language `fr`
   ans avec Kering pour la marque Gucci, effectif au 1er juillet 2027. Commentant ces chiffres, Nicolas Hieronimus, Directeur Général de L'Oréal, a déclaré : “L’Oréal a réalisé un fort premier semestre. 

#### dense_small

1. `MKW:137362_20260422#p9#c1` | page `9` | language `fr`
   Groupe                     + 3,5%      + 2,4%      + 4,2%      + 6,0%      + 4,0%        + 2,2%      + 4,2%      + 5,5%      + 4,4%      + 4,0%  * La croissance à données comparables ajustée se défini
2. `MKW:134530_20260212#p1#c0` | page `1` | language `fr`
   . Cette transformation ouvre de nouvelles opportunités de croissance, et nous sommes prêts à accélérer davantage. En 2026, malgré  les  incertitudes macroéconomiques, nous sommes  optimistes quant aux
3. `MKW:139433_20261022#p1#c0` | page `1` | language `fr`
   COMMUNIQUÉ Clichy, le 22 octobre 2026 à 18h Chiffre d’affaires au 30 septembre 2026 CROISSANCE À DONNÉES COMPARABLES AJUSTÉE EN ACCÉLÉRATION À + 6,9 %1                      L’ORÉAL POURSUIT SUR SA LAN

#### dense_large

1. `MKW:115054_20260729#p1#c0` | page `1` | language `en` | equivalent: same gold parent chunk
   NEWS RELEASE Clichy, 29 July 2026 at 6.00 p.m. 2026 Half-Year Results STRONG MOMENTUM CONFIRMED    +6.5% ADJUSTED LFL GROWTH, RECORD OPERATING MARGINS •   Sales: 23.77 billion euros, +6.8% like-for-li
2. `MKW:139433_20261022#p2#c0` | page `2` | language `fr`
   CHIFFRE D’AFFAIRES AU 30 SEPTEMBRE 2026 Sur les neuf premiers mois, le chiffre d’affaires s’élève à 35,33 milliards d’euros, en hausse de + 7,7 % à     données publiées. À données comparables, c’est-à
3. `MKW:114530_20260212#p16#c1` | page `16` | language `unknown`
   4,782.9       4,949.6        4,816.1 Income tax                                                                                         254.8         275.1         208.1 Current borrowings and debt   

#### hybrid_small

1. `MKW:137362_20260422#p9#c1` | page `9` | language `fr`
   Groupe                     + 3,5%      + 2,4%      + 4,2%      + 6,0%      + 4,0%        + 2,2%      + 4,2%      + 5,5%      + 4,4%      + 4,0%  * La croissance à données comparables ajustée se défini
2. `MKW:135054_20260729#p1#c0` | page `1` | language `fr`
   ans avec Kering pour la marque Gucci, effectif au 1er juillet 2027. Commentant ces chiffres, Nicolas Hieronimus, Directeur Général de L'Oréal, a déclaré : “L’Oréal a réalisé un fort premier semestre. 
3. `144:640609_20260731#p11#c0` | page `11` | language `fr`
   ra à maintenir ce rythme. Nos équipes sur le terrain continuent de tirer partiLa dynamique vertueuse de notre P&L joue pleinement de l’évolution rapide des modèles de distribution, accélérantson rôle.

#### hybrid_large

1. `MKW:115054_20260729#p1#c0` | page `1` | language `en` | equivalent: same gold parent chunk
   NEWS RELEASE Clichy, 29 July 2026 at 6.00 p.m. 2026 Half-Year Results STRONG MOMENTUM CONFIRMED    +6.5% ADJUSTED LFL GROWTH, RECORD OPERATING MARGINS •   Sales: 23.77 billion euros, +6.8% like-for-li
2. `MKW:137362_20260422#p9#c1` | page `9` | language `fr`
   Groupe                     + 3,5%      + 2,4%      + 4,2%      + 6,0%      + 4,0%        + 2,2%      + 4,2%      + 5,5%      + 4,4%      + 4,0%  * La croissance à données comparables ajustée se défini
3. `144:640609_20260731#p11#c0` | page `11` | language `fr`
   ra à maintenir ce rythme. Nos équipes sur le terrain continuent de tirer partiLa dynamique vertueuse de notre P&L joue pleinement de l’évolution rapide des modèles de distribution, accélérantson rôle.

Equivalent-gold column: dense_large:MKW:115054_20260729#p1#c0 (same gold parent chunk), hybrid_large:MKW:115054_20260729#p1#c0 (same gold parent chunk)

Verdict (fill in): label wrong | other passage also valid | system failure | unclear


## Empty-gold abstention

### pilot-08

As of 6 May 2026, what annual outlook had Bouygues confirmed with its Q1 results?

- `bm25` top `MKW:116769_20260226#p11#c0`: score=28.568720, bm25_rank=n/a, dense_rank=n/a
- `dense_small` top `MKW:130357_20260507#p3#c0`: score=0.759676, bm25_rank=n/a, dense_rank=n/a
- `dense_large` top `MKW:130357_20260507#p3#c0`: score=0.721763, bm25_rank=n/a, dense_rank=n/a
- `hybrid_small` top `MKW:116769_20260226#p10#c0`: score=0.031746, bm25_rank=3, dense_rank=3
- `hybrid_large` top `MKW:116769_20260226#p11#c0`: score=0.016393, bm25_rank=1, dense_rank=n/a

Verdict (fill in): label wrong | other passage also valid | system failure | unclear

### pilot-16

As of 28 July 2026, what first-half revenue had Hermès reported?

- `bm25` top `MKW:114872_20260729#p18#c2`: score=17.800357, bm25_rank=n/a, dense_rank=n/a
- `dense_small` top `MKW:114319_20260212#p1#c0`: score=0.780077, bm25_rank=n/a, dense_rank=n/a
- `dense_large` top `MKW:114872_20260729#p5#c0`: score=0.539907, bm25_rank=n/a, dense_rank=n/a
- `hybrid_small` top `MKW:114870_20260729#p1#c0`: score=0.032002, bm25_rank=3, dense_rank=2
- `hybrid_large` top `MKW:114872_20260729#p5#c0`: score=0.032018, bm25_rank=4, dense_rank=1

Verdict (fill in): label wrong | other passage also valid | system failure | unclear

### pilot-25

As of 28 July 2026, what sales had L'Oréal announced for the first half of 2026?

- `bm25` top `MKW:115054_20260729#p1#c0`: score=26.947063, bm25_rank=n/a, dense_rank=n/a
- `dense_small` top `MKW:115054_20260729#p13#c0`: score=0.757163, bm25_rank=n/a, dense_rank=n/a
- `dense_large` top `MKW:115054_20260729#p1#c0`: score=0.745684, bm25_rank=n/a, dense_rank=n/a
- `hybrid_small` top `MKW:115054_20260729#p2#c0`: score=0.030835, bm25_rank=2, dense_rank=8
- `hybrid_large` top `MKW:115054_20260729#p1#c0`: score=0.032787, bm25_rank=1, dense_rank=1

Verdict (fill in): label wrong | other passage also valid | system failure | unclear

### pilot-30

What was Sanofi's 15-minute VWAP at 10:15 on 10 December 2026?

- `bm25` top `MKW:112787_20260328#p3#c0`: score=20.539277, bm25_rank=n/a, dense_rank=n/a
- `dense_small` top `240:640158_20260730#p20#c0`: score=0.610554, bm25_rank=n/a, dense_rank=n/a
- `dense_large` top `240:640158_20260730#p16#c0`: score=0.493275, bm25_rank=n/a, dense_rank=n/a
- `hybrid_small` top `MKW:116372_20261006#p1#c0`: score=0.029199, bm25_rank=9, dense_rank=8
- `hybrid_large` top `240:640158_20260730#p16#c0`: score=0.016393, bm25_rank=n/a, dense_rank=1

Verdict (fill in): label wrong | other passage also valid | system failure | unclear
