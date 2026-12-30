-- RepLog database schema.
--
-- Run it:   psql -U postgres -d replog_test -f sql/schema.sql

-- ---------------------------------------------------------------------
-- exercises: one row per distinct exercise (name stored once)
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS exercises (
    exercise_id   SERIAL PRIMARY KEY,
    name          TEXT,
    muscle_group  TEXT;
    UNIQUE name
);

-- ---------------------------------------------------------------------
-- workout_sets: one row per set from a CSV
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS workout_sets (
    set_id         SERIAL PRIMARY KEY,
    upload_id      INTEGER, -- which file this row came from (S3 key)
    workout_date   DATE,
    exercise_id    INTEGER NOT NULL REFERENCES exercises(exercise_id),
    set_number     INTEGER NOT NULL DEFAULT 1,
    reps           INTEGER NOT NULL DEFAULT 1 CHECK (reps BETWEEN 1 AND 50),
    weight_lbs     NUMERIC(5,1) NOT NULL CHECK (target_lbs > 0),
    duration_min   NUMERIC(5,1),
    distance_miles NUMERIC(5,1),
    notes    TEXT
    UNIQUE()
);


-- ---------------------------------------------------------------------
-- indexes: for columns you filter or join on often
-- ---------------------------------------------------------------------
-- CREATE INDEX IF NOT EXISTS idx_<table>_<column> ON <table> (<column>);
