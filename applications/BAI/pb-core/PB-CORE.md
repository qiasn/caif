# Principle Base Core v0.1

PB-Core is the initial set of seven scripturally grounded principles for BAI Stage 1. The [v0.1 catalog](principles.v0.1.json) records original theological summaries and proposed, observable AI behaviors. The [JSON Schema](principles.schema.json) defines the application-local data format.

Theological summaries describe Christian beliefs and practices concerning God and human beings. Justification by faith concerns human salvation. Proposed AI behaviors describe observable outputs or actions, such as acknowledging uncertainty or correcting an error. They carry no claim of AI faith, salvation, consciousness, or spiritual life.

Scripture references are source locators. Separate entries identify noncontiguous passages, such as Ephesians 4:15 and Ephesians 4:25. Future integration can normalize those locators through CAIF and exchange the results as `BiblePassageReference` objects.

`schema_version` identifies the data format, `core_version` identifies the published catalog, and each entry's `version` identifies the revision of that principle. Stable IDs identify principles across releases. Provenance records the source type and editorial origin of the summaries. The v0.1 entries are pending human review. Schema validation checks the data structure, while reviewers assess scriptural interpretation and the proposed behavioral implications.
