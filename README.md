# Rapidflare product catalog

[Open the generated Excel catalog](catalog.xlsx) · 20 products · 25 source pages · 466 specifications

[Sales Demo Pack](DEMO_PACK.md) · [Extraction code](ingestion/extract.py) · [Workbook generator](ingestion/excel.py)

The catalog helps customers shortlist hardware by measurable requirements and gives Sales a page reference for checking each answer. To inspect the submitted data without the source PDFs, open the workbook or follow the [local demo instructions](#optional-demo).

## Reproduce the workbook

Use Python 3.9.6 (tested) or a compatible newer version. Extract the supplied `fde-datasheets.zip` so that the 20 PDFs sit directly under `datasheets/`. The PDFs are excluded from the repository.

From the repository root, run the following commands on macOS or Linux.

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements-ingestion.txt
python -m ingestion.excel
```

The final command produces [catalog.xlsx](catalog.xlsx) in one pass. It needs no API key, database, model or running server. Run it on a clean input folder. A failed PDF is reported by filename and the command exits nonzero. If some products succeed the output is partial. If none succeed, an existing workbook remains untouched. A duplicate product name in a batch is flagged and the first file in filename order is retained.

## Workflow

```mermaid
flowchart LR
    A[Datasheet PDFs] --> B[Read text and tables with pdfplumber]
    B --> C[Check names and labels, parse numbers and ranges]
    C --> D[Write one Excel catalog with openpyxl]
    D --> E[Verify cell values against JSON]
    E --> F[SQLite product and specification tables]
    G[Customer question] --> H[Gemini agent]
    H --> I[Read-only retrieval tool]
    I --> F
    F --> J[Relevant values and page references]
    J --> H
    H --> K[Answer with citations]
```

The ingestion deliverable ends at Excel. SQLite indexes the workbook for filtering and versioned lookups. Gemini runs only at question time.

## Reading the catalog

One row per product makes side-by-side comparisons and Excel filters practical. Separate tabs reduce empty cells because modules and complete systems expose different interfaces. I kept all reported fields so buyers can check less common constraints such as certifications, connector types and operating conditions.

Each product has one row. Device Type containing “module” or “kit” selects **Modules** or **Kits**, respectively, ignoring case. Other reported types get their own tabs. Only when Device Type is missing do we check for any reported partner program and use **Partner Programs**. The fallback is **Other**.

Each tab includes all attributes reported in that category. Partner Programs appears in column C when present. Remaining fields are ordered by coverage (all, at least half, then fewer than half). Product names, specification counts and filterable headings stay visible while scrolling. Specs counts each attribute once, including ranges split across two columns. The final columns hold the filename, opening description and specification source mapping.

- Capacity values in MB and TB convert to decimal GB before export (1 GB = 1,000 MB and 1 TB = 1,000 GB). Numeric columns use units in headers and separate minimum and maximum values for ranges. Text stays as supplied. N/A without a JSON entry indicates missing data. An explicit zero or N/A remains visible.
- Standard and Super mode are separate. For example, the Jetson Orin NX 16GB lists 100 TOPS at a 10–25 W envelope and 157 TOPS in Super mode at 10–40 W. The maximum performance and minimum wattage are not guaranteed to occur together. Check precision and sparsity before comparing performance.
- Source PDF identifies the file. Spec sources (JSON) maps each original attribute label to its page, category and raw value. Keep this column intact for reimport. Product names and descriptions come from page 1.

## Optional demo

Activate the virtual environment above. Install the full dependencies with `python -m pip install -r requirements.txt`. To rebuild the query database from the workbook alone, run the following command with a fresh database path.

```sh
python -m ingestion.catalog --from-excel catalog.xlsx --database catalog.db
```

An existing database retains prior versions and products absent from the workbook. For chat, set `GEMINI_API_KEY` in a local `.env` file using [.env.example](.env.example) as a template. Chat sends questions, recent conversation history and retrieved evidence to Gemini. Start the app with `python -m uvicorn app.main:app` and open [the local demo](http://127.0.0.1:8000/). Keep source PDFs under their original filenames in `datasheets/` for clickable page links. The local demo has no authentication and writes chat traces to `logs/`.

- Explore [architecture](http://127.0.0.1:8000/architecture), [batch ingestion](http://127.0.0.1:8000/ingestion) and the [read-only database browser](http://127.0.0.1:8000/database). These pages work without a Gemini key. The database browser exposes all versions. Keep the server local.
- **Upload PDF → Download Excel from selected PDFs** calls `POST /ingest` with repeated `files` fields. This returns only the selected batch and leaves SQLite unchanged. Check file statuses for skipped inputs.
- **Update shared catalog** sends each file to `POST /upload`. It passes through an in-memory workbook before updating SQLite. An exact product name identifies a product. Changed specs or descriptions create a new active version.
- **Download catalog** exports all active SQLite products, including later uploads. It does not overwrite the submitted workbook. The web upload does not archive original PDFs.
- Run `python -m pytest -q` for automated tests. Include the supplied PDFs to exercise the full round trip.

## Review and limitations

I compared the supplied pages with the extracted catalog and checked that the workbook restored all 20 products and 466 specifications, including units, numeric bounds and page references. This checks transcription, not manufacturer claims. Of the 466 values, 219 are single numbers, 23 are ranges and 224 are text or complex measurements.

The review surfaced three practical issues.

1. Some claims appear only in descriptions. The IGX T5000 introduction distinguishes it from the Jetson T5000 and states its discrete GPU limitation. Preserving the introduction lets the agent answer compatibility questions.
2. Partner Programs still spans many columns because systems vary in their interfaces.
3. An exact product name is adequate for this set. At scale I would use manufacturer and part number, retain revision-specific PDFs, and validate changes against the previous revision.

The extractor expects selectable text, a first-line name, a Specifications heading and a three-column table on each page. It reads the largest detected table per page. Extra tables, merged variants, unexpected headers or scans can lead to missing data or rejection. A Raspberry Pi Pico datasheet failed the heading check in a separate layout test. Complex dimensions, qualified humidity ratings and shock conditions remain text.

For additional manufacturers I would identify layouts by header patterns, route known layouts to tested parsers, and queue unknown ones for human review. I would track extraction coverage, duplicate identifiers, unit changes and failed imports by supplier. An LLM could help an engineer propose field mappings and interpret footnotes during onboarding. The running PDF-to-Excel pipeline uses deterministic rules only.


## Agent evaluation

I tested lookup, filtering, comparison, recommendations and missing information across 15 questions. In one run, the model claimed a bandwidth increase even though both retrieved values were 204.8 GB/s. I tightened the evidence instructions and stopped replaying draft answers from tool requests. The [five rehearsal answers](DEMO_PACK.md) are examples from a live chat. Model output can vary. Page references help reviewers check claims, but a valid citation ID alone cannot establish accuracy.

For a larger deployment I would run regression checks on numeric claims and citations after each catalog or prompt change. I would also review proposed revisions before activation because upload order alone cannot establish which datasheet is authoritative.
