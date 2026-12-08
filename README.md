# Analyse des quiz — quiz analytics for a math class

A web app (French interface) for a math teacher: import grade files in any
layout, then look at descriptive statistics, question analysis, statistical
tests, trends over the term, a Rasch model, and help preparing a
*rattrapage* (retake). The **Créer un rattrapage** page (phase 2, "questions
similaires") creates new versions of a quiz with the same kinds of questions
and difficulty.

The menu is grouped by task: *Données* (import), *Analyse* (overview,
students and marks, distributions, questions, comparisons, evolution, Rasch) and *Rattrapage* (themes to work on
again, then new versions of a quiz). Each page shows only the filters that
change it (class, quiz; ‹ › step to the previous / next quiz). **Quick
search**: `Ctrl K` / `⌘ K` (or `/`) jumps to a page, a quiz or a student's
sheet. Student names in every table open their sheet (`/students?code=…`),
where ‹ › (or the ← → keys) go to the previous / next student. A light / dark / automatic theme switch sits at the
bottom of the menu; all colours are tokens in `app/globals.css`, charts swap
their colours in `components/charts/theme.ts` (`darken`), and printing always
uses the light theme.

* **All statistics are computed in Python** (`api/stats/`). The AI (Claude)
  never computes anything. It only reads file layouts, transcribes PDFs and
  photos, and writes drafts that interpret statistics the code already computed.
* **Every answer of a generated question is computed and verified by SymPy**
  (`api/generator/`). Claude only writes a parametric *template* of each
  question; it never gives an answer.
* **Students are sent to the AI by anonymous code only** (`12B-07`). Names
  stay in the database and on the teacher's screens: the site is behind the
  teacher's password, so names are shown by default (the *Afficher les noms*
  box hides them, e.g. on a projector).
* **Élèves et notes** (`/students`, `GET /api/stats/students`,
  `/api/stats/student?code=`): the gradebook with names, every mark (/20 or
  raw points), average of the original quizzes, rank and percentile in the
  class, trend, marks below 10; click a student to compare them with their
  class quiz by quiz and topic by topic.
* **Distributions** (`/distributions`, `GET /api/stats/distributions`):
  histogram, smoothed density and normal reference curve, skewness / kurtosis /
  Shapiro–Wilk, one dot per student, mention bands, a box per quiz over the
  term, and the distribution of the students' averages
  (`api/stats/distributions.py`).
* The app works fully **without an API key**: AI buttons are disabled, and
  column mapping falls back to simple rules that the teacher can correct.

Statistical methods, formulas and limitations: see [METHODS.md](METHODS.md).

## Project layout

```
app/                  Next.js pages (App Router): overview, questions, comparisons,
                      evolution, rasch, rattrapage, similar (+ similar/print), import, login
components/           hand-built UI pieces, ONE shared Plotly template (charts/theme.ts)
lib/                  fetch helpers, French number formatting, CSV export, auth token
proxy.ts              password check on every request (Next.js 16 "proxy", formerly middleware)
api/index.py          FastAPI app = the only Vercel Python function
api/stats/            descriptive.py items.py tests.py trends.py rasch.py (+ frames.py helpers)
api/importer/         parse.py (files -> tables), mapping.py (which column is what), validate.py
api/ai.py             every call to Claude (server side only, rate-limited, capped tokens)
api/db.py             Postgres access, migrations, saving imports
api/generator/        similar questions: templates.py (safe parsing), tasks.py (SymPy solving),
                      verify.py (independent checks), sample.py (drawing variants),
                      latex.py (French LaTeX), pipeline.py (the workflow for the API)
data/simulate.py      simulated demo data (3 classes x 30 students, 8 quizzes, 2 rattrapages)
migrations/           SQL schema
tests/                pytest: statistics vs scipy, Rasch parameter recovery, messy-file imports, API,
                      generator (5 sample questions x 20 verified variants, LaTeX compilation)
```

## Environment variables

| Name | Required | What it is |
|---|---|---|
| `DATABASE_URL` | yes | Postgres connection string (Neon on Vercel, e.g. `postgresql://user:pass@host/db?sslmode=require`) |
| `APP_PASSWORD` | yes in production | the single password protecting the whole site |
| `ANTHROPIC_API_KEY` | no | enables the AI features; without it they are disabled |
| `ANTHROPIC_MODEL` | no | model id (default `claude-opus-5-5`) |
| `AI_CALLS_PER_HOUR` | no | AI rate limit for the whole site (default 30) |

The API key is read **only by the Python backend** (`api/ai.py`). Never give it a
`NEXT_PUBLIC_` prefix: that would ship it to every browser. `.env*` files are
git-ignored and excluded from the Vercel upload (`.vercelignore`) and the
function bundle (`vercel.json`); only `.env.example` is committed.

## Local development

Requirements: Node 20+, Python 3.12+, a Postgres database (local, or a free Neon database).

```bash
# 1. configuration
cp .env.example .env.local        # then fill in DATABASE_URL (APP_PASSWORD optional locally)

# 2. Python backend
python3 -m venv .venv
.venv/bin/pip install -r requirements-dev.txt
set -a; source .env.local; set +a
npm run dev:api                   # FastAPI on http://127.0.0.1:8000 (docs: /api/docs)

# 3. frontend, in another terminal
npm install
npm run dev                       # http://localhost:3000 — /api/* is forwarded to port 8000
```

The database schema is created automatically on the first request (or run
`.venv/bin/python -m api.db migrate`). Open **Importer** → *Charger les données
de démonstration* to try every page on simulated data.

Without `APP_PASSWORD`, the site is open, but only locally. On Vercel the API
refuses to answer until a password is set.

### Tests

```bash
.venv/bin/pytest                                    # statistics, Rasch, import (no database needed)
TEST_DATABASE_URL=postgresql://…/quiz_test .venv/bin/pytest   # + end-to-end API tests (empties that DB)
npx tsc --noEmit                                    # TypeScript check
```

The messy test files (wide CSV with a title line, long format, one sheet per
class with a points row, merged headers, scanned PDF) are generated by
`tests/fixtures/make_messy_files.py`; the AI is mocked in tests. Live AI
tests run only when `ANTHROPIC_API_KEY` is set. `tests/test_generator.py`
also compiles the generated `.tex` files when `pdflatex` is installed.

### Gradebook import (one mark per quiz)

Many teachers keep one spreadsheet per class with **one column per quiz** and
a single overall mark in each cell (no per-question detail). The import page
handles this as a third layout, *« une ligne par élève, une colonne par quiz »*
(`layout: "per_quiz"` in `api/importer/mapping.py`):

- It is detected when most mark columns are named like a quiz (*Quiz 3*,
  *Interro*, *DS 2*, *Contrôle*, *Rattrapage*…) or carry a date; it can also be
  chosen by hand.
- Each column becomes a quiz with a single question, *« Note globale »*. The
  title, date (read from the header when written there, e.g. *Quiz 1
  12/09/2026*), scale (*/20* by default, *(/10)* read from the header),
  topic, type and the original quiz of a rattrapage are set per column at
  step 3. *Rattrapage Quiz 2* is linked to *Quiz 2* automatically.
- An empty cell or *abs* means the student was absent (no mark stored, not 0).
- A quiz already imported for a class (same title, with marks) is skipped, so
  the same growing gradebook can be imported again after each new quiz.

With a single mark per quiz the *Questions* page cannot analyse questions
(no Cronbach alpha); the other pages work. For the Rasch model, an overall
mark is grouped into 5 levels (see METHODS.md, section 5).

## Questions similaires (phase 2)

1. The teacher uploads the statement (PDF or photo, read by Claude with
   vision; `.tex` / `.txt`, or pasted text) and may link it to a stored quiz.
   Only the statement is sent to the AI.
2. She reviews the questions Claude read (text, points, topics). On the
   class quiz sheet, an instruction followed by boxes a, b, c, d is read as
   four questions (the instruction goes with the quiz instructions); the
   "Séparer en questions" button does the same by hand.
3. Claude writes one **template** per question, with the pages of the class
   manual's chapter in front of it (see *The class manual* below): parameters with their
   ranges, constraints (`Mod(b, 2*a) == 0`, `is_square(b^2 - 4*a*c)`...),
   what a "clean" answer is, the original values, and for each sub-question
   what to compute (derivative, extremum, equation, inequality, limit,
   integral, sequence, binomial law, system, tangent, evaluation,
   expansion/factorisation, domain of definition, inverse function,
   primitive through a given point, area under a curve, circle (centre and
   radius, or equation), translation / rotation / point or axial symmetry
   of a point or a curve, intersection of two curves, or "none" when no
   automatic answer is possible). The extra types follow the exercises of
   the class manual (`Maths 12 OPE 2025-2026 (2).pdf`).
4. Python checks each template (whitelisted tokens before SymPy parses
   anything; the original values must reproduce the original question and
   pass every check), then draws parameter values. A variant is kept only if
   every constraint holds, SymPy solves every part, an independent check
   confirms each answer, answers are clean, and the method, the number of
   steps and the size of the numbers match the original.
5. The teacher chooses the number of versions, locks the questions she
   likes, regenerates others, edits any text, and downloads the student
   version, answer key and worked solutions (print view to PDF, or `.tex`).
   The student version and the answer key use the class quiz sheet: Nom /
   Prénom / Numéro / Classe line, title `Quiz n : thème` underlined, the
   instructions and a rule, then 11 cm boxes a, b, c, d, two per row and
   four per page (one box per sub-question when the quiz is one exercise
   with several parts, otherwise one per exercise). The answer key writes
   the answer in each box; the worked solutions keep a free layout.
6. Saving creates an empty rattrapage quiz per version and class, linked to
   the original. Importing the results later under the same title fills it,
   and each question is then compared with the original one using the Rasch
   model.

## The class manual and the quiz topics

The class manual (`Maths 12 OPE 2025-2026`) is kept in the app, split into
one PDF per chapter in `api/generator/manual/` (4 MB in all; made with
`scripts/split_manual.py`, the chapter list is in `api/generator/manual.py`).

* **Quiz et thèmes** page: the quizzes in date order ("Quiz 1", "Quiz 2"…,
  no topic in the title) with a topic picker per quiz (all its questions, in
  every class) or per question. The choices are the manual's chapters, the
  topics already used, or a free text.
* **Sub-topics and exercises**: `scripts/index_manual.py` splits the manual
  again, by heading ("1.4 Équations…", "1.4.2 Équations avec logarithmes")
  and by exercise: `api/generator/manual/index.json` (8 chapters, 46
  sub-topics, 358 exercises, with page and text) and one PNG per exercise
  (`ex/1-12.png`, 3.5 MB in all), plus the theorem or method at the top of a
  sub-topic (`intro/1.4.png`). It needs poppler-utils and Pillow, and only
  runs when the manual changes; look at the images after a run (the layout
  rules fit this manual: headings at the left margin, two columns in the
  "Pour s'entraîner" pages).
* **Manuel** page: the manual by chapter and sub-topic, with a search over
  the text of every exercise.
* **Créer un rattrapage**: when the statement is read, Claude also gives
  each question its sub-topic of the manual (editable in the quiz editor).
  The template request then carries only the exercises of those sub-topics
  as images (at most 16, spread over the sub-topic, with the sub-topic's
  theorem), instead of a whole chapter. The teacher can choose other
  sub-topics, or tick exercises one by one; without a sub-topic, the whole
  chapter PDF is sent as before. The answers are still computed and checked
  by SymPy.
* **Nouveau quiz depuis le manuel** ("Créer un quiz" page, or the link on
  each sub-topic of the Manuel page): choose sub-topics (or exercises) and a
  number of questions; Claude reads those exercises (images) and writes new
  short questions in the same style, never copies (`POST
  /api/generator/from-manual`). The quiz then follows the usual steps
  (review, templates, SymPy answers, versions). Saved with classes, it is
  planned as an *original* quiz (not a rattrapage).
* **Accueil** (`/`): the latest quiz (mean and change since the previous
  one, share below 10), the class means quiz by quiz, the students below 10
  on their last two quizzes, the three weakest topics (each with a link to
  write a quiz on its chapter) and the planned quizzes (`GET /api/stats/home`).
* The demo data follows the manual: Quiz 1 to Quiz 8, one chapter each.

## Deploying on Vercel

1. Push this repository to GitHub.
2. Create a Postgres database: in Vercel, *Storage → Create → Neon*, attach it
   to the project (this sets `DATABASE_URL`), or paste a Neon connection string yourself.
3. *Add New → Project*, import the repository. Vercel detects Next.js; the Python
   function `api/index.py` and its `requirements.txt` are picked up automatically.
4. In *Settings → Environment Variables* add `APP_PASSWORD` and (optionally)
   `ANTHROPIC_API_KEY`, then deploy.
5. Open the site, log in, and load the demo data or import a file. Tables are
   created on the first request; there is no manual migration step.

How requests flow: the browser calls `/api/...` on the same domain; `next.config.ts`
rewrites them to the Python function, which serves every `/api/*` route
(FastAPI sees the original path). `proxy.ts` checks the password cookie first,
and the Python API checks it again.

### Python bundle size

Measured with a local `vercel build` (Vercel CLI 2026, `@vercel/python` 37):
the function bundle is **about 125 MB, against a 225 MB limit**. The
dependencies (numpy, scipy and pandas weigh about 250 MB together) are too big
to ship inside the bundle, so Vercel installs them when a new instance starts.
The first request after a pause can therefore be slow (cold start). Phase 2
adds `sympy` and `mpmath` (about 48 MB installed), so the estimate is now
about 175 MB, still under the limit (estimated from installed sizes, not
re-measured with a full `vercel build`).

`maxDuration` is 300 s because writing the templates of a long quiz can take
Claude a few minutes. 300 s is the Hobby plan's maximum with Fluid compute;
check your plan's limit if a deploy refuses it.

Uploads are limited to 4.5 MB by Vercel (the API refuses files above 4 MB).
