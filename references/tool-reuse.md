# 【工具复用】

术语及【】记法以[共用术语表](glossary.md)为准。本协议用于框架开发及【子 Skill】的工作。【工具】执行处理、生成、计算或检查；【原始材料】被研究或引用。按实际用途分类：代码被研究时可以是材料，小型中间脚本也可以保留为【候选工具】。有参考价值的实现同样可以保留。

【候选工具】及其背景、使用证据留在【临时工具目录】，当前长【任务】中可继续查找和调用。第一次由用户选择保留价值及【共用工具库】／【项目工具库】归属，整理验证后第二次接受最终文件、说明和目标，再登记入库。这里的入库不等同于将【研究报告】连接到【研究树】的【归档】。

## Discover and retain during work

Before writing another helper, search the framework commands, total skill's personal library, current project's archived tools and current long task's candidates. Load detail only for relevant matches. Direct reasoning remains appropriate when tooling adds no useful reliability or reuse.

```bash
python scripts/tool_reuse.py --project-skill CHILD --task TASK find --query "purpose"
```

For framework development use `--workspace CHECKOUT` instead of `--project-skill`. This explicitly supports a framework checkout without pretending it is a child project. Long tasks follow the user's confirmed task scope, not a time or file-count threshold.

Register small scripts broadly, without requiring prior generalization. Supply a metadata JSON with `kind: "tool"`, `tool_id`, `title`, `purpose`, `background`, `inputs`, `outputs`, `dependencies`, an `entry` argv list (which can initially be empty), and `validation` with status (`untested`, `limited`, `verified`, `failed`) and a specific summary. Repeat `--source SOURCE=RELATIVE_NAME` to snapshot the exact selected files; originals remain untouched.

```bash
python scripts/tool_reuse.py --project-skill CHILD --task TASK register --metadata metadata.json --source helper.py=helper.py
```

Candidates stay under `work/candidate-tools/<TASK>/`, with `catalog.json`, `tmp/`, `organized/`, `reviews/` and `evidence/`. They can be found and used within the task before formal archival, within the existing task contract. `find` returns metadata and argv templates, not automatic execution. Substitute explicit inputs, output and project paths before using the existing execution tool. A reference tool is labelled non-callable. Save this task catalog's location in continuation notes.

`record-use --id ID --evidence evidence.json` records the actual command argv, input identifiers/hashes, environment, tool version, observed result (`passed`, `failed`, `not-run`) and summary. It does not execute a command or infer acceptance from an exit code. Identical observations are deduplicated. Reuse evidence only while its inputs, tool files, environment and claim still match.

## First review before the long task is archived

```bash
python scripts/tool_reuse.py --project-skill CHILD --task TASK review --save
```

Present the generated Markdown and JSON, covering purpose, background, actual use and validation. The user chooses `keep`, `defer` or `discard`. For `keep`, the user selects `value: reusable|reference` and `destination: total|child`. `screen --decisions FILE` requires the current review's `preview_sha256` and an `items` list containing these decisions and `tool_id`. Omitted items stay pending. Discard removes the candidate snapshot only; original task code and the decision/evidence remain.

Prepare only user-selected items:

```bash
python scripts/tool_reuse.py --project-skill CHILD --task TASK prepare --id ID --version 1
```

Edit the returned bundle and proposal. Reusable tools need a meaningful argv entry, parameters, input/output description and dependencies. Reference tools can keep an empty entry and explain their method, assumptions and limitations. Validate the relevant behavior and record its exact scope. Do not label an untested script verified. The proposed ownership/value must still match the user's selection.

## Final review and archival

`archive-preview --id ID` returns the complete organized metadata, file hashes, source and final destination. Present these results and validation to the user. Only the user's acceptance of this final version authorizes `archive --id ID --approved-preview-sha256 DIGEST`. Modified code, metadata or destination invalidates approval.

Child tools are staged with `--operation PREPARED_TRANSACTION`. Run `project_transaction.py preview`. Show the digest-bound `archive-tool` item separately and use the [transaction decision template](commit.md) to record the user's choice. Accepted tools are immutable artifact records and versioned files beneath `records/materials/tools/`; updated tools use higher versions. The formal record store is the project tool directory authority. Task closure or report archival with unresolved candidates asks for review; explicitly deferred items can remain for later without blocking research results.

Total-skill tools go to the personal library at `~/.local/share/ltpm/reusable-tools/`, configurable with `--library-root` for explicit locations and isolated testing. The total skill's shared search program is its entry. The library is outside framework installation/distribution, has its own versioned bundles, index and receipts, and retains history. It is not a global project-state store. Keep concrete project data at the project; review what belongs in the shared tool. Equal tool IDs from unrelated origins never silently merge.

Framework-development choices of `child` mean this checkout's development tool library, `development/tools/`, excluded from user runtime distribution. Use the existing developer checkout and Git; no managing child Skill is required. Developer review sources can be retained there before final archival, labelled with their pending status. A framework-owned built-in command is a separate ownership class listed in `references/tool-catalog.json`. Making a personal or project tool part of a framework release is a separate development decision.

## Failure and continuity

Failed organization leaves candidates available. Failed publication rolls back the new version when possible; an interrupted, complete version can reattach its index through an idempotent retry. Failed candidate-status synchronization is reported separately from successful publication. Child candidates remain visibly staged until the formal transaction commits. Search reports scopes and status without scanning other projects or executing files. The project page shows candidate and archived project tools, including unreadable-catalog gaps.

Both review stages are itemized user decisions. They are independent from research-tree edits, task status, report acceptance and ZIP transport. A long task's final report records deferred items and their locations.
