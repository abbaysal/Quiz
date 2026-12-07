"""Phase 2: similar questions ("Questions similaires").

Claude reads a quiz and writes, for each question, a parametric template
(templates.py). Python then draws parameter values (sample.py), computes
every answer and worked solution with SymPy (tasks.py), checks each answer
by an independent route (verify.py) and writes the documents (latex.py).
pipeline.py ties these steps together for the API. Claude never computes
an answer.
"""
