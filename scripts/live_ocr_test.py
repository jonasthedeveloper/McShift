"""Live AI schedule scan check using a real GEMINI_API_KEY (Google Gemini API).

Run this on the machine that holds the key, with real schedule photos or PDFs:

    py scripts/live_ocr_test.py
    py scripts/live_ocr_test.py photo1.webp photo2.jpg --out live_result.json
    py scripts/live_ocr_test.py --expect tests/live_schedule_expectations.json

The script calls the same reader and parser as the app's upload endpoint. It
prints the extracted layout, dates, names, printed Hrs, times and stations so
you can compare them with the photo. It does not publish anything and does not
write to the database. With --expect it also checks key fields against the
expected values and exits 1 when a check fails.

The key is read from the normal environment or the project .env file. It is
never printed.
"""
import argparse
import json
import os
import re
import sys
import time

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from app.envfile import load_env  # noqa: E402
from app import reader, schedule  # noqa: E402

DEFAULT_DIR = os.path.abspath(os.path.join(ROOT, "..", ".cloud-attachments"))
DEFAULT_NAME = "c9b4d53dc45d3288b5b28da3a5b4e588ccbd8f8e60e52d0917e860c7a7c06592.webp"
PHONE_SHOT = "de890010a38ba4a5648340d4d03b4b0e2ef3e2501d9ab77fbc22b5a9f72cc47f.webp"
NEW_PHOTO = "97731199dbbac560ab9270dc8e41489bf574b16e78c285e2f627e8b37afb2d0b.webp"

KEY_HELP = """GEMINI_API_KEY is not set, so the live scan cannot run.

Get a free Gemini API key from Google AI Studio (https://aistudio.google.com/apikey).
Set the key in one of these places, then run this script again:

  1. Local server (recommended): put this line in SHIFTWISE/.env:
         GEMINI_API_KEY=AIza...
     server.py and wsgi_app.py load this file automatically. The file is
     gitignored. Keep it out of commits and chat.

  2. Shell environment (Git Bash):
         export GEMINI_API_KEY=AIza...
     PowerShell:
         $env:GEMINI_API_KEY = "AIza..."

  3. PythonAnywhere: open the WSGI file (or a .env file inside the project
     folder, chmod 600) and add the same line. Then click Reload in the Web tab.

Optional settings: OCR_MODEL (default gemini-3.5-flash-lite), OCR_MAX_TOKENS
(default 32000) and OCR_THINKING_LEVEL (minimal, low, medium or high). The key
is used only on the server and is never sent to the browser.
"""


def key_status():
    key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not key:
        return False, "GEMINI_API_KEY is not set"
    if key.startswith(("AIza", "AQ.")):
        return True, "GEMINI_API_KEY is set (value hidden)"
    return True, "GEMINI_API_KEY is set (value hidden; check that it is a real Google AI Studio key)"


def default_files():
    files = []
    for name in (DEFAULT_NAME, PHONE_SHOT, NEW_PHOTO):
        path = os.path.join(DEFAULT_DIR, name)
        if os.path.isfile(path):
            files.append(path)
    return files


def norm_name(value):
    return " ".join(str(value or "").lower().split())


def norm_station(value):
    text = " ".join(str(value or "").upper().split())
    text = re.sub(r"\s*/\s*", " / ", text)
    return text.strip()


def norm_time(value):
    text = str(value or "").strip()
    m = re.match(r"^(\d{1,2}):?(\d{2})", text)
    if not m:
        return text
    return f"{int(m.group(1)):02d}:{m.group(2)}"


def norm_cell_time(value):
    text = str(value or "").strip()
    if not text:
        return ""
    parts = re.split(r"\s*(?:-|–|—)\s*", text)
    if len(parts) == 2:
        return f"{norm_time(parts[0])}-{norm_time(parts[1])}"
    return norm_time(text)


def scan_file(path):
    with open(path, "rb") as handle:
        raw = handle.read()
    media = reader.media_type(raw)
    if not media:
        return {"path": path, "error": "Not a PDF, PNG, JPG or WebP file (checked from file bytes)."}, None, None
    started = time.time()
    try:
        payload = reader.extract_structured(raw, media)
    except ValueError as exc:
        return {"path": path, "error": str(exc), "seconds": round(time.time() - started, 1)}, None, None
    seconds = round(time.time() - started, 1)
    result = {
        "path": path, "filename": os.path.basename(path), "bytes": len(raw),
        "media": media, "seconds": seconds, "model": payload.get("_model"),
        "layout": payload.get("layout"), "year": payload.get("year"),
        "dates": payload.get("dates") or [], "warnings": payload.get("warnings") or [],
        "raw_employees": len(payload.get("employees") or []),
    }
    try:
        rows, meta = schedule.parse_ai_schedule(payload, [])
    except ValueError as exc:
        result["error"] = f"Parser rejected the AI result: {exc}"
        return result, payload, None
    result["meta"] = meta
    result["rows"] = rows
    return result, payload, rows


def preview_row(row):
    name = row.get("name") or "(missing name)"
    hours = row.get("printed_hours")
    cells = []
    for day, text in (row.get("cells") or {}).items():
        detail = (row.get("details") or {}).get(day) or {}
        station = detail.get("station") or "-"
        blocks = detail.get("blocks") or []
        if len(blocks) > 1:
            station = " + ".join(f"{b.get('start') or '?'}-{b.get('end') or '?'} {b.get('station') or '?'}" for b in blocks)
        flags = []
        if detail.get("off"):
            flags.append("off")
        if detail.get("empty") and not text:
            flags.append("empty")
        if detail.get("unclear"):
            flags.append("UNCLEAR")
        if detail.get("station_unclear"):
            flags.append("STATION?")
        conf = detail.get("confidence")
        parts = [day, text or "(blank)", station]
        if detail.get("station_name"):
            parts.append(f"({detail['station_name']})")
        if detail.get("calculated_hours") is not None:
            parts.append(f"calc={detail['calculated_hours']:g}h")
        if flags:
            parts.append(",".join(flags))
        parts.append(f"conf {conf}")
        if detail.get("raw"):
            parts.append(f"raw={detail.get('raw')!r}")
        cells.append(" ".join(parts))
    verdict = row.get("status") or ""
    extra = ""
    if row.get("printed_hours") is not None:
        extra = f" printed_hours={hours:g}"
    issues = " | ".join(row.get("issues") or [])
    return f"- {name}{extra} [{verdict}] " + "; ".join(cells) + (f"  ISSUES: {issues}" if issues else "")


def check_expectation(result, rows, expect):
    checks = []

    def add(ok, label, detail=""):
        checks.append({"ok": bool(ok), "label": label, "detail": detail})

    add(result.get("layout") == expect.get("layout"), "layout",
        f"got {result.get('layout')!r}, expected {expect.get('layout')!r}")
    got_dates = [schedule.normalize_day(d) or str(d) for d in (result.get("dates") or [])]
    add(got_dates == expect.get("dates"), "dates", f"got {got_dates}, expected {expect.get('dates')}")
    names = [norm_name(r.get("name")) for r in rows]
    if expect.get("min_employees") is not None:
        add(len(rows) >= expect["min_employees"], "employee count",
            f"got {len(rows)}, expected at least {expect['min_employees']}")
    missing = [n for n in expect.get("must_include_names", []) if norm_name(n) not in names]
    add(not missing, "names found", f"missing {missing}" if missing else f"all {len(expect.get('must_include_names', []))} expected names found")
    banned = [n for n in expect.get("must_not_include_names", []) if norm_name(n) in names]
    add(not banned, "no headers/departments as names", f"found {banned}" if banned else "clean")
    stations = set()
    for r in rows:
        for detail in (r.get("details") or {}).values():
            if detail.get("station"):
                stations.add(norm_station(detail["station"]))
    joined = " | ".join(sorted(stations))
    missing_st = [s for s in expect.get("must_include_stations", [])
                  if not re.search(r"(^|[^A-Z])" + re.escape(s.upper()) + r"($|[^A-Z])", joined)]
    if expect.get("must_include_stations"):
        add(not missing_st, "stations found", f"missing {missing_st}" if missing_st else f"all {len(expect['must_include_stations'])} expected stations found")
    by_name = {}
    for r in rows:
        by_name.setdefault(norm_name(r.get("name")), r)
    for c in expect.get("checks", []):
        row = by_name.get(norm_name(c.get("name")))
        if not row:
            add(False, f"check {c.get('name')}", "row missing")
            continue
        day = next(iter(row.get("cells") or {}), c.get("date"))
        detail = (row.get("details") or {}).get(day) or {}
        text = (row.get("cells") or {}).get(day, "")
        start, end = detail.get("start"), detail.get("end")
        if start or end:
            times = f"{start or ''}-{end or ''}"
        else:
            times = norm_cell_time(text)
        station = norm_station(detail.get("station"))
        problems = []
        if "start" in c and (start or None) != c["start"]:
            problems.append(f"start {start!r} != {c['start']!r}")
        if "end" in c and (end or None) != c["end"]:
            problems.append(f"end {end!r} != {c['end']!r}")
        if "station" in c and station != norm_station(c["station"]):
            problems.append(f"station {station!r} != {norm_station(c['station'])!r}")
        if "station_name" in c and (detail.get("station_name") or None) != c["station_name"]:
            problems.append(f"station_name {detail.get('station_name')!r} != {c['station_name']!r}")
        if "printed_hours" in c and row.get("printed_hours") != c["printed_hours"]:
            problems.append(f"printed_hours {row.get('printed_hours')!r} != {c['printed_hours']!r}")
        if "calculated_hours" in c and detail.get("calculated_hours") != c["calculated_hours"]:
            problems.append(f"calculated_hours {detail.get('calculated_hours')!r} != {c['calculated_hours']!r}")
        if "status" in c and row.get("status") != c["status"]:
            problems.append(f"status {row.get('status')!r} != {c['status']!r}")
        if "blocks" in c:
            got = [(b.get("start"), b.get("end"), norm_station(b.get("station"))) for b in (detail.get("blocks") or [])]
            want = [(norm_time(b.get("start")), norm_time(b.get("end")), norm_station(b.get("station"))) for b in c["blocks"]]
            if got != want:
                problems.append(f"blocks {got} != {want}")
        for phrase in c.get("issues_include", []):
            if not any(phrase.lower() in str(i).lower() for i in (row.get("issues") or [])):
                problems.append(f"issue missing: {phrase!r}")
        add(not problems, f"check {c.get('name')} {times} {station or '-'}",
            "; ".join(problems) if problems else "ok")
    return checks


def main(argv=None):
    parser = argparse.ArgumentParser(description="Run the AI schedule scanner on real photos with a real API key.")
    parser.add_argument("files", nargs="*", help="Photo/PDF paths. Default: the three attached test photos if found.")
    parser.add_argument("--expect", help="JSON file with expected values (see tests/live_schedule_expectations.json).")
    parser.add_argument("--out", help="Write the full extracted result to this JSON file.")
    args = parser.parse_args(argv)

    load_env()
    ok, message = key_status()
    print(message)
    if not ok:
        print()
        print(KEY_HELP)
        return 2

    files = args.files or default_files()
    if not files:
        print("No input files. Pass photo/PDF paths, for example:")
        print("  py scripts/live_ocr_test.py C:/path/to/schedule-photo.jpg")
        return 2
    expectations = []
    if args.expect:
        try:
            with open(args.expect, "r", encoding="utf-8") as handle:
                loaded = json.load(handle)
            expectations = loaded if isinstance(loaded, list) else [loaded]
        except (OSError, ValueError) as exc:
            print(f"Could not read expectations file: {exc}")
            return 2

    dump, failed = [], False
    for path in files:
        print()
        print("=" * 78)
        print("FILE:", path)
        result, payload, rows = scan_file(path)
        if result.get("error"):
            print("ERROR:", result["error"])
            dump.append({"result": result})
            failed = True
            continue
        print(f"model={result['model']} media={result['media']} bytes={result['bytes']} time={result['seconds']}s")
        print(f"layout={result['layout']} year={result['year']} dates={result['dates']}")
        print(f"AI employee rows={result['raw_employees']} parsed rows={len(rows)}")
        if result["warnings"]:
            print("warnings:")
            for w in result["warnings"]:
                print("  -", w)
        print("rows:")
        for row in rows:
            print(preview_row(row))
        entry = {"result": {k: v for k, v in result.items() if k not in ("rows", "meta")},
                 "meta": result.get("meta"), "payload": payload,
                 "rows": [{"name": r.get("name"), "printed_hours": r.get("printed_hours"),
                           "status": r.get("status"), "issues": r.get("issues"),
                           "cells": r.get("cells"), "details": r.get("details")} for r in rows]}
        exp = next((e for e in expectations if e.get("file") and e["file"] in os.path.basename(path)), None)
        if exp:
            checks = check_expectation(result, rows, exp)
            print(f"expected checks ({exp.get('label') or exp.get('file')}):")
            for c in checks:
                print(("  PASS  " if c["ok"] else "  FAIL  ") + c["label"] + (f"  ({c['detail']})" if c["detail"] else ""))
            entry["checks"] = checks
            if any(not c["ok"] for c in checks):
                failed = True
        dump.append(entry)

    if args.out:
        with open(args.out, "w", encoding="utf-8") as handle:
            json.dump(dump, handle, indent=2, ensure_ascii=False)
        print()
        print("Saved full result to", args.out)
    print()
    print("RESULT:", "FAIL - see FAIL lines above" if failed else "PASS")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
