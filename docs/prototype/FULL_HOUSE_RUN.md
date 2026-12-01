# Full-house run: new 3 bed / 2 bath ranch, about 1,500 sf (Columbus, OH)

Run on 2026-11-30 (ET). This is an EXAMPLE project; all prices are placeholders.
The goal was to find gaps, not to build a house engine.

## What was attempted and what came out

**Input.** [samples/house_ranch.json](samples/house_ranch.json) describes:
- 10 rooms: 3 bedrooms, 2 baths, hall, laundry, linen/mech, an open kitchen/living/dining room and a 2-car garage
- 20 openings
- a kitchen with an island, and the primary bath fixtures
- a 6:12 gable roof on a slab foundation

**App changes, kept thin.**
- New file: [design_studio/house.py](design_studio/house.py), a `house` trade.
- Wired into `model.py` and `derive.py`.
- Example price book: [samples/pricebook.house.EXAMPLE.json](samples/pricebook.house.EXAMPLE.json).

**Output.** All files are in `sample-output/`:
- `house_ranch-drawings.pdf`, 10 sheets:
  - G-1 cover / code checks
  - S-1 foundation plan
  - A-1 floor plan
  - A-2 roof plan
  - A-3 front + rear elevations
  - A-3.1 side elevations
  - A-4 wall section
  - E-1 electrical + plumbing layout
  - A-5 door + window schedules
  - Q-1 takeoff
- `house_ranch-INTERNAL-cost.pdf`
- `house_ranch-client-quote.pdf` (3 pages, Joel's branding)
- Previews: `preview-house-{G1,S1,A1,A3,A4,E1,A5,quote}.png`

**Timing (measured).**
- Model derive: 3 ms.
- All PDFs plus PNG previews: about 1.5 s.
- The time that matters is entry. Typing 10 rooms and 20 openings as JSON is slow and error-prone (my estimate: 1 to 2 hours for a contractor, and there's no whole-house editor).
- The app caught one entry mistake: the vanity overlapped the shower.

**Quote.** $241,602, about $155/sf. These are EXAMPLE placeholder prices, not a budget. Section (d) lists what's missing.

**What worked:**
- The wall graph from rooms.
- Egress windows found in all 3 bedrooms.
- Bedroom area and least-dimension checks.
- Hall width check.
- Light (glazing) checks.
- Garage door and separation checks.
- Frost depth.
- Roof quantities, kitchen cabinets, door/window schedules, and the takeoff-to-quote reconciliation (client = internal within $1).
- The one-model idea held: every sheet and the quote read the same model.

## (a) App bugs found

| # | Bug | Status |
|---|---|---|
| 1 | **T-junction walls were drawn and counted as exterior.** Where a partition meets the hall wall, a 4.5in sliver became a 6.5in "exterior" wall (12 slivers on this plan). | **Fixed** in `geometry.py`, with a test |
| 2 | The cover sheet can't hold 50+ checks. About half were cut off with no continuation sheet. | Open (S) |
| 3 | **Header-check noise:**<br>• 20 "header size per RCO Table R602.7(1) or PE" flags, one per opening.<br>• Interior partitions default to bearing "unknown", which is wrong for a truss roof.<br>• The full-width hall cased opening is falsely flagged "too close to a corner". | Open (S) |
| 4 | Wall tags (W1, W2...) and window schedule tags (W1, W2...) use the same letter and conflict. | Open (S) |
| 5 | **Exterior wall length over-counted:** 221.6 lf vs 216.8 lf outside perimeter (+2%). Corner extensions are counted on both pieces. Footing, frost wall, framing and sheathing all inherit the error. | Open (S) |
| 6 | **Receptacle and GFCI counts are skewed.** Room "use" comes from the name, so the whole open kitchen/living/dining room and the garage were treated as wet: 12 standard vs 30 GFCI. | Open (S) |
| 7 | **Client quote:**<br>• RECEPT shows as "Countertop receptacles (GFCI)" on a house.<br>• The thumbnail picks the foundation plan instead of the floor plan.<br>• The footer said "page 1 of 2" on a 3-page quote.<br>• "sheet" units showed no quantity. | Footer and quantity **fixed**; label and thumbnail open (S) |
| 8 | **Wall section labels run into the title column**, and the truss chord line overruns the field. | Open (S) |
| 9 | **The quote stays "ready" with 20+ ENGINEER flags open** (truss, energy, HVAC). For new construction those should hold it as DRAFT. | Open (S) |
| 10 | **Bath trade only allows one bath.** Bath 2 has no fixtures drawn or priced; the vanity, shower valve and wall tile are missing from the house quote. | Open (M) |

### 3D model findings (added after the 3D round)
- Garage roof is not modeled: the 3D shows the garage open to the sky, which matches the quote having no garage roofing (needs combined/intersecting roofs).
- Bath 2 is empty in 3D because the bath intake supports one room; it is also missing from the quote.
- Trusses are illustrative Fink webs; real design is by the truss manufacturer.
- Stud layout is a plain 16in grid: no corner/T backing, cripples, blocking or fire blocking; header sizes are not computed.
- MEP is schematic: no vents, DWV slopes, duct sizes or circuit grouping.
- Kitchen scope sheets expose quote gaps: lights, switch, wire, sink/DW hookups and plumbing are in the 3D but not priced (matches the kitchen exclusions, but subs will ask).

## (b) Missing features (S = under 1 day, M = 1-5 days, L = 1-4+ weeks)

| Feature | Why it's needed | Effort |
|---|---|---|
| **Larger sheets (11x17, 24x36) and 1/8" or 1/4" plans** | On 11x8.5 the house only fits at 1/16". Dims, tags and labels overlap and can't be read, and Columbus asks for plans at 1/8" = 1'-0". 4 elevations didn't fit on one sheet even at 1/16". | M |
| Match-lines / enlarged plans (kitchen, baths) | Readable detail at a usable scale | M |
| Whole-house editor (draw rooms, drag openings) | JSON entry is the real time cost | L |
| Multi-zone room use (kitchen vs living in one open room), closets and storage room types | Electrical counts, finishes, bedroom marketability | M |
| Circulation / adjacency checks (primary bath off the hall, closet access) | Plan quality; the app can't tell a bad layout | M |
| Combined roofs (garage ridge, valleys, intersecting gables, hips on L-shapes) | The garage roof wasn't modeled; elevations show a placeholder | L |
| Real elevations: doors, trim, grade, roof overhang returns, materials | The current elevations are box outlines | M |
| Foundation options: crawl space, basement, stepped footings, interior bearing, garage step-down | Only slab-on-grade is drawn | M |
| Header and beam sizing from RCO Table R602.7(1) (and girder tables) | Stop flagging every opening for a PE | M |
| HVAC plan (equipment, duct trunk and registers) | Columbus asks for HVAC, electrical and plumbing plans | L |
| Electrical plan with circuits, switches, panel schedule | The current E-1 is a symbol layout only | M |
| Plumbing riser / DWV isometric | Plumber and permit review | L |
| Site / plot plan with setbacks | Columbus requires a plot plan with dims to property lines | M (needs survey input) |
| Energy compliance inputs (R-values, U-factors) feeding a REScheck export | Plans must match the REScheck inputs | M |
| Multi-page cover / code summary and a code-summary block | Columbus checklist asks for a sheet index and code summary on sheet 1 | S |
| Gable-end wall area, garage wall finish rules, deducted openings | Takeoff accuracy (see d) | S |

## (c) Needs a licensed pro, the city or a manufacturer (new construction, Columbus)

| Item | Who | Source |
|---|---|---|
| Plan review and permit for a new 1-family dwelling. Plans need a site plot plan, every floor plan, HVAC, electrical and plumbing layouts, and the energy-compliance method. | City of Columbus Building & Zoning Services | [Columbus 1-2-3 family plan requirements](https://www.columbus.gov/Business-Development/Get-a-Permit/1-2-and-3-Family-Residential-Plans); [BZS FAQ](https://www.columbus.gov/Business-Development/Building-Zoning-Services/Frequently-Asked-Questions) |
| Who may draw: Ohio lets non-architects prepare plans for 1-, 2- and 3-family homes. The app's drafts can go to plan review this way, but structural items need a PE where the code calls for design. | Designer / PE | ORC 4703.18(C), 3791.04 |
| Energy code compliance (prescriptive, or REScheck report + certificate matching the plans) | Designer / energy rater | [Ohio BBS residential energy compliance methods](https://dam.assets.ohio.gov/image/upload/com.ohio.gov/documents/EnergyCodeComplianceMethods-Residential-2019Jul.pdf); RCO Ch. 11 |
| Roof truss design drawings | Truss manufacturer's engineer | RCO R802.10.1 |
| Beams, girders and any non-prescriptive framing; footings if soils are poor | Ohio PE | RCO R301.1.3, R403.1 |
| Site survey, plot plan, setbacks, lot coverage, driveway | Surveyor + Columbus zoning review | Columbus Zoning Code (Title 33); Columbus plan requirements (above) |
| Water and sewer taps, capacity charges, front-footage charges | Columbus Dept. of Public Utilities | [Water connection charges (eff. 4/1/2026)](https://www.columbus.gov/files/sharedassets/city/v/3/utilities/contractors/water-service-connection-charges.pdf); [Sanitary sewer service](https://www.columbus.gov/Services/Columbus-Water-Power/About-Columbus-Water-Power/Obtaining-Service/Obtaining-Sanitary-Sewer-Service) |
| HVAC load and duct design (Manual J/S/D) | HVAC contractor | RCO M1401.3 |
| Electrical and plumbing design and permits | Licensed electrician and plumber | Columbus trade permits |

## (d) Quote accuracy gaps for a whole-house budget

**Missing from the quote entirely:**
- **City fees.** For a standard 3/4in tap inside Columbus, the city lists:
  - water: $1,406 system capacity, $397 meter, $22/lf of front footage
  - sewer: $85 permit fee, $45/lf of front footage
  - sewer capacity: $3,892 on one city page and $3,044 on another (see the sewer links above)
  - That comes to roughly $4,900 to $5,800 plus front footage (source: the links in (c)).
- Building permit and plan review fees.
- Driveway, flatwork, landscaping, utility trenching, temporary power and toilet, builder's risk insurance, supervision and overhead.
- Appliances (offered only as an option).

**Under-counted:**
- Garage roof (about 600 sf not modeled).
- Gable-end sheathing and siding.
- Second bath fixtures, vanity, tile and shower valve.
- Lighting fixtures and interior trim beyond base and casing.

**Over-counted:**
- Exterior wall lf (+2%, bug 5).
- Drywall on unfinished garage exterior walls.
- GFCI count (bug 6).

**Unsupported unit prices:**
- Every house line in the price book is a placeholder, and the HVAC and site prep allowances are guesses.
- A real budget needs supplier and sub quotes (framing package, trusses, windows, HVAC, electrical, plumbing, concrete).

**No contingency, schedule-driven costs or escalation:** the quote has no contingency line, and nothing for general conditions or the cost of time (a new build runs months).

**Net:** the takeoff structure is useful for a builder's first pass. Treat the dollar total as a demo, not a budget.

## Niche recommendation

This ranking is my judgment from this run and the earlier stress test. Market size is qualitative and not sourced.

| Rank | Job type | Works today? | Build effort to "good" | Market (qualitative) |
|---|---|---|---|---|
| 1 | **Kitchen + bath remodels, incl. wall removal** | Yes: plans, elevations, checks, coded quote | S (polish) | Large, frequent, quote-driven |
| 2 | **Decks** | Yes: framing, section, stairs, guards | M (load DCA 6 beam/post tables) | Medium, seasonal, permit always needed |
| 3 | **Roof replacement quotes** | Yes (quote-first; drawings rarely needed) | S | Large volume, price-competitive |
| 4 | Basement finish / interior re-layout | Partly (rooms, egress, electrical counts) | M | Medium |
| 5 | Garages and room additions | No: needs foundation, roof tie-in, bigger sheets | L | Medium, higher ticket |
| 6 | **Full new houses** | Only as a rough demo (this run) | L to XL: big sheets, combined roofs, MEP plans, site plan, energy, editor | Builders mostly use plan services/architects; far off |

**Recommendation.** Niche down to remodel quoting: kitchens, baths, wall removals and decks, with roof quotes as an easy add-on.
- In these jobs the app already turns field measurements into a permit-grade-looking plan and a reconciled quote in minutes.
- New houses need sheet size, MEP plans, site plans, energy compliance and combined roofs first. That's weeks of work per item, so it belongs on the roadmap, not in the launch.
