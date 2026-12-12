# Formal project transaction

Use this protocol for task changes, exploration archival, handoff integration, candidate-tool retention decisions, relation changes, source registration, and project-contract revisions.

Read `references/data-model.md` before constructing or editing formal objects.

Before preparing a candidate, confirm that the accepted task contract classifies the work as `data:project` and names its write authority, storage targets, validation route, project-version route, and project-local release boundary. Route framework, regression/evaluation dataset, machine-environment, and private-user writes to separately authorized locations.

The transaction tool first requires a `compatible` project binding. A legacy, ambiguous, modified, or schema-incompatible child remains inspectable but cannot open or commit a formal transaction.

Transaction candidates persist only project-management data and derived files. Complete skill entry files are assembled temporarily outside the project for validation, so pending or committed work cannot become another discoverable child skill.

## Prepare

Read the current revision and create an isolated candidate:

```bash
python scripts/project_transaction.py prepare \
  --project-skill /absolute/project/.agents/skills/example-project \
  --operation-id descriptive-operation-id
```

Stage proposals only in the printed candidate directory. Keep the live files untouched. Include only project data and staged reports or tools. A proposed status such as `done` requires its own approval.

Keep epistemic roles separate: a `claim` states an assertion, `evidence` records support, `attempt` records an action and outcome, `review` records an evaluation, and `decision` records an accepted project choice. Connect them with typed relations instead of collapsing them into one conclusion.

For an optional research content tree, propose changes to its accepted `artifact` record separately from changes to individual claims, evidence, sources, or tasks. Show the old and proposed tree nodes, their stable IDs, dependency and evidence references, changed gaps, and remaining uncertainty. A task proposal may cite relevant node IDs in `content.research_tree_refs`, with its gap, acceptance evidence, and intended tree review after completion. The validator checks the optional shape and references described in `references/research-content-tree.md`; the maintainer still judges whether the proposed relationship is meaningful. Only accepted task proposals change `state/task-board.json`. Tree changes never imply a new task, a task priority, or a completed scientific claim. Itemized tree and task decisions may enter one accepted revision, but neither decision silently approves the other.

For research planning, present the causal chain in the proposal: accepted tree node and evidence gap → candidate task and acceptance evidence → user decision → accepted task-board change. After execution, propose evidence and tree revisions separately from any task-status change. A completed task may leave its originating tree question open.

## Preview and ask

```bash
python scripts/project_transaction.py preview --project-skill CHILD --operation-id OP
```

Show a numbered list of the affected objects and before → after values. Call out additions, removals, dependencies and effects. Open `proposal_file` for truncated values and inspect relevant staged bodies. Leave judgments to the user. List each changed field or list entry separately, even within one node. Structure independent judgments as distinct entries (e.g. `user_ideas`). A prose field stays whole. If its parts need different decisions, restage and preview them separately. New records and objective contracts are units. Each new report link is separate and requires its report. Keep `objective_id` stable and increment `objective_revision` once for an approved contract revision.

Copy `decision_template` to a working JSON file outside the candidate. Keep `preview_sha256` and every `change_id`. Fill only `decision` and `reason` from the user's choices. Use `accepted`, `returned` (revise), `rejected` or `deferred`. Record feedback verbatim when supplied, otherwise leave the reason empty. An unanswered item stays blank until decided. The legacy `accepted-with-modification` applies only to an already reviewed, revised value. Never treat an instruction to revise as approval.

Run a new preview after edits. On explicit reuse, pass `--previous-decisions FILE` to preview with the prior completed ledger from this operation and base. Show `carried_forward` and ask about changed items. Old unbound ledgers require a fresh review.

## Commit

```bash
python scripts/project_transaction.py commit \
  --project-skill /absolute/project/.agents/skills/example-project \
  --operation-id descriptive-operation-id \
  --decisions /absolute/path/decisions.json
```

The tool recomputes the preview, checks complete decisions, and replays only accepted edits against the base. An invalid combination stops before publication. Ask about dependencies and preview revisions again. The tool checks final content, advances one revision, rebuilds views, marks the index stale and writes a receipt in `packages/archive/receipts/`. With no acceptance it records the review and returns `committed: false` without changing the revision.

## Recover prior work

`python scripts/project_transaction.py history --project-skill CHILD --operation-id OP` locates full proposals, decisions and feedback in `work/transactions/OP/reviews/`. Referenced new report and tool bytes are stored once per digest there. A review records a decision. Check the receipt for publication. Preserve rejected work as experience outside the accepted tree. Ask separately before incorporating any lessons. Revise a pending candidate in place or use `prepare --revises OLD_OP` with a new operation ID after publication.

Fully approved commits remove the managed candidate copy. Mixed outcomes and unrecognized files retain the candidate. Plans, reviews and receipts stay available. Older frameworks may have left committed candidates containing `SKILL.md`. Inspect them without mutation:

```bash
python scripts/project_transaction.py cleanup-preview \
  --project-skill /absolute/project/.agents/skills/example-project
```

Present every eligible and excluded operation. After the user approves the exact preview SHA-256, run:

```bash
python scripts/project_transaction.py cleanup-committed \
  --project-skill /absolute/project/.agents/skills/example-project \
  --approved-preview-sha256 <approved-sha256>
```

Cleanup requires matching committed plans and receipts, refuses a stale preview, leaves pending or unproven candidates untouched, does not advance project revision, and writes a separate cleanup receipt.

This is a framework workflow transaction with in-process rollback. It is not crash-atomic storage: immutable snapshots and an atomic `HEAD` remain proposed in ADR-0001. Never claim stronger guarantees.

## Reviewed tool artifacts

Use references/tool-reuse.md for the two user review stages. Child tool archival returns a digest-bound archive-tool decision and stages versioned program files in the existing transaction. Include that accepted decision in the ledger; validate immutable old versions, publish new tool files with the same project revision and receipt, and refresh the project page. Closing a task or archiving its report checks task-local candidates; unreviewed or still-organizing items require review, while explicitly deferred items can stay pending. Total-skill personal tools and framework-development tool libraries publish separately from project transactions and retain local receipts.
