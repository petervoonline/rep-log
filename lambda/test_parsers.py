"""
Tests for parsers.py. Run from this folder:  python -m pytest -v

The two sample CSVs are read from the repo's sample-data/ folder.
"""
from datetime import date
from pathlib import Path

import pytest

from parsers import RowError, _date, _float, _int, _text, parse_workouts

SAMPLES = Path(__file__).resolve().parents[1] / "sample-data"   # lambda/ -> repo root

HEADER = "date,exercise,muscle_group,set_number,reps,weight_lbs,duration_min,distance_miles,notes\n"
GOOD_STRENGTH = "2026-12-16,Bench Press,chest,1,8,155,,,\n"
GOOD_CARDIO = "2026-12-17,Running,cardio,1,,,28.5,3.1,easy pace\n"


def read_sample(name):
    return (SAMPLES / name).read_text(encoding="utf-8-sig")


def line_numbers(errors):
    """['line 3: ...', 'line 5: ...'] -> [3, 5]"""
    return [int(e.split(":")[0].removeprefix("line ")) for e in errors]


# ---------------------------------------------------------------- sample files

def test_full_sample_file_loads_cleanly():
    rows, errors = parse_workouts(read_sample("workouts.csv"))
    assert len(rows) == 613
    assert errors == []


def test_errors_sample_file():
    rows, errors = parse_workouts(read_sample("workouts_with_errors.csv"))
    assert len(rows) == 1
    assert line_numbers(errors) == [3, 4, 5, 6]
    assert "date" in errors[0] and "12/17/2026" in errors[0]
    assert "exercise is required" in errors[1]
    assert "reps" in errors[2] and "five" in errors[2]
    assert "reps" in errors[3] and "duration_min" in errors[3]


# ---------------------------------------------------------------- file-level problems

def test_messy_header_is_accepted():
    header = " Date, Exercise ,MUSCLE_GROUP,Set_Number,Reps,Weight_lbs,Duration_min,Distance_miles,Notes\n"
    rows, errors = parse_workouts(header + GOOD_STRENGTH)
    assert errors == []
    assert rows[0]["exercise"] == "Bench Press"


def test_missing_columns_names_exactly_the_missing_ones():
    with pytest.raises(ValueError) as exc:
        parse_workouts("date,exercise,muscle_group,set_number,reps\n2026-12-16,Squat,legs,1,5\n")
    message = str(exc.value)
    for col in ["weight_lbs", "duration_min", "distance_miles", "notes"]:
        assert col in message
    assert "set_number" not in message.split(":")[1]   # present columns aren't listed


def test_missing_columns_is_a_file_error_not_a_row_error():
    with pytest.raises(ValueError) as exc:
        parse_workouts("date\n2026-12-16\n")
    assert not isinstance(exc.value, RowError)


def test_empty_file_raises():
    with pytest.raises(ValueError):
        parse_workouts("")


def test_header_only_file_gives_nothing():
    assert parse_workouts(HEADER) == ([], [])


def test_extra_columns_are_ignored():
    rows, errors = parse_workouts(HEADER.strip() + ",mood\n" + GOOD_STRENGTH.strip() + ",great\n")
    assert errors == []
    assert "mood" not in rows[0]


def test_bom_is_stripped():
    rows, errors = parse_workouts("\ufeff" + HEADER + GOOD_STRENGTH)
    assert errors == []
    assert len(rows) == 1


def test_blank_lines_are_skipped_and_line_numbers_stay_true():
    text = HEADER + "\n" + ",,,,,,,,\n" + "2026-12-16,Squat,legs,1,five,185,,,\n"
    rows, errors = parse_workouts(text)
    assert rows == []
    assert errors == ["line 4: reps must be a whole number, got 'five'"]


# ---------------------------------------------------------------- a good row's shape

def test_strength_row_types_and_normalisation():
    rows, _ = parse_workouts(HEADER + "2026-12-16,  bench press ,CHEST,2,8,132.5,,, felt strong \n")
    assert rows == [{
        "workout_date": date(2026, 12, 16),
        "exercise": "Bench Press",
        "muscle_group": "chest",
        "set_number": 2,
        "reps": 8,
        "weight_lbs": 132.5,
        "duration_min": None,
        "distance_miles": None,
        "notes": "felt strong",
    }]


def test_cardio_row_without_reps_is_valid():
    rows, errors = parse_workouts(HEADER + GOOD_CARDIO)
    assert errors == []
    assert rows[0]["reps"] is None
    assert rows[0]["duration_min"] == 28.5
    assert rows[0]["distance_miles"] == 3.1


def test_zero_reps_counts_as_present():
    rows, errors = parse_workouts(HEADER + "2026-12-16,Plank,core,1,0,,,,\n")
    assert errors == []
    assert rows[0]["reps"] == 0


# ---------------------------------------------------------------- bad rows

@pytest.mark.parametrize("row, expected", [
    ("2026-12-16,Squat,legs,0,5,185,,,",       "set_number must be 1 or more"),
    ("2026-12-16,Squat,legs,,5,185,,,",        "set_number is required"),
    ("2026-12-16,Squat,legs,1,5,-10,,,",       "weight_lbs can't be negative"),
    ("2026-12-16,Squat,legs,1,5,abc,,,",       "weight_lbs must be a number, got 'abc'"),
    ("2026-12-16,Squat,legs,1,8.5,185,,,",     "reps must be a whole number, got '8.5'"),
    ("2026-12-16,Squat,,1,5,185,,,",           "muscle_group is required"),
    (",Squat,legs,1,5,185,,,",                 "date is required"),
    ("2026-02-30,Squat,legs,1,5,185,,,",       "date must look like YYYY-MM-DD, got '2026-02-30'"),
    ("2026-12-16,Squat,legs,1,,185,,,",        "each row needs reps (strength) or duration_min (cardio)"),
])
def test_bad_row_is_skipped_with_one_clear_error(row, expected):
    rows, errors = parse_workouts(HEADER + GOOD_STRENGTH + row + "\n")
    assert len(rows) == 1                          # the good row still loads
    assert errors == [f"line 3: {expected}"]


def test_only_first_problem_in_a_row_is_reported():
    rows, errors = parse_workouts(HEADER + "not-a-date,,legs,0,five,abc,,,\n")
    assert rows == []
    assert errors == ["line 2: date must look like YYYY-MM-DD, got 'not-a-date'"]


def test_short_row_does_not_crash():
    rows, errors = parse_workouts(HEADER + "2026-12-16,Squat,legs,1,5\n")
    assert errors == []
    assert rows[0]["weight_lbs"] is None


# ---------------------------------------------------------------- helpers

def test_text_helper():
    assert _text("  hi ", "x") == "hi"
    assert _text("   ", "x") is None
    assert _text(None, "x") is None
    with pytest.raises(RowError, match="exercise is required"):
        _text("", "exercise", required=True)


def test_number_helpers():
    assert _int("8", "reps") == 8
    assert _int("", "reps") is None
    assert _float("2.5", "miles") == 2.5
    with pytest.raises(RowError):
        _int("-1", "reps")
    with pytest.raises(RowError):
        _float("-0.1", "miles")


def test_date_helper():
    assert _date("2026-12-16", "date") == date(2026, 12, 16)
    with pytest.raises(RowError):
        _date("16/12/2026", "date")
