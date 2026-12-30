-- RepLog database schema.
--
-- Run it:   psql -U postgres -d replog_test -f sql/schema.sql

-- ---------------------------------------------------------------------
-- exercises: one row per distinct exercise (name stored once)
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS exercises (
    exercise_id   SERIAL PRIMARY KEY,
    name          TEXT NOT NULL UNIQUE,
    muscle_group  TEXT
);


-- ---------------------------------------------------------------------
-- workout_sets: one row per set from a CSV
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS workout_sets (
    set_id         SERIAL PRIMARY KEY,
    upload_id      TEXT NOT NULL,  -- which file this row came from (S3 key)
    workout_date   DATE NOT NULL,
    exercise_id    INTEGER NOT NULL REFERENCES exercises(exercise_id),
    set_number     INTEGER NOT NULL CHECK (set_number > 0),
    reps           INTEGER CHECK (reps >= 0),            -- NULL for cardio/planks
    weight_lbs     NUMERIC(5,1) CHECK (weight_lbs >= 0), -- NULL for bodyweight/cardio
    duration_min   NUMERIC(5,1) CHECK (duration_min >= 0),
    distance_miles NUMERIC(5,2) CHECK (distance_miles >= 0),
    notes          TEXT,

    -- Same file + date + exercise + set number = the same set.
    CONSTRAINT reps_or_duration CHECK (reps IS NOT NULL OR duration_min IS NOT NULL),
    
    -- Lets db.py use ON CONFLICT so re-processing a file adds no duplicates.
    CONSTRAINT one_row_per_set UNIQUE (upload_id, workout_date, exercise_id, set_number)
);


-- ---------------------------------------------------------------------
-- indexes: for columns you filter or join on often
-- ---------------------------------------------------------------------
CREATE INDEX IF NOT EXISTS idx_workout_sets_exercise_id  ON workout_sets (exercise_id);
CREATE INDEX IF NOT EXISTS idx_workout_sets_workout_date ON workout_sets (workout_date);
