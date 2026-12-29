import asyncio
import json
import sqlite3
from contextlib import closing
from io import BytesIO
from pathlib import Path
from typing import Literal

from fastapi import FastAPI, HTTPException, Response, UploadFile

from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from app import agent
from app.citations import local_pdf
from app.validation import validate_pdf
from ingestion.catalog import export_catalog, open_catalog, save_product
from ingestion.excel import build_from_files, workbook_product, read_catalog, product_tab
from ingestion.extract import extract_pdf

app = FastAPI(title="Rapidflare Catalog")
DATABASE = Path(__file__).resolve().parents[1] / "catalog.db"


STATIC = Path(__file__).parent / "static"
app.mount("/static", StaticFiles(directory=STATIC), name="static")


@app.get("/", include_in_schema=False)
def home():
    return FileResponse(STATIC / "index.html")


@app.get("/architecture", include_in_schema=False)
@app.get("/ingestion", include_in_schema=False)
def walkthrough():
    return FileResponse(STATIC / "walkthrough.html")


@app.get("/database", include_in_schema=False)
def database_browser():
    return FileResponse(STATIC / "database.html")


@app.get("/demo/database")
def database_snapshot(response: Response):
    """Read a consistent snapshot of the local demo catalog."""
    if not DATABASE.is_file():
        raise HTTPException(404, "No catalog available yet")
    response.headers["Cache-Control"] = "no-store"
    with closing(sqlite3.connect(DATABASE.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        db.row_factory = sqlite3.Row
        db.execute("BEGIN")
        return {
            "products": [dict(row) for row in db.execute(
                "SELECT id, name, version, is_active, source_pdf, source_page, uploaded_at, description "
                "FROM products ORDER BY id")],
            "specifications": [dict(row) for row in db.execute(
                "SELECT product_id, category, attribute, raw_value, min_value, max_value, unit, page "
                "FROM specifications ORDER BY product_id, category, attribute")],
        }


@app.get("/demo/datasheets")
def demo_files():
    return sorted(p.name for p in (STATIC.parents[1] / "datasheets").glob("*.pdf")
                  if local_pdf(p.name))


@app.get("/datasheets/{filename}")
def datasheet(filename: str):
    pdf = local_pdf(filename)
    if pdf is None:
        raise HTTPException(404, "Datasheet unavailable")
    return FileResponse(pdf, media_type="application/pdf")


@app.post("/ingest", response_class=Response)
def ingest(files: list[UploadFile]):
    """Convert the selected PDFs to one workbook without changing the shared catalog."""
    valid = []
    failures = {}
    seen = set()
    for file in files:
        name = file.filename
        if not name or name in seen or "\n" in name or "\r" in name:
            raise HTTPException(422, "Each PDF must have a distinct filename.")
        seen.add(name)
        try:
            validate_pdf(file)
            valid.append((name, file.file))
        except HTTPException as error:
            failures[name] = error.detail

    output = BytesIO()
    try:
        count, skipped = build_from_files(valid, output)
    except ValueError as error:
        raise HTTPException(422, "Inconsistent specification categories or units.") from error
    failures.update({name: "Unsupported or duplicate product" for name in skipped})
    if not count:
        raise HTTPException(422, failures or "Select at least one PDF.")
    response = excel_response(output)
    response.headers["X-Product-Count"] = str(count)
    if failures:
        response.headers["X-Skipped-Indices"] = ",".join(
            str(i) for i, file in enumerate(files) if file.filename in failures
        )
    return response


@app.post("/demo/preview")
def preview(files: list[UploadFile]):
    """Run the real batch pipeline and inspect its workbook without updating SQLite."""
    import base64

    response = ingest(files)
    records = read_catalog(BytesIO(response.body))
    return {
        "workbook": base64.b64encode(response.body).decode("ascii"),
        "products": [{"name": product["name"], "tab": product_tab(product),
                      "file": filename, "specs": len(product["specs"])}
                     for filename, product in records],
        "skipped": [files[int(i)].filename for i in
                    response.headers.get("X-Skipped-Indices", "").split(",") if i],
    }


@app.post("/upload")
def upload_pdf(file: UploadFile):
    """Validate one datasheet and save its product and specifications."""
    validate_pdf(file)

    try:
        product = workbook_product(file.filename, extract_pdf(file.file))
    except ValueError as error:
        raise HTTPException(422, "Unsupported datasheet layout") from error

    with open_catalog(DATABASE) as db:
        version, status = save_product(db, file.filename, product)

    return {
        "version": version,
        "status": status,
        "filename": file.filename,
        "size_bytes": file.size,
        "product": product["name"],
        "spec_count": len(product["specs"]),
    }


@app.get("/catalog/download", response_class=Response)
def download_catalog():
    """Download the current catalog as an Excel workbook."""
    if not DATABASE.is_file():
        raise HTTPException(404, "No catalog available yet")

    output = BytesIO()
    export_catalog(DATABASE, output)
    return excel_response(output)


def excel_response(output):
    return Response(
        content=output.getvalue(),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={
            "Content-Disposition": 'attachment; filename="catalog.xlsx"',
            "Cache-Control": "no-store",
        },
    )


class Exchange(BaseModel):
    question: str = Field(max_length=4000)
    answer: str = Field(max_length=8000)


class ChatRequest(BaseModel):
    history: list[Exchange] = Field(default_factory=list, max_length=6)
    question: str = Field(min_length=1, max_length=4000)
    provider: Literal["openai", "gemini", "both"] = "gemini"


@app.post("/chat")
async def chat(request: ChatRequest):
    if not DATABASE.is_file():
        raise HTTPException(404, "No catalog available yet")
    return await agent.chat(request.question, request.provider, request.history)

async def stream_chat(request):
    events = asyncio.Queue()

    async def produce():
        try:
            result = await agent.chat(request.question, request.provider, request.history, events.put_nowait)
            events.put_nowait({"result": result})
        except Exception:
            events.put_nowait({"error": "Chat failed."})

    task = asyncio.create_task(produce())
    try:
        while True:
            event = await events.get()
            yield json.dumps(event) + "\n"
            if "text" not in event:
                break
    finally:
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)


@app.post("/chat/stream")
async def chat_stream(request: ChatRequest):
    if not DATABASE.is_file():
        raise HTTPException(404, "No catalog available yet")
    return StreamingResponse(stream_chat(request), media_type="application/x-ndjson",
                             headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"})
