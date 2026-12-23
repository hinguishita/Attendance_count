"""Sabha attendance: FastAPI backend. Run: uvicorn main:app --host 0.0.0.0 --port 8000"""
import csv
import io
import os
import re
from datetime import date as Date, timedelta
from pathlib import Path

from fastapi import Depends, FastAPI, File, Header, HTTPException, UploadFile
from fastapi.responses import FileResponse
from openpyxl import load_workbook
from pydantic import BaseModel
from sqlalchemy import (Boolean, Column, Date as SqlDate, ForeignKey, Integer, String,
                        create_engine, delete, func, inspect, select, text)
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, declarative_base

HERE = Path(__file__).parent
DB_URL = os.getenv("DATABASE_URL", f"sqlite:///{HERE / 'sabha.db'}")
PIN = os.getenv("APP_PIN", "")  # optional shared PIN for volunteers
# Hosts give "postgresql://..."; SQLAlchemy needs the driver name as well
DB_URL = re.sub(r"^postgres(ql)?://", "postgresql+psycopg://", DB_URL)

DB_URL = re.sub(r"^mysql://", "mysql+pymysql://", DB_URL)
engine = create_engine(DB_URL, pool_pre_ping=True)  # reconnect after idle sleep
Base = declarative_base()


class Devotee(Base):
    __tablename__ = "devotees"
    id = Column(Integer, primary_key=True)
    name = Column(String(80), nullable=False)
    key = Column(String(160), nullable=False, unique=True)  # lowercase name, blocks duplicates
    active = Column(Boolean, nullable=False, default=True)  # removed names keep their history
    source = Column(String(16), nullable=False, default="manual")


class Attendance(Base):
    __tablename__ = "attendance"
    day = Column(SqlDate, primary_key=True)
    devotee_id = Column(ForeignKey("devotees.id"), primary_key=True)


class Guests(Base):
    __tablename__ = "guests"
    day = Column(SqlDate, primary_key=True)
    count = Column(Integer, nullable=False, default=0)


Base.metadata.create_all(engine)
if "source" not in {column["name"] for column in inspect(engine).get_columns("devotees")}:
    with engine.begin() as connection:
        connection.execute(text(
            "ALTER TABLE devotees ADD COLUMN source VARCHAR(16) NOT NULL DEFAULT 'manual'"
        ))


def get_db():
    with Session(engine) as db:
        yield db


def check_pin(x_pin: str = Header("")):
    if PIN and x_pin != PIN:
        raise HTTPException(401, "Wrong PIN")


app = FastAPI(title="Sabha Attendance")
api = {"dependencies": [Depends(check_pin)]}


def add_names(db: Session, names, source: str = "manual") -> int:
    """Add new names, re-activate removed ones, skip duplicates."""
    have = {d.key: d for d in db.scalars(select(Devotee))}
    added = 0
    for raw in names:
        name = " ".join(str(raw or "").split())[:80]
        if not name:
            continue
        key = name.lower()
        if key not in have:
            have[key] = Devotee(name=name, key=key, active=True, source=source)
            db.add(have[key])
            added += 1
        elif not have[key].active:
            have[key].active = True
            have[key].source = source
            added += 1
        elif source == "manual" and have[key].source == "excel":
            have[key].source = "manual"
    db.commit()
    return added


@app.get("/")
def home():
    return FileResponse(HERE / "static" / "index.html")


@app.get("/api/devotees", **api)
def devotees(q: str = "", db: Session = Depends(get_db)):
    query = select(Devotee).where(Devotee.active).order_by(Devotee.key)
    if q:
        query = query.where(Devotee.key.contains(q.lower(), autoescape=True))
    return [{"id": d.id, "name": d.name} for d in db.scalars(query)]


class NewDevotee(BaseModel):
    name: str


@app.post("/api/devotees", **api)
def create_devotee(body: NewDevotee, db: Session = Depends(get_db)):
    add_names(db, [body.name])
    key = " ".join(body.name.split())[:80].lower()
    d = db.scalar(select(Devotee).where(Devotee.key == key))
    if not d:
        raise HTTPException(400, "Name is empty")
    return {"id": d.id, "name": d.name}


@app.delete("/api/devotees/imported", **api)
def delete_imported_devotees(db: Session = Depends(get_db)):
    ids = list(db.scalars(select(Devotee.id).where(Devotee.source == "excel")))
    if ids:
        db.execute(delete(Attendance).where(Attendance.devotee_id.in_(ids)))
        db.execute(delete(Devotee).where(Devotee.id.in_(ids)))
        db.commit()
    return {"deleted": len(ids)}


@app.delete("/api/devotees/{devotee_id}", **api)
def remove_devotee(devotee_id: int, db: Session = Depends(get_db)):
    d = db.get(Devotee, devotee_id)
    if d:
        d.active = False
        db.commit()
    return {"ok": True}


def read_rows(filename: str, data: bytes):
    try:
        if filename.lower().endswith(".csv"):
            rows = list(csv.reader(io.StringIO(data.decode("utf-8-sig"))))
        elif filename.lower().endswith(".xlsx"):
            book = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
            rows = [list(r) for r in book.worksheets[0].iter_rows(values_only=True)]
        else:
            raise HTTPException(400, "Please upload an .xlsx or .csv file")
    except HTTPException:
        raise
    except Exception:
        raise HTTPException(400, "Could not read this file")
    rows = [["" if v is None else str(v).strip() for v in r] for r in rows]
    return [r for r in rows if any(r)]


@app.post("/api/upload", **api)
def upload(file: UploadFile = File(...), column: int = -1, commit: bool = False,
           db: Session = Depends(get_db)):
    rows = read_rows(file.filename or "", file.file.read())
    if not rows:
        raise HTTPException(400, "The first sheet is empty")
    width = max(len(r) for r in rows)
    first = rows[0] + [""] * (width - len(rows[0]))
    found = next((i for i, v in enumerate(first) if re.search("name|naam|नाम|નામ", v, re.I)), -1)
    has_header = found >= 0 or any(re.match(r"(sr|s\.? ?no|no|mobile|phone|id)\b", v, re.I) for v in first)
    if not 0 <= column < width:
        column = found
    if column < 0:  # no "name" header: take the column with the most text
        column = max(range(width), key=lambda i: sum(
            len(r) > i and sum(c.isalpha() for c in r[i]) >= 2 for r in rows))
    names = [r[column] for r in rows[1 if has_header else 0:] if len(r) > column and r[column]]
    if commit:
        return {"added": add_names(db, names, source="excel")}
    columns = [first[i] if has_header and first[i] else f"Column {i + 1}" for i in range(width)]
    return {"columns": columns, "column": column, "preview": names[:4], "count": len(names)}


def day_summary(db: Session, day: Date):
    ids = list(db.scalars(select(Attendance.devotee_id).where(Attendance.day == day)))
    g = db.get(Guests, day)
    guests = g.count if g else 0
    return {"present": ids, "guests": guests, "total": len(ids) + guests}


@app.get("/api/attendance/{day}", **api)
def attendance(day: Date, db: Session = Depends(get_db)):
    return day_summary(db, day)


@app.put("/api/attendance/{day}/{devotee_id}", **api)
def mark(day: Date, devotee_id: int, db: Session = Depends(get_db)):
    if not db.get(Devotee, devotee_id):
        raise HTTPException(404, "Devotee not found")
    try:
        db.merge(Attendance(day=day, devotee_id=devotee_id))
        db.commit()
    except IntegrityError:  # two volunteers tapped the same name together
        db.rollback()
    return day_summary(db, day)


@app.delete("/api/attendance/{day}/{devotee_id}", **api)
def unmark(day: Date, devotee_id: int, db: Session = Depends(get_db)):
    row = db.get(Attendance, (day, devotee_id))
    if row:
        db.delete(row)
        db.commit()
    return day_summary(db, day)


@app.post("/api/guests/{day}", **api)
def guests(day: Date, delta: int, db: Session = Depends(get_db)):
    if delta not in (-1, 1):
        raise HTTPException(400, "delta must be 1 or -1")
    if not db.get(Guests, day):
        try:
            db.add(Guests(day=day, count=0))
            db.commit()
        except IntegrityError:
            db.rollback()
    query = db.query(Guests).filter(Guests.day == day)
    if delta < 0:
        query = query.filter(Guests.count > 0)
    query.update({Guests.count: Guests.count + delta})  # atomic in the database
    db.commit()
    return day_summary(db, day)


@app.get("/api/history", **api)
def history(db: Session = Depends(get_db)):
    today = Date.today()
    coming = today + timedelta(days=(6 - today.weekday()) % 7)
    days = [coming - timedelta(weeks=i) for i in range(12)]
    named = dict(db.execute(select(Attendance.day, func.count()).where(Attendance.day.in_(days))
                            .group_by(Attendance.day)).all())
    extra = dict(db.execute(select(Guests.day, Guests.count).where(Guests.day.in_(days))).all())
    return [{"day": d.isoformat(), "total": named.get(d, 0) + extra.get(d, 0)} for d in days]
