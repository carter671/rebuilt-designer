# Stress test: Rebuilt Designer, prototype v0.1

Run on 2026-11-30 (ET). Command: `.venv/bin/python -m unittest -v tests.test_stress`. Result: **114 tests, all passing** (66 earlier + 15 from the design-review round + 4 from the full-house run + 13 for the 3D model + 16 for the full-house quote chain; see FULL_HOUSE_RUN.md, FULL_HOUSE_QUOTE.md and the sections below).
All prices are EXAMPLE placeholders (`samples/pricebook.example.json`). All projects are example data, not real clients.

## How to read this
Each row says what broke (or almost broke), what I changed, and what is still open. "Held" means the client quote is marked DRAFT instead of showing a wrong firm price.

## Failures found and fixed

| # | Area | What I found | Fix | Still open |
|---|------|--------------|-----|------------|
| 1 | Takeoff | Island base cabinets were drawn and priced in quartz but **missing from the cabinet takeoff**. That under-quoted the sample kitchen by about $1,755 (example prices). | Added an island cabinet line driven by island length. | Takeoff has no "every drawn object has a takeoff line" audit yet. |
| 2 | Layout | A bath door swung **into the vanity** and nothing caught it. | New clash check: door swings against cabinets, island, toilet, vanity, shower. Any failing check now holds the client quote as DRAFT. | No clearance check for appliance doors (dishwasher, oven). |
| 3 | Quotes | The client total was **$2 off the internal price** because lines were rounded before adding. | Sections now sum unrounded prices. The total matches internal within $1 on all 4 samples (tested). | — |
| 4 | AI notes | The guard let "Cabinets ship in 7 days" and "Frame the opening with a 2x12 header" through, because 7 and 12 appeared elsewhere in the model. | AI may add **no numbers at all**. Member sizes and code sections must be ones the engine itself cited. Tested against invented sizes, fake code sections and "stamped/approved" claims. | Wording quality of AI notes isn't scored, only screened. |
| 5 | Scale | Padding was in model inches, so big plans dropped to tiny scales and a 90 ft roof crashed. | Padding is now in paper space and 3/32" scale was added. Anything that won't fit at 1/16" stops with a clear message. | Plans over about 85 ft need match-lined views or 11x17 (not built). |
| 6 | Dimensions | Shared-wall dimension chains were drawn twice, and door chains went missing when a door belonged to the neighboring room. | Each chain is drawn once, in the less cluttered room, with every opening on that wall. | No automatic text-collision solver for dense plans. |
| 7 | Elevations | South and east elevations were **mirrored** (drawn as if seen from outside). | Interior elevations are viewed from inside the room and labeled that way. | — |
| 8 | Robustness | A kitchen with no cabinet runs crashed on the elevation sheet. | The sheet is left out when there is nothing to elevate. | — |
| 9 | Readability | Room labels landed on top of the island and fixtures. | Labels are placed to avoid fixtures. | — |
| 10 | Takeoff | L-shaped cabinet runs that overlap at the corner double-count the corner. | Warning on the sheet's TO CONFIRM list. | No auto-fix yet. |
| 11 | Roof | 3+ existing layers raised no warning. | Warning to check rafters and sheathing; tear-off is priced per layer. | — |
| 12 | Scope | The "addition" trade was accepted at intake but had no drawing set, so it crashed. | Clear refusal message. | Additions are not built (they need foundation, sections, energy and site plan). |

## Checks that passed with no changes needed
- **Wrong or missing measurements:** a missing value, `abc`, negative numbers and `12'-14"` are all refused. A bare number with no unit is refused unless the project sets a unit.
- **Unit mix-ups:** "144 ft" warns "looks like inches", "6 in" warns "looks like feet", and metric input gets a warning. A 12x14 entered as 144x168 raises a "feet/inches mix-up" warning.
- **Odd shapes:** L-shapes work. Angled walls, self-crossing outlines, overlapping rooms and segments under 6in are refused, never guessed.
- **Openings:** overlapping, past the wall end, a window on an interior wall, a header under 6in, a removal over a door, and an opening within 3-1/2in of a corner are all caught.
- **Load-bearing walls:** removing a wall marked unknown or yes gives a PE flag, plus a PE letter and a beam allowance in the quote. Marked "no", there's no beam. A new opening in an exterior wall gets a header flag.
- **Ohio code checks (RCO 2019, design aid only):**
  - Stairs: riser 8-1/4in max at 12in, 4 ft, 7'-3" and 9 ft heights.
  - Guards: required above 30in. 30in passes with none; 31in requires one.
  - Egress: area, opening size and 44in sill.
  - Frost: 24in fails against 32in in Columbus. Unknown cities get a flag, not a pass.
  - Joists: overspan and overhang limits; a size missing from the table gets a flag, never a pass.
  - Bath clearances: toilet 15in/21in.
  - Roof: low-slope shingles.
- **Quote cost-data drift:** a price book over 60 days old is held. A unit cost that moved more than 20% since the last book is flagged. A missing price is held (never $0). A unit mismatch is held.
- **Drawing drives everything (live model):**
  - Deck 16 to 20 ft: decking ×1.25, more joists, both quotes go up.
  - Removing the wall removal clears demo, PE, beam and patch, and the Structure section disappears from the client quote.
  - A 14 ft removal adds exactly 4 lf of beam.
  - A wider kitchen adds 28 sf of demo, and the attached dining room moves with it.
  - Roof 6:12 to 9:12 adds shingles.
- **No internal leaks:** the text of every client PDF is scanned for cost, markup, margin, profit, labor rate and internal dollar values, and comes back clean. The client line type has only 4 fields (section, desc, qty, price). The leak detector also catches a planted leak. The internal PDF says "DO NOT SEND TO CLIENT".
- **PDF scale accuracy:** 99 printed dimension lines were found in the PDFs and measured. Measured length vs model was 0.00in worst case, and every label matched the geometry to within 1/8in. The scale bar's 1 ft cells measure exactly the scale on paper.
- **Speed:** a full drawing set plus both quotes takes about 43 ms per project (logo embedding included).
- **AI vendor down:** with every provider failing, template notes are used and the drawings are identical. If the first vendor fails, the second is used.
- **Isolation:** with ANTHROPIC/OPENAI/XAI keys set in the environment, the app sees no provider. The source never reads those keys, CLAUDE_*, `.claude` or `rebuilt-claude`.
- **Liability:** every sheet shows "not an architect" and "NOT FOR CONSTRUCTION". No "stamped", "sealed by", "code approved" or "licensed architect" anywhere.

## The 1 to 1.5 hour promise
The software is not the bottleneck (about 43 ms). The time goes into the human steps:

| Step | Estimate |
|------|----------|
| Site measure | 30–45 min |
| Entering the model | 15–20 min with the live editor |
| Review and TO CONFIRM items | 10–15 min |

These are estimates, not timed field tests. Simple kitchens, baths, decks and roofs fit in 1 to 1.5 hours. Anything with a PE flag can't be final in that window, because the PE letter takes days, so the client quote goes out with a labeled beam allowance.

## Open risks (not fixed)
1. **Garbage in.** The drawings are exactly as good as the field measurements. Nothing yet cross-checks diagonals or photo/laser input.
2. **Structural tables missing.** DCA 6 beam and post tables, Douglas-fir 2x10/2x12 joists, and RCO header tables (R602.7) are not loaded. These are flagged for PE review, never passed.
3. **Frost depth only for City of Columbus.** Other Ohio jurisdictions get a flag.
4. **Egress assumes double-hung windows** (half the height clear). Casements need their own math.
5. **Printer scaling.** The PDF is exact, but "fit to page" printing shrinks it. Sheets carry the "true only at 100%" note; a printed test sheet is still worth doing.
6. **Receptacle, paint and backsplash counts are estimates** and are labeled that way.
7. **Price book is EXAMPLE data.** Real supplier prices and labor rates are needed before any real quote.
8. **Legal wording** follows the Ohio 1–3 family exemption pattern (ORC 4703.18(C), 4733.18(C), 3791.04) but should be reviewed by an Ohio attorney before selling.
9. **No additions, angled walls, curves, second floors or site plans** in v0.1.

## Sample contractor branding (added after the first run)
- Every sheet's title block and the client quote now carry the **sample contractor brand "Joel's Honduran Renovations"**. That includes the logo, navy, sky blue and terracotta colors, and fake contact info marked as sample: a 555 phone number, an example.com email and License # SAMPLE (`samples/contractor.sample.json`).
- The platform credit ("Plans made with / Estimate prepared with Rebuilt Designer") is kept small and separate from the contractor brand.
- New tests check that the brand, logo and sample markings are on every sheet and every client quote, that "Your Company" never appears, and that the app falls back to a neutral brand when none is given.
- One problem came up and was fixed: the full-size logo slowed the build from 17 to 263 ms per project. A trimmed 400 px copy brought it back to about 38 ms.


## Design-review round (2026-11-30, ET)
Applied in full; each item has a test.
- **Client-facing text:** dev strings removed (no "v0.1", "not loaded", "first pass", "Notes source", "[price to add]" and similar). The `DevStrings` test scans every drawing set and client quote, including one with an unpriced item.
- **Single disclaimer:** one line in the title strip per sheet (tested: exactly once per sheet), plus the NOT FOR CONSTRUCTION banner.
- **Plan clarity:** W6 wall tags, a hatched remove-wall symbol, a north arrow, island clearance dims, closing dim chains, collision-avoiding labels, and legends that show only the symbols used.
- **Layout:** plans and the deck section centered including dim bands; 3/32 scale added; type scale with a 6 pt minimum; a faint diagonal DRAFT watermark; a revisions table.
- **Quote as a closing document (2 pages):**
  - estimate # (EST-date-trade-hash), license, valid-until date, plan thumbnail
  - line amounts with item codes matching Q-1 and the internal sheet
  - an Allowances section (beam), a sales tax line ($0, with the OAC 5703-9-14 note)
  - optional add-ons not in the total, with initials boxes
  - 30/40/30 payment schedule, terms, and a client + contractor signature block
- **Roof:** waste factor shown and a Key Quantities table on A-1.
- **Deck:** guard drawn on the open sides, a 36in landing on plan and section, and a rise/run note.
- **Kitchen:** exclusions list plumbing fixtures/faucets/gas and the range hood and its venting.
- **Stair riser max is a jurisdiction setting:**
  - City of Columbus = RCO 2019 R311.7.5.1, 8-1/4in.
  - Unknown jurisdiction or `"riser_rule": "irc"` = IRC 7-3/4in (conservative).
  - Sources: City of Lakewood OH Stairway Design Guidelines (RCO), City of Medina Residential Wood Decks guide (RCO).
  - Ohio BBS shows the 2019 RCO is still the adopted code.

Still open: short dims at chain ends can crowd (e.g. a 0'-8" end piece on the bath); the plan thumbnail is a crop of the A-1/S-1 page, not a separately drawn key plan; true north is not modeled (plan north only).

## 3D model round (2026-11-30, ET): 13 tests
Wall extents equal the plan extents (kitchen and house); wall height 96in and thickness 6-1/2 / 4-1/2in; floor slabs equal room rectangles; every window/door sits at its plan offset and no wall triangle sits in a window hole; the removed-wall ghost spans exactly the removal (24-144in, DEMOWALL); widening the kitchen 1 ft and moving the window 1 ft moves the 3D by exactly 12in; every trade present for kitchen and house; every quote code on a 3D item exists in that job's takeoff; studs 16in o.c., headers and trusses present; wire/pipe/duct runs flagged schematic; deck has ledger, joists, posts, guards, stairs; GLBs parse and pass the Khronos glTF validator with 0 errors; viewer HTML is self-contained (no external scripts); OBJ written; trade scope PDF has a sheet per trade, the schematic disclaimer, and no prices.


## Full-house quote chain (2026-11-30, ET): 16 tests
Class `HouseQuoteChain`. It checks that the three documents are written, that Bath 2 is quoted and in the 3D, that the garage roof is quoted and in the 3D, that kitchen lights, switches, circuits and hookups are priced, that there is one grouped header flag, that the G-1.1 continuation exists, that all 20 divisions and the soft costs are present, that every unit cost is sourced or labelled, that the stack and margin math holds, that the customer total equals the internal price and the draws sum to it, that the customer PDF is leak-clean, that codes match across takeoff, internal, customer and 3D, that $/sf is reported against the sanity range, that allowances, terms and signatures are on the customer quote, and that the scope sheets carry no prices.
