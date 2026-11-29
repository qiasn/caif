# BAI Agent Instructions

- Use `/home/cbtang01/git/caif-bai/.venv/bin/python` for Python commands and tests. Do not silently substitute the system Python.
- Work only within `/home/cbtang01/git/caif-bai/applications/BAI/` unless the user explicitly authorizes work elsewhere. Do not modify CAIF shared components or sibling applications without authorization.
- Preserve protected evaluation data, evaluation outputs, and every prior PB-Core, training, and evaluation dataset version. Do not overwrite or repurpose released files; add a new version when explicitly authorized.
- Never approve training examples, change review status, mark examples training-eligible, or resolve human-review decisions automatically. Approval and eligibility require explicit human decisions recorded for the exact revision.
- Do not download models, run training/fine-tuning, run protected evaluation cases, commit, push, or change system packages/drivers without explicit user approval. Keep evaluation materials out of training, prompt development, checkpoint selection, and retrieval indexes.
- Before edits, explain the proposed change and its scope. After edits, run appropriate focused tests with the required `.venv` interpreter when feasible, and report test results and any blockers. Do not treat passing structural tests as theological, safety, or dataset approval.