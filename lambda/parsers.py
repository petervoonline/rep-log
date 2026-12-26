import csv
import io
from datetime import date

WORKOUT_CSV_COLUMNS=["date","exercise","muscle_group","set_number","reps","weight_lbs","duration_min","distance_miles","notes"]


class RowError(ValueError):
    """Bad data in a row"""


def _text(value, field, required=False)-> str | None:
    value = (value or "").strip()     # None-safe: short rows give None
    if required and not value:
        raise RowError(f"{field} is required")
    return value or None              # '' becomes None


def _int(value, field, required=False) -> int | None:
    s = _text(value, field, required)
    if s is None:
        return None
    try:
        n = int(s)
    except ValueError:
        raise RowError(f"{field} must be a whole number, got '{s}'") from None
    if n < 0:
        raise RowError(f"{field} can't be negative")
    return n


def _float(value, field) -> float | None:
    s = _text(value, field)
    if s is None:
        return None
    try:
        n = float(s)
    except ValueError:
        raise RowError(f"{field} must be a number, got '{s}'") from None
    if n < 0:
        raise RowError(f"{field} can't be negative")
    return n


def _date(value, field)-> date:
    s = _text(value, field, required=True)
    try:
        d = date.fromisoformat(s)
    except ValueError:
        raise RowError(f"{field} must look like YYYY-MM-DD, got '{s}'") from None
    return d

def parse_workouts(text: str) -> tuple[list[dict], list[str]]:
    text = text.removeprefix("\ufeff")  #remove BOM
    reader = csv.DictReader(io.StringIO(text))

    '''
    HEADERS HANDLER
    '''
    headers = []

    if reader.fieldnames is not None:
        headers = [n.strip().lower() for n in reader.fieldnames]
    # Wrong/missing columns renders file unsuable, stop code and raise error
    missing = [col for col in WORKOUT_CSV_COLUMNS if col not in headers]

    if missing:
        # ValueError: CSV is missing column(s): muscle_group, notes, reps
        raise ValueError(f"CSV is missing column(s): {', '.join(missing)}")
    
    reader.fieldnames = headers
    rows, errors = [], []
    for raw in reader:
        # reader.line_num is the file's real line number; enumerate() would drift
        # because DictReader silently skips completely empty lines.
        line_no = reader.line_num
        if not any((v or "").strip() for v in raw.values()):
            continue                                   # blank line
        try:
            row = {
                "workout_date":     _date(raw["date"], "date"),
                "exercise":         _text(raw["exercise"], "exercise", required=True).title(),
                "muscle_group":     _text(raw["muscle_group"], "muscle_group", required=True).lower(),
                "set_number":       _int(raw["set_number"], "set_number", required=True),
                "reps":             _int(raw["reps"], "reps"),
                "weight_lbs":       _float(raw["weight_lbs"], "weight_lbs"),
                "duration_min":     _float(raw["duration_min"], "duration_min"),
                "distance_miles":   _float(raw["distance_miles"], "distance_miles"),
                "notes":            _text(raw["notes"], "notes"),
            }
            if row["set_number"] == 0:
                raise RowError("set_number must be 1 or more")
            if row["reps"] is None and row["duration_min"] is None:
                raise RowError("each row needs reps (strength) or duration_min (cardio)")
            rows.append(row)
        except RowError as e:
            errors.append(f"line {line_no}: {e}")
    return rows, errors


if __name__ == "__main__":
    import sys
    with open(sys.argv[1], encoding="utf-8-sig") as f:
        rows, errors = parse_workouts(f.read())
    print(len(rows), "rows")
    print(*errors, sep="\n")
