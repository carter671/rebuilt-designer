# Rebuilt Designer

A multi-user web app for residential contractors. One project model drives a dimensioned plan, a takeoff, an internal cost sheet, a client quote, per-trade scope sheets, and a 3D model. Quantities and prices come from the deterministic geometry engine in `design_studio/`. The app does not call an AI vendor unless you turn that option on, and AI is only allowed to write prose.

Kitchen, bath, wall removal, deck, and roofing are the working trades. A full-house ranch is included as an exploratory sample. Additions are refused on purpose.

Drawings are prepared by a residential designer, not an architect or engineer. Not for construction. Prices in the sample books are placeholders.

## Run it with Docker

```bash
docker compose up --build
```

Open http://127.0.0.1:3000

- Email: `joel@joels.example`
- Password: `demo1234`

The demo company is **Joel's Honduran Renovations** (fictional). Its logo, colors, license, and both example price books are loaded with five sample jobs: kitchen wall removal, bath, deck, roof, and the ranch house.

Postgres data lives in the `pgdata` volume. Exported PDFs and uploaded logos live in the `data` volume.

## Run it without Docker

Requirements: Python 3.12, Node 22, Postgres 16, Poppler (`pdftoppm`, optional, for plan thumbnails).

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
cd tools3d && npm ci --omit=dev && cd ..

cp .env.example .env
export DATABASE_URL=postgresql+psycopg://rebuilt:rebuilt@127.0.0.1:5432/rebuilt
export DS_AI_OFF=1

.venv/bin/uvicorn api.app.main:app --host 127.0.0.1 --port 8000
```

In another shell:

```bash
cd web
npm install
API_INTERNAL_URL=http://127.0.0.1:8000 npm run dev
```

Open http://127.0.0.1:3000 and sign in with the demo account above. The API creates the company and sample projects on first start.

## What you can do

- Sign in, or register another company. Owners edit the brand (logo, colors, license, contact), the remodel price book, labor rate, markup, and the house overhead / profit / contingency. They can add teammates. Members can run jobs but cannot change the book.
- Job list and a board: on hold, estimating, ready, out for signature, signed.
- New project wizard for kitchen, bath, deck, roof, or the exploratory house. It starts from that trade's example model, then you rename the client and address.
- Plan editor: drag the east (navy) or north (green) handle to resize a room, drag openings, cabinets, and the island, or type a width in feet. Door, window, cabinet, and wall-removal tools drop onto a wall. Deck and roof edges resize the same way. Every accepted edit re-runs `derive()`. The takeoff, internal cost, and client quote all move together. A failing code check holds the client quote as **DRAFT**.
- 3D viewer on the same model: trade layers, proposed / existing, click an item to read its trade, type, and quote code. MEP is marked schematic.
- Code checks, with engineer flags grouped.
- Exports: plan set PDF, takeoff PDF, takeoff CSV, internal cost PDF, client quote PDF, trade scope PDFs, GLB, 3D element CSV.
- Share link: the client sees the quote and can type a signature. The time is stored. There is no payment. A draft cannot be signed, and a signed job is locked.

Internal cost, markup, margin, labor rate, and unit cost are not on the share page or in the client PDF. The internal tab and the internal PDF are labeled do-not-send and require a signed-in user of that company.

## Tests

```bash
.venv/bin/python -m unittest tests.test_stress    # geometry engine, 114 tests
.venv/bin/pytest                                   # API, including client-leak checks
npx playwright test                                # needs the app on :3000 and Playwright chromium
```

`tests/test_stress.py` is the engine's own suite and should stay green. `api/tests/test_leaks.py` runs that same leak check against client PDFs and share JSON, and it refuses a planted internal dollar amount.

## Optional AI notes

Off by default (`DS_AI_OFF=1`). The engine in `design_studio/notes.py` can call xAI, OpenAI, or Anthropic with `DS_XAI_API_KEY`, `DS_OPENAI_API_KEY`, and `DS_ANTHROPIC_API_KEY` only. It never reads `ANTHROPIC_API_KEY`, `OPENAI_API_KEY`, `XAI_API_KEY`, or `CLAUDE_*`. If every provider fails, template notes are used and the drawings do not change. The guard drops any note that adds a number, a member size, or a code section the engine did not cite. AI cannot change quantities or prices.

## Layout

| Path | Role |
|---|---|
| `design_studio/` | Geometry engine. Do not bypass `derive()`. |
| `tests/test_stress.py` | Engine tests. |
| `samples/`, `assets/` | Example projects, price books, demo logo. |
| `api/` | FastAPI: accounts, companies, projects, exports, share links. |
| `web/` | Next.js app. |
| `docs/prototype/` | Notes from the prototype runs. |
| `tools3d/` | glTF validator used by the engine tests and the offline viewer HTML. |

## Not built yet

- Payments, deposits, and email delivery of the quote.
- Additions, angled walls, 11x17 sheets. A project can carry more than one story: the editor switches floors, and the 3D view stacks them. The house pricer still prices a single story.
- DCA 6 beam and joist tables, and RCO header sizing. Those stay PE flags.
- Laser or photo measure, and a diagonal check on field dimensions.
- Supplier CSV import. The price book is edited in the company screen; every figure in the samples is still an example.
- A separate whole-house editor. The ranch can be resized, but it is still the exploratory model described in `docs/prototype/FULL_HOUSE_RUN.md`.

Do not deploy this from the repo as-is. It is a local app, the demo login is public in this README, and the JWT secret in `.env.example` is a placeholder.

## Load the 111 E Hocking as-built

`samples/111-e-hocking-asbuilt.json` is the Dec 4 as-built, converted from genome 0.2. A brand-new database gets it with the other samples. An existing database is left alone. To add it there, post it as a new project (this does not update or delete anything already saved):

```bash
python -m design_studio.genome_import --load samples/111-e-hocking-asbuilt.json \
  --base-url http://127.0.0.1:8000 \
  --email joel@joels.example --password demo1234
```

Open the printed `/projects/<id>` URL and use the floor buttons (Basement, First floor, Second floor). The same command works against a deployed instance: set `--base-url` to that instance's API and sign in as a user on it. It only creates a project. It does not write to any other project.

To convert a genome file yourself:

```bash
python -m design_studio.genome_import path/to/model.genome.json -o project.json \
  --name "Project name" --client "Client"
```
