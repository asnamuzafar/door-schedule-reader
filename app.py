"""Web page for the door schedule reader.   uvicorn app:app --reload"""
import base64
from pathlib import Path
import cv2, numpy as np
from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from reader.fields import FIELDS, clean
from reader.pipeline import CannotRead, read
from reader.rules import check

app = FastAPI(title="Door Schedule Reader")
HERE = Path(__file__).parent
MAX_BYTES = 12_000_000


def read_schedule_image(img):
    out = read(img); table = out.pop("table"); s = min(1, 1800 / table.shape[1])  # the picture sent back does not need full size
    _, jpg = cv2.imencode(".jpg", cv2.resize(table, None, fx=s, fy=s, interpolation=cv2.INTER_AREA), [cv2.IMWRITE_JPEG_QUALITY, 80])
    out.update(fields=FIELDS, width=table.shape[1], height=table.shape[0], image="data:image/jpeg;base64," + base64.b64encode(jpg).decode())
    return out


@app.post("/read")
def read_schedule(file: UploadFile = File(...)):
    data = file.file.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES: raise HTTPException(413, "That image is too large. Please keep it under 12 MB.")
    img = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR)
    if img is None: raise HTTPException(400, "That file is not an image I can open.")
    if max(img.shape[:2]) > 4000:
        s = 4000 / max(img.shape[:2]); img = cv2.resize(img, None, fx=s, fy=s, interpolation=cv2.INTER_AREA)
    try: return read_schedule_image(img)
    except CannotRead: raise HTTPException(422, "I could not find a door schedule in this picture. Try cropping it to one table, or a sharper picture.")


class Rows(BaseModel):
    rows: list[dict[str, str | None]]


@app.post("/check")
def check_rows(body: Rows):
    """Clean what a person typed, then run the rules again."""
    rows = [{f: clean(f, r.get(f) or "") for f in FIELDS} for r in body.rows[:300]]
    return {"rows": rows, "problems": check(rows)}


@app.get("/")
def home(): return FileResponse(HERE / "static/index.html")


app.mount("/samples", StaticFiles(directory=HERE / "samples"), name="samples")
