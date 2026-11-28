# CareOps AI Agent Pack

This pack contains implementation instructions for the CareOps AI
recruitment assessment project.

## Files

-   `AGENTS.md` --- top-level coding-agent instructions and project-wide
    engineering rules.
-   `.agents/skills/careops-document-intelligence/SKILL.md` --- reusable
    agent skill for document ingestion, extraction, validation,
    reconciliation, review, search, and evaluation.
-   `docs/pipeline.md` --- detailed end-to-end processing pipeline, data
    entities, failure handling, and acceptance walkthrough.

## How to use with a coding agent

1.  Place these files at the root of your project repository, preserving
    the directory structure.
2.  Open the repository in your coding-agent environment.
3.  Ask the agent to read `AGENTS.md` and the CareOps skill before
    making changes.
4.  Ask it to inspect the repository and create a requirements checklist
    before coding.
5.  Implement the P0 vertical slice first, then P1, then P2.
6.  Require tests and actual measured results before claiming
    completion.

## Suggested first instruction to your coding agent

Read `AGENTS.md`,
`.agents/skills/careops-document-intelligence/SKILL.md`, and
`docs/pipeline.md`. Inspect the repository and runtime without
overwriting existing work. Convert the assessment requirements into a
traceable checklist. Then propose a phased implementation plan, identify
risks/dependencies, and begin with the smallest end-to-end vertical
slice: upload one PDF, extract text/OCR as needed, extract invoice
fields into a strict schema, run deterministic validation, persist the
result, and display it in the frontend. Do not claim a feature is
complete until it runs and is tested. Do not invent extracted values or
evaluation metrics.

## Important implementation notes

-   The recruitment assessment is the authority for required file
    formats, tasks, and deliverables.
-   The healthcare-oriented product framing is a proposed demonstration
    context, not evidence of Care Guide's internal systems or actual
    client records.
-   Use synthetic demonstration documents. Do not use real patient
    information or confidential company data without explicit
    authorization.
-   Keep semantic search optional until keyword search and the core
    workflow are reliable.
-   Use a deterministic validation engine for financial arithmetic; the
    LLM extracts facts but does not approve or calculate invoices.
