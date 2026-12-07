-- 002_generator.sql: quizzes produced by the "Questions similaires" page.

-- A generated quiz: one or more versions (e.g. two rattrapages) built from
-- an original quiz. `document` keeps everything needed to show and print it
-- again: the quiz header, and for each version its questions with texts,
-- answers, worked solutions and the parameter values used.
CREATE TABLE IF NOT EXISTS generated_quizzes (
    id              SERIAL PRIMARY KEY,
    title           TEXT NOT NULL,
    original_title  TEXT,
    document        JSONB NOT NULL,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- When a generated version is saved as a rattrapage, an empty quiz (questions,
-- no scores yet) is created in each chosen class and linked to the original
-- quiz of that class. Importing the results later with the same title fills it.
ALTER TABLE quizzes ADD COLUMN IF NOT EXISTS generated_quiz_id INTEGER
    REFERENCES generated_quizzes(id) ON DELETE SET NULL;
