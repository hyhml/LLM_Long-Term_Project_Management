# 【研究树】与研究工作协议

术语及【】记法以[共用术语表](glossary.md)为准。讨论研究对象及其组成关系，在【研究树】中保留用户想法、已有认识和待研究问题；【研究节点】可以是对象的某个组成部分或关系。首次建立及后续修改由用户确认。【任务】可由用户独立提出，也可沿【研究树】展开，确认后在独立【任务区】执行，【任务板】负责排程。已有项目尚未建立【研究树】时仍可继续原有工作。

## Formal shape

One accepted `artifact` record in `records/store.json` may have `content.schema: "ltpm-research-content-tree/v1"`. Its `content.nodes` is a non-empty list. Each node has a stable `node_id`, `title`, `question`, `parent_id` (string or `null`), `depends_on` (node IDs), `evidence_refs` (formal record or registered source IDs), `evidence_assessment` (a qualified statement, not a truth verdict), and `open_gaps` (strings). The validator checks uniqueness, existing references, and cycles. There may be at most one such tree artifact per project. Other projects need no tree.

```json
{
  "id": "artifact-research-tree",
  "kind": "artifact",
  "title": "Research content tree",
  "confirmation_status": "accepted",
  "content": {
    "schema": "ltpm-research-content-tree/v1",
    "workflow": "object-centered",
    "nodes": [{
      "node_id": "question-001",
      "title": "Example question",
      "question": "Which evidence distinguishes the alternatives?",
      "parent_id": null,
      "depends_on": [],
      "evidence_refs": [],
      "evidence_assessment": "No independent check yet",
      "user_ideas": [{"text": "Check whether the two alternatives can coexist.", "status": "idea"}],
      "open_gaps": ["Compare the alternatives under the same conditions"]
    }]
  }
}
```

An accepted task can link to tree nodes through `content.research_tree_refs`. Each link has a `node_id`, `evidence_gap`, non-empty `acceptance_evidence` list, and `tree_update_after_task`. The validator checks that the node exists and these planning fields are present; it does not judge whether the proposed task is scientifically useful. A task can link to several nodes. A gap may inspire several candidate tasks.

Use `workflow: "object-centered"` on a user-approved tree to include it in the existing generated snapshots. These files represent 【研究树】 content; they do not add a parallel research-management concept. `user_ideas` is optional; its statuses are `idea`, `current`, and `superseded`. Use the project's own domain structure. For example, a process-design tree can follow the layers of its design model, then expand reactor and separation design at the relevant nodes. Keep ideas concise and leave longer arguments in reports. Cite original materials in the reports using stable identifiers, locations and versions where available.

## 【任务区】与【研究思路记录】

When proposing a task, use a [directory-safe task ID](data-model.md) such as `task-001`. Titles can use Chinese and punctuation. After task confirmation and agreement on its contract, open the existing task's workspace:

```bash
python scripts/research_work.py --project-skill CHILD start-task task-001
```

Keep the contract and referenced nodes in `work/explorations/<task-id>/task.md`. Add `notes.md` and `files/` if useful. Write the submission under `report.md`. Use distinct task IDs for parallel work. The maintainer reads the submission directly from the same project directory, even after switching conversations, and reviews it with the user. At a pause, update the task notes with what was done, what remains, and the next action.

On request, summarize a discussion with no specific task and save it for review:

```bash
python scripts/research_work.py --project-skill CHILD save-discussion discussion-id /path/to/summary.md
```

Repeat `--node NODE` to associate a note with branches and use `--title` for its label. Existing Markdown notes remain usable. `register-discussion ID --node NODE` adds associations without rewriting the note.

## 用户发起的【集中整理】

Start this only when the user requests a round of review. `list-discussions` reports pending, reviewed and changed-after-review notes. Preparing a review snapshots the current tree, selected note hashes and report references, and creates a proposal to complete:

```bash
python scripts/research_work.py --project-skill CHILD prepare-review --review-id round-1
```

Select notes with repeated `--discussion ID`, branches with `--node NODE`, or existing reports with `--report ID`. Read the selected notes and reports. Synthesize user ideas, reasons, tensions, unresolved questions and cross-branch findings into `work/reviews/round-1/proposal.md`. Show the resulting proposed node changes and their sources to the user. Preparation alone changes no formal content or note status.

After itemized approval, prepare a normal transaction and stage the reviewed synthesis:

```bash
python scripts/project_transaction.py prepare --project-skill CHILD --operation-id review-round-1
python scripts/research_work.py --project-skill CHILD stage-review --review-id round-1 --record-id review-001 --title "Accepted synthesis" --operation review-round-1 --discussion discussion-id
```

The returned `record-review` decision binds the synthesis content digest. Repeat `--discussion` only for notes the user accepts as processed in this round. Omitted notes remain pending. Stage proposed tree edits separately. Run `project_transaction.py preview`, present the synthesis and tree changes for individual decisions and follow [the transaction protocol](commit.md). The program rechecks the prepared revision and input hashes at staging and commit. Accepted reviews retain the full snapshot, original proposal and processed note versions. Notes remain at their original paths; editing one after review makes its new version pending again.

## 纵向【原始材料】与【横向材料目录】

During report archival, repeat `stage-report --source-ref SOURCE_ID` to link registered materials to a report. Original materials primarily belong to their project, branch or task and remain at their existing vertical storage locations. Register the original location in the source’s optional `location`. The horizontal registry is a directory of locators and citations. A report can cite several sources and serve several nodes; some sources can be reused across branches. Old reports without this optional field remain valid. Register explicitly authorized existing UTF-8 bodies in a source's optional `search_text_paths` list. Then use `search_project.py --project-skill CHILD --scope materials --query TEXT`. It returns matching materials with linked reports and nodes, plus searched and unavailable coverage. See `retrieval.md` for limits. For metadata-only lookup across explicitly named projects, use `coordinate_projects.py --materials` with repeated project paths; it returns each source’s project, original location and citation links. Read the selected original only when needed.

## Human explanation of the project

New projects include `views/project.html`. When the user asks to view the research tree, run `render_project_page.py --project-skill CHILD` on the bound project and return the page link. The first accepted tree also creates the page for an older child without HTML. Later formal commits and cross-device restore refresh it. A project without an accepted tree shows a waiting state and retains its task workflow.

The page centers this project's actual research tree. Parent relationships determine the hierarchy and dependencies appear as directed dashed links, either for the selected node or through the global toggle. Multiple top-level branches, collapse/expand, zoom, pan, node search and keyboard navigation use one shared renderer. Selecting a node shows its question, user ideas, evidence assessment, open gaps and linked reports, discussions, tasks and original-material locations. A report can remain linked to several nodes. Pending notes stay distinct from accepted tree content.

The default page embeds compact metadata, bounded note excerpts and project commentary. Report and original-material bodies remain at their file links. Material search covers metadata by default. To explicitly include already-authorized searchable material text, regenerate with `--include-material-text`; the file/total limits and coverage gaps still apply. Automatic refresh returns to the lightweight default. It does not persist body embedding as a project preference. AI continues using compact navigation and selectively loaded rules and records. Browsing never changes accepted content.

`project-commentary.md` holds user-authored explanations of why this project is organized this way. Page generation preserves that file. Changes to the project revision, framework version or explanation digest prompt review. After discussing and correcting the explanation, run `research_work.py --project-skill CHILD review-commentary` to acknowledge it. Normal commits and note-saving refresh existing pages. Manual file edits require a fresh render. The page is a snapshot, and its controls change the display only.

## 【研究报告】的【归档】与【正式事务】

Show the user the report, task-board decision and any tree delta as separate items. Tree changes use `add-record`, `update-record` or `remove-record` against `records/store.json#<tree-id>`. Accepted report bodies are immutable. Archive a revision as a new report record with `--previous EXISTING-REPORT-ID`.

```bash
python scripts/project_transaction.py prepare --project-skill CHILD --operation-id archived-review
python scripts/research_work.py --project-skill CHILD stage-report --operation archived-review --report-id report-001 --title "Research report" --task task-001 --node node-a --node node-b
```

Use `--discussion ID` for a retained discussion instead of a task. Repeat `--node` to link one report to several nodes; omit it for a project-level report in Research progress. Stage proposed task and node edits in the same candidate. Run `project_transaction.py preview`. List the `archive-report` item, each `link-report`, task status and each changed judgment separately. Follow [the transaction protocol](commit.md) using the generated template. A report accepted without links remains at project level. Adding a deferred link later requires a new report version under the immutability rule. If the tree changed after preparation, review the report and proposed tree changes against the latest revision and prepare again. Task completion never closes a research question automatically.

A map rebuild changes only derived views. It does not advance formal project revision.

## 【打包】 Send the accepted tree and reports

Export an approved tree and archived report bodies with the research-tree package tool:

```bash
python scripts/research_tree_package.py preview --project-skill CHILD --output project-tree.zip
python scripts/research_tree_package.py export --project-skill CHILD --output project-tree.zip --approved-preview-sha256 DIGEST
python scripts/research_tree_package.py verify project-tree.zip
python scripts/research_tree_package.py restore project-tree.zip --destination EMPTY_DIRECTORY
```

The preview names the project and revision, report titles, and references whose sources will need locating. Report bodies and citations travel with the tree. Source bodies, working files and the old task board stay at the sender. The receiving device needs a compatible installed total skill. Restore reconstructs the same project identity and starts an empty local task board. In a round trip, A maintains the authoritative tree and B completes the delegated research task in its own restored workspace. To inspect a package for an existing same-identity project, use `compare PACKAGE --project-skill CHILD`. Use the separate 【任务打包】 workflow below to return a completed result. Existing `.ltresearch` packages remain readable.

## 【任务打包】 Return task X from B to A

Task X can come from either device:

- **Assigned by A.** Use `read_context.py task --project-skill CHILD_A --id A_TASK_ID`. Include the returned `assignment_ref` in the agreed brief with scope, acceptance conditions and node references. Keep the tree ZIP unchanged. Copy that reference into the top-level `assignment` field of B's local execution record at confirmation. B gets its own number and UID. Preview and export automatically include A's reference. For an existing execution without a saved reference, supply `--assigned-from A_TASK_ID --assigned-from-uid A_TASK_UID` from the brief on both calls. Never invent a missing UID.
- **Proposed on B.** Confirm B's task and scope locally. Omit the assignment and its flags, even if the short number matches one on A.

B puts the completed Markdown report at the task's `report.md`. List the exact original materials the user agrees to transfer with repeated `--source` arguments. Put source citations or filenames in the report so they can be matched to the files under `sources/`.

```bash
python scripts/research_tree_package.py preview-task --project-skill CHILD_B --task task-x --source /path/to/paper.pdf --output task-X.zip
python scripts/research_tree_package.py export-task --project-skill CHILD_B --task task-x --source /path/to/paper.pdf --output task-X.zip --approved-preview-sha256 DIGEST
```

## 【归档】 Review the returned report on A

```bash
python scripts/research_tree_package.py receive-task task-X.zip --project-skill CHILD_A
```

Receiving verifies the ZIP and saves it under `work/returned-tasks/`. Use `assignment_status` for the decision. An `independent` result has no A task link. A `matched` return identifies A's original task by project, number and UID. Only this match checks A's candidate tools for that assignment. Old number-only references report `needs-review`. Preserve the attribution and review it with the user before associating any local work. The legacy `assignment_found` flag alone cannot verify identity. A `mismatch` remains pending until the sender corrects the assignment.

Review the report, its materials and proposed node links against A's current tree. After agreement, use `stage-report --returned-task ID` with the ID from `receive-task`. The program rechecks identity before staging. Independently proposed reports need no matching A task. Task status and tree edits still require separate user decisions. Keep source originals in the local returned-task directory and preserve their citations in the report.
