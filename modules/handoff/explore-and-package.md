# Explore and package

## Start exploration

Follow the generated project's `SKILL.md` and the total skill's read_context.py rules/open. Continue the saved current task when it matches the user's request, or use the task explicitly selected by the user. If neither exists, show available task entries and ask the user to choose; do not select the first high-priority item automatically. Read node/task details and relevant protocols as needed, confirming or reusing the task contract before acting. If the context command is unavailable, inspect the full project instructions and compatible JSON navigation and report the limitation; do not load every representation by default.

If this project has an accepted research content tree, follow the task's reference to its tree artifact and relevant node IDs; follow all relevant dependencies and read the full required reports, instructions and authorized inputs. For a delegation read task.delegation in full and follow references/research-content-tree.md. Stop for missing or conflicting context. Check their dependencies, evidence gaps, and outstanding questions. The tree informs exploration and later task proposals but never creates or reprioritizes a task by itself. A project without a research tree follows the ordinary task route.

When choosing **future** research work, begin with the accepted tree's unresolved nodes and evidence gaps, then derive candidate tasks. The current task map identifies already confirmed work; it does not determine the research structure. User acceptance is the boundary between a candidate from the tree and a task on the board/map.

Do not change `state/`, `records/`, `sources/`, `views/`, `index/`, or `packages/archive/`. Keep pending exploration notes under `work/explorations/`; broadly retain intermediate candidate tools with the task catalog under `work/candidate-tools/<task-id>/`, following `references/tool-reuse.md`. Work on ordinary project artifacts only when the contract permits it.

Record:

- tools and skills inspected;
- why an existing tool was reused, adapted, or not useful;
- candidate tools created and how they were tested;
- findings and supporting evidence;
- failed attempts and conditions under which they failed;
- open questions and possible next tasks.

For a project using a research tree, also record proposed tree-node additions or revisions, evidence and counter-evidence references, changed gaps, and the reason for each change. Keep them pending in `work/`. For each possible next task, identify the tree artifact and node IDs it would advance, the specific gap and dependencies, the expected verifiable output or acceptance evidence, and how the tree should be reviewed after the task. One task may address several nodes, and one gap may yield several task candidates. Do not equate a completed task with a resolved research question.

A failed direction is worth proposing as a formal `attempt` only when it records what was tried, why it failed, failure conditions, retry conditions, and minimal reproduction or key evidence. Leave ordinary logs, caches, duplicate output, and meaningless intermediate files out of formal proposals.

When progress changes the next decision or the conversation is ending, update the task notes and submission in the project workspace. A new conversation opens the same project and reads those files for review. Continue below only when the user requests a separate task transfer and the recipient cannot read the same task folder.

## Tool review before archival

Before closing the long task or archiving its report, run the shared tool review with --save and show the candidates. The first decision selects reuse/reference value and total/child ownership. Organize selected items, validate them, and obtain final acceptance before archival. Keep explicitly deferred items available and include their locations in continuation or final notes. Task-local candidates can be called again during the same long task. Tool and research-material roles are distinct.

## Create a handoff draft

Use the schema in `modules/handoff/handoff-schema.json`. `proposed_changes` are proposals only. Every proposal needs a stable `change_id`, an operation, a target, a reason, and the proposed value.

Prepare a preview first:

```bash
python modules/handoff/handoff.py preview \
  --project-skill /absolute/project/.agents/skills/example-project \
  --handoff /absolute/path/handoff-draft.json \
  --output /absolute/path/task-name.llmpack
```

Add artifacts with repeated `--artifact SOURCE=artifacts/RELATIVE_PATH` arguments. For a research-task submission, attach the Markdown report as `artifacts/report.md` and include the proposed research-node links in the draft. The preview shows the bound project, task, revision, destination, source and archive paths, sizes, hashes, exclusions, and no-upload boundary. It does not create the final package.

Show the concise preview to the user. After one approval of that exact preview, run the same arguments with `export` and add the returned preview hash:

```bash
python modules/handoff/handoff.py export \
  --project-skill /absolute/project/.agents/skills/example-project \
  --handoff /absolute/path/handoff-draft.json \
  --output /absolute/path/task-name.llmpack \
  --approved-preview-sha256 <preview_sha256>
```

The exporter refuses a missing or stale approval hash. Symlinks and non-regular files are rejected. Do not include the private machine profile or credentials. Package approval authorizes local creation only; it does not accept any proposed change during later integration.

The current package schema limits each entry to 256 MiB, the total uncompressed payload to 512 MiB, and the payload to 1,000 entries. Split larger evidence outside the package and include an accepted reference instead.

Run `verify` on the completed package and report its path, package ID, base revision, and SHA-256 digest. The package provides integrity, not sender authenticity.
