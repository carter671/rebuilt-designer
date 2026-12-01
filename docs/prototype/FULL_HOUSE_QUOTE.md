# Full house quote: house_ranch (3 bed / 2 bath, Columbus) — 2026-11-30 (ET)

All pricing is **EXAMPLE** data. City of Columbus fees are taken from the City's posted 2026 schedules (cited below). Every other unit cost is an estimator assumption for central Ohio in 2026 and is labelled that way in `samples/pricebook.house.EXAMPLE.json`. None of them are supplier or subcontractor quotes.

Run: `.venv/bin/python -m design_studio.cli samples/house_ranch.json`

## Documents
| # | Document | File |
|---|---|---|
| 1 | Takeoff: quantities by trade, net qty, waste, order qty, and how each was measured (112 lines, 20 divisions) | `sample-output/house_ranch-takeoff.pdf` |
| 2 | Internal cost sheet: summary, price build-up, split, $/sf sanity check, division table vs NAHB shares, line detail, sources and gaps | `sample-output/house_ranch-INTERNAL-cost.pdf` |
| 3 | Customer estimate and agreement (Joel's branding): division totals, contingency, allowances, city fees, included and not included, add-on, draw schedule, terms, signatures | `sample-output/house_ranch-client-quote.pdf` |
| – | Per-trade scope sheets: one page per division, no prices | `sample-output/house_ranch-trade-scopes.pdf` |
| – | Drawings, now 11 sheets (G-1.1 added as the checks continuation; A-2 shows the garage roof) | `sample-output/house_ranch-drawings.pdf` |

## Totals (EXAMPLE)
| | |
|---|---|
| Direct cost | $287,835 (hard cost $257,767 + pass-through city fees and allowances $30,068) |
| Overhead 10% of hard cost | $25,777 |
| Profit 10% of (hard cost + overhead) | $28,354 |
| Contingency 7% of hard cost (shown to the customer as its own line) | $18,044 |
| **Contract price** | **$360,009** |
| Gross margin (overhead + profit) / price | 15.0% |
| Net profit / price | 7.9% (NAHB 2024 survey: 11.0% average builder profit) |
| Split of direct cost | material $89,954 · self-perform labor $16,853 · subcontracts $181,028 |
| $/sf | $231 per conditioned sf (1,560 sf gross) · $176 per sf under roof including the 484 sf garage · direct cost $185 per conditioned sf |

**Sanity check:** the price comes to $231 per conditioned sf, just **above** the $160–230/sf band used for Columbus new construction with land excluded. The band's reference points are:
- NAHB East North Central (2024) median contractor-built price: $186
- NAHB national construction cost: $162
- Columbus city new-construction closings, Jan–Sep 2026, lot included: $193
- Local builder range: $150–200

The price lands high because the garage, about $30k of city fees and allowances, and 7% contingency all sit in a small 1,560 sf house. Small houses always price high per sf, since a fixed kitchen, two baths and the systems are spread over fewer sf. Counted per sf under roof, it is $176.

## Fixes in this round
- **Bath 2.** Multi-bath intake (`baths: [...]`) with a tub/shower type. Bath 2 now has its tub/shower, toilet and vanity on the plan, in the quote (TUBSHWR, PLSET, PLFIXALW, PLROUGH) and in the 3D.
- **Garage roof.** A separate lower 6:12 gable with 13 trusses, 6.6 sq, and step and counter flashing at the house wall. It is quoted (SHINGLE, GTRUSS, WALLFLASH, sheathing, drip, soffit, gutters), drawn on A-2 and modeled in 3D. The "not modeled" issue is removed.
- **Kitchen electrical and plumbing.** Lights are priced (19 light points plus a fixture allowance), along with switches, dedicated circuits, and sink and dishwasher hookups. This is true both in the house quote and in the kitchen remodel quote, which now totals $31,063. The sink position is read from the intake (`kitchen.sink`).
- **Header flags.** There is now one grouped item that lists all 20 openings, instead of 20 separate flags.
- **Cover sheet.** Design checks that overflow G-1 continue on a new G-1.1 sheet, and G-1 says how many checks continue there.
- **Q-1.** The house's Q-1 now shows the 36 key quantities and points to the full takeoff PDF.
- **3D codes.** The 3D uses the house's own codes (SLABH/SLABG, FURNACE, DUCT, REGISTER, PLROUGH, LIGHT, SWITCH, SINKHOOK, DWHOOK, ENTRY, PATIO, GARSVC, FIREDOOR, DRIVEWAY). Every 3D code is in the takeoff.

## Checks run
- **Leak test** on the extracted text of the customer PDF: clean. The test also checks that no labor, overhead, markup or "EXAMPLE estimator" wording appears.
- **Code match:** the takeoff, the internal lines, the customer division totals and the 3D codes all agree. Each code is priced exactly once. The customer total is within $1 of the internal price (rounding of the division totals), and the draws sum to the contract price.
- **Tests:** 114 passing; 16 of them are new for the quote chain.

## Estimates and gaps (also printed on the internal sheet)
- **Lines carried as estimates (EST):**
  - PERMITMEP: 3 trade permits at $275, assumed separate from the new-construction permit
  - WFRONT and SFRONT: 60 ft of frontage, assumed; these charges apply only if the lot was never assessed
  - WATERSVC and SEWERLAT: 60 ft each
  - SURVEY, ENERGY, TRUSSENG, PELETTER
  - CLOSETALW (closets are not drawn)
  - DRIVEWAY (24×24 ft), WALK, STOOP
- **Builder's risk** is 0.5% of hard cost, an assumption between the published ranges: about $0.30 per $100 (Farmer Brown) and 1.3–2% (MCG).
- **No site plan or soils report.** Footing and slab prices assume ordinary soil.
- **Driveway approach / right-of-way permit fee:** not verified, so it is listed as not included rather than given a number.
- **AEP Ohio and Columbia Gas service charges:** not included.
- **HVAC** is sized by rule of thumb (2.5 ton) until the Manual J/S/D is done.
- **Headers** are counted but not sized.
- **Energy values** follow the prescriptive path; the REScheck still has to be run.
- **Drawing check:** the "Cased on W34 within 3-1/2in of a corner" warning is real and still open.
- **3D limits:** MEP routing is schematic. Drywall, paint, siding and insulation are shown as wall surfaces, not as separate coded elements.

## Sources
- City of Columbus 2026 Combined Development Related Fee Schedule (effective 1/22/2026)
- Columbus DPU water service connection charges (effective 4/1/2026)
- Columbus DPU sanitary sewer service page
- NAHB 2024 Cost of Constructing a Home
- NAHB square-foot price blog (2025)
- betterhomestrategy.com, Columbus cost to build (MLS data, 2026)
- Y2 Design Build
- Farmer Brown and MCG Homes on builder's risk

Full URLs are in the price book's `sources` and on page 5 of the internal sheet.
