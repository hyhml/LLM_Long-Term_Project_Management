# Child adapter compatibility and upgrade

Framework adapter updates and project-data migrations are separate authorities. Never rewrite project records, sources, tasks, work, packages, artifacts, or `project-instructions.md` as an incidental effect of updating the total skill.

## Check on opening a child

```bash
python scripts/upgrade_project.py check-updates --project-skill CHILD
```

Use the installed manager once per opening, including for older entries. Add `--read-only` when inspecting. It creates no lock or detection record. Normal detection records changed versions in `framework/instance.json` (early children use `framework/version.json`). An old entry without `update_status` starts from its recorded adapter version. Keep `last_checked_version` separate from `last_applied_version`.

- `continue` reuses the current compatible binding. Check binding issues before writes.
- `shared` announces new rules and programs in `notices`. Use them in place. New projects use the current templates. Matching entry files need no update.
- `refresh-adapter` reports affected entries. Show the notices, check `pending_updates` and propose actual differences. Local edits require review.
- `data-migration` needs a separate proposal and approval. For `downgrade`, retain pending decisions and restore the relevant manager before applying.

Show the user the notice summary, audience, impact and instructions. An update to the entry template can be proposed for a compatible child. `propose` includes the applicable notices, full candidate entry files and readable differences. Obtain approval for these concrete changes. The check also reports binding status and issues. If a managed entry was customized locally, review its differences and preserve project-specific requirements in project-instructions.md before generating the final proposal. Files whose content already matches the candidate require no replacement decision. If the user wants to wait, record that decision and continue compatible project work:

```bash
python scripts/upgrade_project.py defer-updates --project-skill CHILD
python scripts/upgrade_project.py show-updates --project-skill CHILD
```

Repeated checks skip the notice file. `show-updates` retrieves pending actions. A shared notice alone never advances the adapter's applied version. Successful entry synchronization records both versions and clears the processed notices.

## Inspect and propose

```bash
python scripts/upgrade_project.py inspect \
  --project-skill /absolute/project/.agents/skills/example-project

python scripts/upgrade_project.py propose \
  --project-skill /absolute/project/.agents/skills/example-project \
  --output /outside/the/project/upgrade-plan.json
```

Keep proposals and decisions outside the child. Present each actual difference. Record `accepted`, `rejected` or `deferred` for each change ID. All required items need approval. Regenerate plans created before local file refresh was supported.

## Apply and verify

```bash
python scripts/upgrade_project.py apply \
  --project-skill /absolute/project/.agents/skills/example-project \
  --plan /outside/the/project/upgrade-plan.json \
  --decisions /outside/the/project/upgrade-decisions.json \
  --operation-id thin-adapter-upgrade

python scripts/upgrade_project.py verify \
  --project-skill /absolute/project/.agents/skills/example-project
```

For `managed-files`, check identity, revision, binding, entry hashes, notices and templates. Back up only changed files beneath `packages/archive/framework-upgrades/OP/previous-adapter/`. Replace approved entries individually, record their hashes in `framework/instance.json`, verify the binding and write a receipt. Unrelated working notes can change while the proposal is under review. Ordinary refresh never scans or copies the entire child. `verify` remains a separate full validation when needed.

A failed write triggers rollback. After an interruption, run `python scripts/upgrade_project.py recover --project-skill CHILD` on that same project. Recovery checks the journal, receipt and backup hashes. If an affected file has been edited separately, inspect the conflict before proceeding.

Only legacy children lacking an instance contract use the whole-project conversion path. If inspection reports `migration-required`, stop and prepare a separate project-data migration proposal. This updater preserves project data and revision.

## 定向读取入口（0.9.2-dev.6）

新入口调用共用 read_context.py 的 rules/open/node/task。只读版本检查使用 check-updates --read-only。普通检查可以记录检测状态，入口文件须经用户批准后才同步。
