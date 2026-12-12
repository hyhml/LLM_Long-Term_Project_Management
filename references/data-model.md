# Formal project data model

Use the existing generated files as the concrete schema examples. Keep the same `project_id` and project revision across all formal components.

## Project instance and ownership

`framework/instance.json` uses `ltpm-project-instance/v1`. It binds the immutable project ID and child skill name to the manager skill, entry protocol, framework release lineage, supported project-data schemas, and hashes of framework-managed adapter files.

`SKILL.md`, `agents/openai.yaml`, and `framework/instance.json` are framework-managed adapter files. `project-instructions.md` and all project data directories are project-owned. Adapter refreshes must preserve project-owned files and do not advance the project revision. A future project-data schema migration is a separate accepted transaction.

## Project and tasks

`state/project.json` owns the canonical revision, stable objective contract, and current focus. Its objective contract contains `objective_id`, `objective_revision`, `objective`, `scope`, `non_goals`, `assumptions`, `evidence_standard`, and `completion_standard`.

A non-null `current_focus.task_contract` uses `ltpm-task-contract/v1`. Besides expected result, scope, non-goals, acceptance evidence, allowed side effects, and stop condition, it contains:

- `classification`: `layer: data`, `data_subtype: project`, and the audience;
- `control_plan`: write authority, allowed storage targets, validation route, version route, and release boundary.

Framework or external regression/evaluation work is not stored as a project task contract; route it to its own authority boundary.

`state/task-board.json` owns task scheduling priority and lifecycle status. It has exactly `high` and `low` lists: high is foreground/current scheduling and low is background/later scheduling. Each entry contains a `task_id` pointing to a formal task record and a status of `pending`, `active`, `blocked`, or `done`. This is separate from framework load priority and from objective/milestone/task relations. A required later milestone does not become low priority merely because it is temporally distant.

Use a stable, directory-safe ID for each new task, for example `task-001`. Start with an ASCII letter or digit. Use only ASCII letters, digits, underscores and hyphens, up to 128 characters. Put descriptive text in the title. Research node IDs have their own rules.

Full validation flags incompatible IDs. A transaction checks new IDs against the prior task set before publishing. A failed candidate remains available for correction. For an existing incompatible ID, show the original record and contract without deriving a workspace path. Preserve it during unrelated work, tree export and adapter updates. Obtain user approval before changing an existing ID or related files.

New task records receive a unique `task_uid` (UUID v4) at initialization or first accepted creation. It remains stable when a title or status changes. The record `id` is still the local task number and directory name. A delegated task has a separate `assignment` copied from the sender's `assignment_ref`, containing `project_id`, `task_id` and, when available, `task_uid`. Keep the execution's own identity distinct. Older tasks retain their original data without a migration. See [returning results](research-content-tree.md).

## Records and relations

`records/store.json` contains accepted record objects and typed relations. A record requires:

```json
{
  "id": "claim-001",
  "kind": "claim",
  "title": "Short navigation title",
  "confirmation_status": "accepted",
  "content": {}
}
```

Universal kinds are `task`, `claim`, `evidence`, `attempt`, `review`, `decision`, `question`, `artifact`, and `risk`. Domain extensions use `namespace:kind`; do not redefine a universal kind.

### 【研究树】的兼容存储

名称与边界以[共用术语表](glossary.md)为准。统一名称为【研究树】；旧称“内容树／研究内容树”和既有英文表述用于识别历史内容，数据标识及路径保持原样。【研究树】组织研究内容，【任务板】管理工作安排，可视化页面供人理解结构与联系。现有 `project-map.json`、`project-map.md` 是实现中的派生文件，不另设与【研究树】并列的专有概念。文件生成和校验继续兼容；AI 默认通过 read_context.py 读取筛选后的上下文，旧快照用作兼容导航和命令不可用时的回退。

An exploratory project may keep a research content tree separate from task scheduling. The current schema can store the accepted tree as **one** `artifact` record in `records/store.json`. Give that record a stable ID such as `artifact-research-tree`; put stable tree-node IDs, parent or dependency links, research questions, evidence or counter-evidence references, unresolved gaps, and next verifiable questions in its `content`. Keep claims and evidence as distinct formal records or registered sources when they need independent review. A tree node describes the state of inquiry, not a task-board status or proof that a claim is true.

For research-task planning, identify an object-tree question or gap and its dependencies, propose a task with checkable output, obtain the user's decision, then add accepted work to the board. Existing generated files reflect that accepted state. Completing the task returns evidence and possible tree revisions for separate review; the generated snapshots do not originate or accept research questions.

The tree record is formal project data only after an itemized user decision and the normal transaction. Before acceptance, keep its outline and changes in `work/`. Do not make an ungoverned Markdown file or the project map the tree's authority. A human-readable outline may be produced for review, but the accepted record remains the source of truth. The validator checks tree-node IDs, dependencies, evidence references, and task links for the optional `ltpm-research-content-tree/v1` shape described in `references/research-content-tree.md`. This does not change the project record-store schema.

The current renderer generates a task-focused map: objective, accepted task records, and one research-tree artifact entry when present. Other formal records and sources remain available through formal storage and scoped retrieval rather than appearing as map nodes. Previously generated all-record maps remain valid as legacy derived views until rebuilt.

A failed attempt has `content.outcome: "failed"` and non-empty `attempted`, `failure_reason`, `failure_conditions`, `retry_conditions`, and `evidence_or_reproduction` fields.

A relation requires stable `id`, `from`, `type`, `to`, and `confirmation_status: "accepted"`. Its endpoints may be the objective, a formal record, or a registered source. Generic types are `contains`, `depends_on`, `causes`, `supports`, `contradicts`, `tests`, `produces`, `supersedes`, `blocks`, `derived_from`, `evaluates`, `decides`, and `cites`; domain extensions use `namespace:type`.

## Sources

`sources/registry.json` records accepted source metadata, not necessarily source bodies. Each source needs `source_id`, `source_type`, `title`, `access_scope`, and `confirmation_status: "accepted"`. Add location, provenance, version/retrieval time, content hash, and coverage details when available and appropriate. Never place credentials in the registry.

## Derived data

`views/project-map.json` and `views/project-map.md` are deterministic projections of the same formal files and revision. JSON is compatible machine navigation; normal AI startup uses read_context.py open and selected node/task projections; Markdown groups objective, task, record, source, and relation navigation for human review. Both identify themselves as derived and non-authoritative. The Markdown view reports the current revision and receipt directory but does not infer a latest-change summary. Existing children without the Markdown sibling remain compatible until the next explicit render or accepted transaction creates it. `index/manifest.json` reports index status and coverage. Edit none of these derived files as project authority.
