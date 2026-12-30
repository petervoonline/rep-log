"""
Write parsed workout rows into Postgres.

Used by handler.py (Lambda) and scripts/load_local.py:
    conn = db.connect()
    loaded = db.load_workouts(conn, rows, upload_id)
    conn.close()

Connection settings come from environment variables:
    required: DB_HOST, DB_USER, DB_PASSWORD
    optional: DB_PORT (5432), DB_NAME (replog)
"""
import os

import pg8000.native


def connect() -> pg8000.native.Connection:
    """
    Connect to the database.

    Reads the address, name and login from DB_* environment variables,
    so nothing is hard-coded. Remember to close() it when done.
    Gives up after 10 seconds if the database can't be reached.
    """
    return pg8000.native.Connection(
        host=os.environ["DB_HOST"],
        port=int(os.environ.get("DB_PORT", "5432")),
        database=os.environ.get("DB_NAME", "replog"),
        user=os.environ["DB_USER"],
        password=os.environ["DB_PASSWORD"],
        timeout=10,  # fail fast instead of hanging the Lambda
    )


def _exercise_id(conn, name: str, muscle_group: str | None) -> int:
    """
    Return the id of an exercise, adding it first if it's new.

    Uses DO UPDATE, not DO NOTHING, because DO NOTHING gives back
    no id when the exercise already exists.
    An empty muscle_group won't overwrite the one already saved.
    """
    result = conn.run(
        """
        INSERT INTO exercises (name, muscle_group)
        VALUES (:name, :mg)
        ON CONFLICT (name) DO UPDATE
            SET muscle_group = COALESCE(EXCLUDED.muscle_group, exercises.muscle_group)
        RETURNING exercise_id
        """,
        name=name,
        mg=muscle_group,
    )
    return result[0][0]  # [[id]] -> id


def load_workouts(conn, rows: list[dict], upload_id: str) -> int:
    """
    Save one file's rows to the database. Returns how many were saved.

    conn:      the connection from connect()
    rows:      the rows from parsers.parse_workouts()
    upload_id: the file's name (S3 key), saved on every row

    - All or nothing: if anything fails, nothing is saved.
    - Safe to run twice: the file's old rows are deleted first,
      so there are never duplicates.
    """
    conn.run("START TRANSACTION")
    try:
        # Remove whatever this file loaded last time (no-op the first time).
        conn.run("DELETE FROM workout_sets WHERE upload_id = :u", u=upload_id)

        for r in rows:
            exercise_id = _exercise_id(conn, r["exercise"], r["muscle_group"])
            conn.run(
                """
                INSERT INTO workout_sets
                    (upload_id, workout_date, exercise_id, set_number, reps,
                     weight_lbs, duration_min, distance_miles, notes)
                VALUES
                    (:u, :d, :e, :s, :reps,
                     :w, :dur, :dist, :notes)
                """,
                u=upload_id,
                d=r["workout_date"],
                e=exercise_id,
                s=r["set_number"],
                reps=r["reps"],
                w=r["weight_lbs"],
                dur=r["duration_min"],
                dist=r["distance_miles"],
                notes=r["notes"],
            )

        conn.run("COMMIT")
    except Exception:
        conn.run("ROLLBACK")
        raise
    return len(rows)


if __name__ == "__main__":
    # Quick connection check:  python db.py   (with DB_* env vars set)
    c = connect()
    print(c.run("SELECT current_database(), COUNT(*) FROM workout_sets"))
    c.close()
