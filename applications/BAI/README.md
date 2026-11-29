# Biblical AI (BAI)

Biblical AI is a CAIF application investigating Christian ethical formation for AI safety in three stages.

1. **Initial formation.** Define a Bible-grounded Principle Base for eventual model fine-tuning. P0-A specifies and validates [PB-Core v0.1](pb-core/PB-CORE.md).
2. **Discipleship formation.** Explore Bible study, WWJD discussions, devotional reflection, and human-reviewed model updates.
3. **Practical evaluation.** Evaluate trained models on previously unseen ethical dilemmas.

Christian interpretations and proposed behavioral implications live in this application. Future integration can use CAIF's [Bible reference normalization capability](../../capabilities/bible-reference-normalization/) and [shared contracts](../../shared/contracts/) for normalized references, evidence, citations, and review decisions.

From the repository root, run the synthetic M0 harness tests with the project virtual environment.

```sh
PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -m unittest discover -s applications/BAI/tests -p 'test_m0_runner.py'
```

See the [project context](docs/BAI-PROJECT-CONTEXT.md) for the research stages and data handling boundaries.
