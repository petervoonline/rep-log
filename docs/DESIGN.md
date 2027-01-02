# RepLog design decisions

Why RepLog is built the way it is. Each entry: what we chose, why, and what we gave up.
Add to it whenever a decision is made.

Architecture diagram: [replog-architecture.png](replog-architecture.png)

---

## 1. Architecture

### Event-driven pipeline: S3 → SQS → Lambda
**Chose:** uploading a CSV to S3 fires an event into an SQS queue, and a Lambda processes the
queue.
**Why:**
- The website only has to put a file in S3 and can answer immediately. Processing happens in the
  background.
- The queue holds work if the Lambda is failing or slow, so nothing is lost.
- Failed messages are retried automatically.
**Gave up:** simplicity. Processing the file directly in the upload request would be fewer moving
parts, but a slow or failing file would break the upload.

### Dead-letter queue (DLQ) after 3 attempts
**Chose:** `replog-uploads-dlq`, with `maxReceiveCount = 3`.
**Why:** a file that always fails (for example a bug in the code) would otherwise be retried
forever. After 3 tries it's moved aside where it can be inspected, and the main queue keeps
flowing.

### Visibility timeout: 6 minutes
**Chose:** 6 min on the main queue.
**Why:** while a Lambda works on a message, SQS hides it from others. If the hiding time is
shorter than the Lambda can run, a second Lambda picks up the same file while the first is still
working. AWS recommends at least 6× the function timeout.

### Upload status in DynamoDB, workout data in Postgres
**Chose:** DynamoDB table `replog-uploads` (key `upload_id`) for "what happened to each file";
Postgres for the workouts themselves.
**Why:**
- Upload status is looked up by one key and has no relations, which suits a key-value store.
- Workout data is relational (sets → exercises) and is queried in ad-hoc ways (the SQL
  exercises), which suits SQL.
- It also teaches both kinds of database.

### Code is designed to run more than once (idempotency)
**Chose:** processing the same file twice has the same result as processing it once.
**Why:** SQS guarantees *at least once* delivery: the same message can arrive twice. Retries
also reprocess files. See §4 for how db.py does it.

---

## 2. Networking and access

### Security groups reference each other, not IP addresses
**Chose:** `replog-web-sg` allows port 5432 only from members of `replog-lambda-sg`.
`replog-lambda-sg` has no inbound rules.
**Why:** Lambda IP addresses change constantly. "Anything in this group" stays correct
automatically; an IP rule would break or be too broad.

### No public web port: Session Manager port forwarding
**Chose:** no port 8000 rule on `replog-web-sg`. The website is reached through an SSM tunnel:
```
aws ssm start-session --target <instance-id> --document-name AWS-StartPortForwardingSession \
    --parameters "portNumber=8000,localPortNumber=8000"
```
then `http://localhost:8000`.
**Why:**
- A "My IP" rule needs updating every time your home IP changes, or you're on another network.
  That's too much maintenance.
- Opening the port to `0.0.0.0/0` exposes the site to the whole internet.
- The tunnel needs no open inbound ports at all and works from anywhere you can sign in to AWS.
**Gave up:** you need the AWS CLI plus the Session Manager plugin, and an open terminal, to view
the site.

### Gateway endpoints for S3 and DynamoDB
**Chose:** `s3-gateway` and `dynamodb-gateway` VPC endpoints.
**Why:** the Lambda runs inside the VPC (it has to, to reach Postgres) and has no route to the
internet. Gateway endpoints give it a private route to S3 and DynamoDB, and they're **free**.
**Gave up:** a NAT gateway would give general internet access but costs about $30+/month. Interface
endpoints also cost money per hour. Removing `s3-gateway` makes the Lambda hang on its first S3
call.

### Diagram arrow 8: the web app reads and writes DynamoDB
The first version of the diagram only showed the main flow (1–7). `app.py` also writes a
"pending" status row on upload (`put_item`) and lists all statuses (`scan`), so arrow 8 was added
when the IAM policies were written from what the code *actually* calls.
**Lesson:** write permissions from the code, not the diagram. A diagram shows the main flow and
can leave things out.

---

## 2b. IAM roles (`iam/*.json`)

### One role per service, with no access keys
**Chose:** `replog-lambda-role` and `replog-ec2-role`. AWS gives each service temporary
credentials for its role automatically.
**Why:** no AWS keys in code, config files or git. Each service gets only its own permissions.

### Least privilege: only what the code calls, only where it calls it
| Role | Allowed | Resource |
|---|---|---|
| Lambda | `s3:GetObject` | `uploads/*` only |
| Lambda | `dynamodb:UpdateItem` | `replog-uploads` table |
| EC2 | `s3:PutObject` | `uploads/*` only |
| EC2 | `s3:GetObject` | `deploy/*` only (its own app code, at setup) |
| EC2 | `dynamodb:PutItem`, `dynamodb:Scan` | `replog-uploads` table |

Plus AWS managed policies: `AWSLambdaSQSQueueExecutionRole` and
`AWSLambdaVPCAccessExecutionRole` for the Lambda (SQS, logs, VPC networking), and
`AmazonSSMManagedInstanceCore` for EC2 (Session Manager).

**Why these limits:**
- **The Lambda can't write to S3.** It never needs to: its output goes to Postgres and DynamoDB.
  And a Lambda writing into `uploads/` would trigger itself through S3 → SQS → Lambda, in an
  endless billed loop.
- **The web server can't read `uploads/`.** It shows statuses from DynamoDB, not the files.
- **Prefixes, not the whole bucket.** A compromised web server can only add files under
  `uploads/`. It can't read or overwrite anything else stored in the bucket.
- **Nobody gets delete.** No code deletes from S3 or DynamoDB. Status changes are overwrites. The
  `DELETE` in db.py runs in Postgres and is controlled by the database login, not IAM. Delete is
  the most damaging permission to leak (wipe data, cover tracks), and cleanup is for the admin
  or a lifecycle rule.
**Known gap:** `PutObject` can still *overwrite* an existing key. S3 versioning would keep the old
copies.

### Placeholders in the committed policies
**Chose:** `YOUR-BUCKET-NAME` and wildcards in the repo; real values are filled in when pasting
into the console.
**Why:** bucket names and account IDs aren't secrets, but there's no reason to publish them. The
real fix is infrastructure as code (a stretch goal), where they become variables.

### Scaling note: old uploads (not needed yet)
The CSVs stay in S3 forever. At scale, an **S3 lifecycle rule** would move old files to cheaper
storage or delete them after N days, with no app permissions needed. Very large single files
would hit the Lambda's memory and time limits, so an upload size cap in the web app, or streaming
the file instead of reading it all at once, would be the fix.

---

## 3. Parsing (`lambda/parsers.py`)

### Required vs optional fields
**Chose:** `workout_date`, `exercise` and `set_number` are required. Reps, weight, duration,
distance and notes are optional, but each row needs reps **or** duration.
**Why:**
- A set without a date or exercise can't be placed anywhere.
- Cardio and planks have no reps or weight; strength sets have no duration.

### Normalise text: `.title()` for exercise names, `.lower()` for muscle groups
**Why:**
- `"bench press"` and `"Bench Press"` must become **one** exercise, not two. Title case also
  looks right when displayed.
- Muscle group is a category key used for grouping, so it gets one plain form, lowercase.

### Bad rows are skipped and reported; a bad file is rejected
**Chose:** a row with bad data is skipped with `line N: reason`. A missing column or an empty
file raises an error for the whole file.
**Why:** one typo shouldn't throw away 600 good rows. But if a column is missing, every row is
wrong, so stop.

### Line numbers from `reader.line_num`
**Why:** `enumerate()` drifts because `csv.DictReader` silently skips blank lines. The reported line
must match what the user sees in their editor. (The reference implementation has this bug;
`test_parsers.py` covers it.)

---

## 4. Database schema (`sql/schema.sql`)

### Two tables (normalisation)
**Chose:** `exercises` (name stored once) and `workout_sets` (points to an exercise by id).
**Why:**
- The name and muscle group are stored once instead of 600 times.
- Renaming an exercise is one update.
- A typo can't create a slightly different copy of an exercise inside the sets table.

### `NUMERIC` instead of float for measurements
**Why:** weights and distances are summed and compared. Floats round (`0.1 + 0.2 ≠ 0.3`);
`NUMERIC` is exact. Distance has 2 decimal places (3.15 mi), the others 1.

### Constraints mirror the parser's rules
**Chose:**
- `NOT NULL` on required columns.
- `CHECK (>= 0)` on measurements, `CHECK (set_number > 0)`.
- `reps_or_duration` CHECK.
- A foreign key to `exercises`.
**Why:** the database is the last line of defence. A bug, another script or a manual
`INSERT` still can't store bad data. The parser gives good error messages; the constraints
guarantee correctness.
**Watch out:** the constraints must fit the real data. `NOT NULL` on reps or weight would reject
every cardio set.

### `UNIQUE (upload_id, workout_date, exercise_id, set_number)`
**Why:** defines "the same set". It's a backstop against duplicates, and its automatic index also
serves `WHERE upload_id = ...`.
**Consequence:** a CSV containing the same set twice makes the whole file fail (it's rolled back).

### Indexes on `exercise_id` and `workout_date` only
**Why:**
- Index the columns queries **filter or join on** and that narrow the table to a small slice:
  `exercise_id` is used by every JOIN, and `workout_date` by date ranges.
- Not on `weight_lbs`: it's calculated with, not searched by, and `> 100` matches half the table
  anyway.
- Primary keys and UNIQUE columns get indexes automatically. Foreign keys do **not**, so
  `exercise_id` needs one by hand.
- Each index slows every INSERT, so we only add ones that earn their keep.

### `IF NOT EXISTS` everywhere
**Why:** the setup can re-run the script without errors.

---

## 5. Loading data (`lambda/db.py`)

### pg8000 as the Postgres driver
**Why:** it's pure Python, so a zip built on Windows runs on Lambda's Linux. `psycopg2` contains
compiled C code built for one operating system and would fail on Lambda.

### Connection settings from environment variables
**Chose:** `DB_HOST`, `DB_USER` and `DB_PASSWORD` are required; `DB_PORT` (5432) and `DB_NAME`
(`replog`) are optional.
**Why:**
- The same code runs in tests (localhost / replog_test), locally (localhost / replog) and in
  Lambda (EC2 private IP / replog_app) with no edits.
- Passwords never go into git.
- A required variable that's missing fails immediately with `KeyError`.

### `timeout=10` on connect
**Why:** if the database is unreachable (for example a wrong security group), fail in 10 seconds
with an error instead of hanging until the Lambda's time limit, being billed for it and
reporting nothing.

### One transaction per file
**Why:** all or nothing. A crash or a bad row halfway through must not leave half a file in the
database.

### Delete-then-insert per `upload_id`
**Why:** re-processing a file **replaces** its rows. That handles both SQS delivering a message
twice and a user re-uploading a corrected file with fewer rows. `ON CONFLICT DO NOTHING` would
leave the rows removed from the file still in the database.

### Exercise lookup via upsert with `DO UPDATE ... RETURNING`
**Why:** get-or-create in one statement. `DO NOTHING` returns no row when the exercise already
exists, so there would be no id. `DO UPDATE` always returns it.
The update uses `COALESCE(EXCLUDED.muscle_group, exercises.muscle_group)`, so a file with
an empty muscle group can't wipe out a stored one.
**Side effect:** every conflict still uses up a `SERIAL` number, so exercise ids have gaps.
That's harmless.

### Placeholders (`:name`), never f-strings, in SQL
**Why:** SQL injection. A note containing `'); DROP TABLE ...` must be stored as text, not run.
