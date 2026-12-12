# Verify, propose, and integrate

Never execute imported code during unpacking or review.

## Verify and unpack

```bash
python modules/handoff/handoff.py verify /absolute/path/task.llmpack
python modules/handoff/handoff.py check-destination /absolute/path/task.llmpack \
  --project-skill /absolute/project/.agents/skills/example-project
python modules/handoff/handoff.py unpack /absolute/path/task.llmpack --output-dir /new/empty/directory
```

The unpacker verifies safe relative paths, the exact manifest member set, sizes, and SHA-256 hashes before writing output.

`check-destination` enforces the project ID boundary and reports whether the base revision and compatible write binding permit a normal integration. A project mismatch fails. A stale revision or legacy/incompatible child may still be reviewed read-only, but no item may be committed as an automatic merge.

## Proposal phase

Read the handoff and only the formal records needed to understand its references. Present every `proposed_changes` entry separately, preserving its `change_id`.

For each item let the user:

- accept exactly as proposed;
- accept with an explicit modification;
- reject;
- defer for more analysis.

Also present candidate tools separately with their purpose, validation, dependencies, risks, and expected reuse.

## Commit phase

Before writing, summarize the exact accepted operations. For an accepted research report, place the reviewed Markdown in the task’s `work/explorations/<task-id>/report.md` without overwriting a different pending draft, and use `stage-report` to put it in the transaction candidate. Follow [the report archival protocol](../../references/research-content-tree.md#review-and-commit) for node links and the separate tree decisions. Follow `references/commit.md`. Run `project_transaction.py preview` on the candidate, list each difference, record the user's decisions in a copy of the template, and preserve the review and any receipt. Never edit either file under `views/` or `index/` as the source of a change. Record rejected or deferred ideas formally only if the user separately accepts that archival change; otherwise leave them in `work/` or the package.

Archive the original `.llmpack` plus an integration receipt containing the package ID, old and new revisions, each change decision, and the user's tool-retention decisions.
