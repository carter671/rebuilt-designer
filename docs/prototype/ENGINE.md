# Rebuilt Designer: prototype v0.1

One model drives everything: **drawing → takeoff → internal cost quote → branded client quote**. Accuracy comes from code (deterministic geometry in inches). AI is optional and only writes prose notes.

> Example data only. Every price is a placeholder in `samples/pricebook.example.json`. The sample clients and addresses are made up.
> Drawings are prepared by a residential designer, not an architect or engineer. Not for construction.

## Isolation (built so nothing you run today can break)
- **Own folder:** this folder, with its own `.venv`. It reads and writes nothing outside it.
- **Own keys:** only `DS_*` environment variables (see `.env.example`, all placeholders). It never reads `ANTHROPIC_API_KEY`, `OPENAI_API_KEY`, `XAI_API_KEY` or `CLAUDE_*`. A test enforces this.
- **Works with zero AI:** if every model is down, or there are no keys, the template notes are used and the drawings and quotes are identical.
- **Own repo, later:** it will get a new repo of its own, not inside any existing rebuilt-* repo, and it shares no config with the existing Claude tooling.

## Run it
```
.venv/bin/python -m design_studio.cli samples/kitchen_wall_removal.json samples/bath.json samples/deck.json samples/roof.json
.venv/bin/python -m unittest -v tests.test_stress          # 66 stress tests
.venv/bin/python -m design_studio.editor_server            # live editor at http://127.0.0.1:8765 (local only)
```
Output goes to `sample-output/`. For each project you get `-drawings.pdf` (multi-sheet, to scale), `-INTERNAL-cost.pdf` (never sent) and `-client-quote.pdf`, plus PNG previews.

## What's inside
| File | Job |
|------|-----|
| `units.py` | Reads ft-in, inches and metric. Refuses missing or ambiguous values. Warns on feet/inches mix-ups. |
| `model.py` | Intake JSON to a validated model: rooms, openings, removals, bearing, trade data. |
| `geometry.py` | Walls from rooms (shared vs exterior), corners, openings and removals mapped to walls. |
| `trades.py` | Kitchen, bath, deck and roof: takeoff, Ohio RCO 2019 design-aid checks, scope lines. |
| `items.py` | Fixture and door-swing footprints, shared by the drawings and the clash checks. |
| `pricing.py` | Price book to internal quote. The client quote is a whitelist projection. Leak check. Drift and staleness rules. |
| `notes.py` | Optional AI notes (xai, openai and anthropic in order, `DS_*` keys) with template fallback and a hallucination guard. |
| `sheet.py`, `render.py` | 11x8.5 vector sheets: title column, status banner, WHAT'S INCLUDED, TO CONFIRM, view bubbles, true scales, dimension chains, scale bar. |
| `derive.py` | `derive()`: the single entry point used by the CLI, the editor and the tests. |
| `editor_server.py` | Local live editor. Edit the model and the sheet image, checks, takeoff, internal numbers and client quote all update. |

## Patterns reused (read-only) from the existing Claude designer kit
I took layout and wording patterns only. Nothing was copied, run or changed in that kit, and none of its branding was used.
- 11 x 8.5 landscape sheet with a right title column: PROJECT, status banner, WHAT'S INCLUDED ending in NOT included, TO CONFIRM checkboxes, SHEET INDEX, REVISIONS.
- Bottom strip with SHEET / TITLE / DATE / REV / PREPARED BY.
- View bubbles with title, scale and qualifier. The "true only at 100%" scale note.
- Line-weight ladder, slash ticks, and the G/D/A/S/Q sheet order.
- Rules: never invent code values or sizes (flag instead); PE review for structure; hidden conditions become a change order; verify quantities on site.
- An internal cost sheet with OUR COST / CLIENT PRICE / PROFIT / MARGIN / MARKUP and a price source per line, which never goes to the client.
- Editor ideas: live scope and takeoff, Checks list, AI with preview before apply.

## Build roadmap
1. **New repo, now:** `residential-design-studio` as a new private repo (not under any rebuilt-* name). Push this folder as is, with `.env` git-ignored, and set up CI to run `tests/test_stress.py` on every push.
2. **Data:** load DCA 6 beam/post tables, Douglas-fir joists, RCO R602.7 header tables, and frost depths for central Ohio jurisdictions. Each table needs a source citation and a test.
3. **Web app:**
   - Next.js plus a canvas or SVG editor (draw walls, drag openings) on top of the same `derive()`, served by FastAPI.
   - Postgres for projects and price books. S3 for PDFs.
   - The PDF engine stays server-side Python (reportlab).
4. **Field intake:** laser-measure (Bluetooth) or photo import, plus a diagonal cross-check to catch bad measurements.
5. **Quotes:** client e-sign and deposit through its own accounts (new Stripe/PandaDoc accounts, not shared). Price book import from supplier CSVs, with the 60-day staleness rule.
6. **More trades:** additions (foundation, sections, energy, site plan), basements, second floors, angled walls, and 11x17 / match-lined sheets.
7. **Before selling:** an Ohio attorney reviews the disclaimer language, an Ohio PE partner handles flagged items, and a printed-scale check is done on a real plotter.

## Contractor branding
The contractor's brand lives in a JSON file and is passed to `derive(..., brand=...)`. The sample, `samples/contractor.sample.json`, is the fake company **Joel's Honduran Renovations**: its logo is at `assets/joels-logo.jpg`, with a trimmed copy at `assets/joels-logo-trimmed.jpg`, and every contact detail is marked as sample.
- The brand appears in each sheet's title block and in the client quote.
- The platform's own name appears only as a small, separate credit.
- With no brand, the app falls back to a neutral "Your Company (example)".


## Jurisdiction settings
`project.jurisdiction` selects code settings in `design_studio/trades.py` (JURIS).
- City of Columbus uses RCO 2019, with a stair riser max of 8-1/4in (R311.7.5.1).
- Any jurisdiction not set up falls back to IRC conservative (7-3/4in).
- Set `"riser_rule": "irc"` on a project to force 7-3/4in.

## Client quote
2-page estimate and agreement. It has:
- estimate number, license and plan thumbnail
- coded line amounts, allowances and a tax note
- optional add-ons (`addons` in the price book) and a payment schedule (`terms.payment`)
- a signature block

All prices are EXAMPLE data.


## Full-house run (exploratory)
`trade: "house"` (design_studio/house.py) draws a 10-sheet set and a quote for a single-story house. It was built to find gaps; see FULL_HOUSE_RUN.md. Not a supported product type yet.

## 3D model (one model, every trade)
Every `cli` run also writes, from the same geometry as the plans and quote:
- `<job>-3d.glb` (glTF 2.0, metres, Y-up; each item carries trade, type, quote code, phase and info in `extras`) and `<job>-3d.obj/.mtl` (inches, Z-up).
- `<job>-3d-viewer.html`: offline viewer (three.js r147 inlined, ~0.75-2 MB). Orbit, trade layer toggles, Proposed/Existing phase, removed walls ghosted red, section-cut slider, click any item to see its info and quote code. URL options: `?view=iso|sw|nw|top|front`, `hide=Trade,..`, `only=..`, `mode=existing`, `cut=1.6` (m), `pick=<type>`.
- `<job>-3d-elements.csv` and `<job>-trade-scopes.pdf` (one sheet per trade: quantities with codes and how measured, model items, open items; no prices).
- Previews: `tools3d/previews.sh` (headless Chrome, software WebGL) -> `sample-output/preview-3d-*.png`. Validate: `node tools3d/validate.js file.glb`.
Trades: Architecture, Framing (plates, studs 16in o.c., king/jack, sills, headers, beam, trusses), Concrete, Roofing, Electrical, Plumbing, HVAC, Finishes. **MEP routing is schematic design intent, not engineered.**


## Whole-house quote chain
For `trade: house` with the stacked price book (`samples/pricebook.house.EXAMPLE.json`), the CLI writes `-takeoff.pdf`, `-INTERNAL-cost.pdf` and `-client-quote.pdf` (the customer estimate and agreement, with a draw schedule and signatures), plus scope sheets by division. See FULL_HOUSE_QUOTE.md for totals, sources and gaps. All prices are EXAMPLE data.
