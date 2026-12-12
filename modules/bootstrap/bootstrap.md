# Project bootstrap

Use this procedure only when creating a new project-local skill.

## Gather a proposal

Resolve the project root first. Do not write files until the user accepts the proposal.

Gather and show:

- project name and a lowercase, hyphenated skill name;
- a stable objective plus scope, explicit non-goals, assumptions, evidence standard, and completion standard;
- initial formal records and typed relations to represent in the existing generated files;
- initial high- and low-priority tasks;
- whether existing project files should be referenced in the generated content;
- the proposed destination: `<project-root>/.agents/skills/<skill-name>/`.

Initialization may leave `current_focus.task_contract` null. Before substantive work begins, the confirmed task contract must add its `data:project` classification and derived control plan as described in `references/data-model.md`.

For an exploratory or research project, ask whether a separate content tree would help track questions and evidence gaps. If so, the initial proposal may include a **pending** outline with planning assumptions. The current initializer does not create arbitrary formal records, so place no tree in formal storage during initialization; accept any tree artifact later through the ordinary itemized project transaction. Ordinary projects need no tree.

Use stable IDs. Prefer `goal-*`, `task-*`, `decision-*`, `idea-*`, `attempt-*`, `evidence-*`, `artifact-*`, `question-*`, and `risk-*` prefixes. Supported relation types are `contains`, `depends_on`, `causes`, `supports`, `contradicts`, `tests`, `produces`, `supersedes`, `blocks`, and `derived_from`.

## Create after confirmation

Run:

```bash
python modules/bootstrap/init_project.py \
  --project-root /absolute/project/path \
  --skill-name example-project \
  --project-name "Example project" \
  --goal "Confirmed project goal" \
  --scope "Confirmed in-scope work" \
  --evidence-standard "Evidence required before accepting a claim" \
  --criterion "First confirmed completion criterion" \
  --high-task "First high-priority task" \
  --low-task "First low-priority task"
```

Repeat `--scope`, `--non-goal`, `--assumption`, `--evidence-standard`, `--criterion`, `--high-task`, and `--low-task` as needed. The initializer refuses an existing destination; do not bypass that refusal without a separate user-approved migration plan.

Then run:

```bash
python modules/validation/validate_project.py /absolute/project/path/.agents/skills/example-project
```

Read the initializer's `discovery` result before reporting completion:

- `current-scope` means the project root is the current working directory or an ancestor on Codex's upward repository-skill path. Report the invocation; if it is not detected after creation, restart Codex.
- `new-project-root-session-required` means the canonical child is outside the current conversation's discovery path. For a nested project intended to be called from its containing workspace, preview and register a directory symlink at `<workspace>/.agents/skills/<skill-name>` pointing to the canonical child. Resolve and validate its identity, refuse occupied names, and recheck discovery. Otherwise start a new session from `launch_directory`. Do not promise that the client has refreshed its catalog.

Read [derived skill and workspace file management](../../references/derived-skills.md) when the caller needs a parent-workspace entry or is a reusable skill that generates projects.

Keep the child project-local. Do not copy or link it into the user-level skill directory as an initialization side effect.

The generated layout separates authority and pending work:

```text
SKILL.md                  thin explicit project entry
framework/instance.json  identity, compatibility, schema, and ownership contract
project-instructions.md  project-specific user-owned instructions
state/     stable project contract, revision, current focus, and task board
records/   accepted typed records and relations
sources/   accepted source registry and access scope
work/      explorations and candidate tools; not yet accepted
views/     existing JSON/Markdown snapshots and explanatory HTML
index/     disposable retrieval state with explicit coverage metadata
packages/  handoffs and integration receipts
```

`views/project-map.json` and `views/project-map.md` remain generated from the same formal data in `state/`, `records/`, and `sources/`. The child normally uses read_context.py rules/open and selected node/task reads. JSON remains available for compatible programs and command-unavailable fallback; Markdown is available for requested review. They are implementation outputs, not an additional research-management structure. Both declare revision and non-authoritative status. Do not edit either to change project state. Continue reporting both created paths, validation result, initial revision, discovery status, launch directory and explicit invocation name. Do not claim initialization succeeded if validation fails.

The child does not copy the total skill's conditional protocols. On invocation it uses `framework/instance.json` to bind this project and delegates compatible shared behavior to the installed `long-term-project-manager`. Keep `project-instructions.md` project-owned so later framework updates preserve it.
