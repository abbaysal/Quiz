-- 001_init.sql: initial schema.
-- Applied automatically by api/db.py (ensure_schema) on the first API request,
-- or manually with:  python -m api.db migrate

-- A class, e.g. "12A".
CREATE TABLE IF NOT EXISTS classes (
    id          SERIAL PRIMARY KEY,
    name        TEXT NOT NULL UNIQUE,
    level       TEXT,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- A student. `code` is the anonymous identifier: it is the ONLY identifier
-- ever sent to the AI. `display_name` is optional and stays in the database.
CREATE TABLE IF NOT EXISTS students (
    id            SERIAL PRIMARY KEY,
    class_id      INTEGER NOT NULL REFERENCES classes(id) ON DELETE CASCADE,
    code          TEXT NOT NULL,
    display_name  TEXT,
    UNIQUE (class_id, code)
);

-- A quiz given to one class. The same test given to several classes has the
-- same title in each class. A rattrapage points to its original quiz.
CREATE TABLE IF NOT EXISTS quizzes (
    id                SERIAL PRIMARY KEY,
    class_id          INTEGER NOT NULL REFERENCES classes(id) ON DELETE CASCADE,
    title             TEXT NOT NULL,
    quiz_date         DATE NOT NULL,
    kind              TEXT NOT NULL CHECK (kind IN ('original', 'rattrapage')),
    original_quiz_id  INTEGER REFERENCES quizzes(id) ON DELETE SET NULL,
    created_at        TIMESTAMPTZ NOT NULL DEFAULT now(),
    CHECK (kind = 'rattrapage' OR original_quiz_id IS NULL)
);

-- A question of a quiz, with its maximum points and its topic.
CREATE TABLE IF NOT EXISTS questions (
    id          SERIAL PRIMARY KEY,
    quiz_id     INTEGER NOT NULL REFERENCES quizzes(id) ON DELETE CASCADE,
    position    INTEGER NOT NULL,
    label       TEXT NOT NULL,
    max_points  NUMERIC(6, 2) NOT NULL CHECK (max_points > 0),
    topic       TEXT,
    UNIQUE (quiz_id, position)
);

-- One score per student and question (partial credit allowed, e.g. 2.5).
-- A student with no rows for a quiz was absent.
CREATE TABLE IF NOT EXISTS scores (
    student_id   INTEGER NOT NULL REFERENCES students(id) ON DELETE CASCADE,
    question_id  INTEGER NOT NULL REFERENCES questions(id) ON DELETE CASCADE,
    score        NUMERIC(6, 2) NOT NULL CHECK (score >= 0),
    PRIMARY KEY (student_id, question_id)
);

-- Column mappings remembered per file layout (see api/importer/mapping.py).
CREATE TABLE IF NOT EXISTS import_mappings (
    signature     TEXT PRIMARY KEY,
    mapping       JSONB NOT NULL,
    description   TEXT,
    created_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
    last_used_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    use_count     INTEGER NOT NULL DEFAULT 0
);

-- Log of AI calls, used to rate-limit the AI endpoints.
CREATE TABLE IF NOT EXISTS ai_calls (
    id          BIGSERIAL PRIMARY KEY,
    endpoint    TEXT NOT NULL,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_students_class ON students(class_id);
CREATE INDEX IF NOT EXISTS idx_quizzes_class ON quizzes(class_id);
CREATE INDEX IF NOT EXISTS idx_questions_quiz ON questions(quiz_id);
CREATE INDEX IF NOT EXISTS idx_scores_question ON scores(question_id);
CREATE INDEX IF NOT EXISTS idx_ai_calls_time ON ai_calls(created_at);
