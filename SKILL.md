---
name: long-term-project-manager
description: Initialize and govern long-running projects that need explicit acceptance criteria, project-local memory, research-tree continuity, and user-confirmed state updates. Invoke explicitly; do not use for ordinary one-off tasks.
---

# Long-Term Project Manager

让项目换对话后仍能接续，并积累值得保留的讨论和探索。The total skill shares rules, templates and programs; each explicitly invoked child owns its project data.

## Start here

Use the installed manager's launcher for script commands. In Windows PowerShell use `& "<manager>\run.cmd" read_context rules`, in WSL use `sh "<manager>/run" read_context rules`. Replace the command name and pass the same arguments as the Python examples. Both use local Python 3.10+.

1. Run `python3 scripts/read_context.py rules` from this installed skill. Its required rules and conditional routes come from `references/framework-map.json`, the single shared rule source. Read only a matching protocol before that operation. If execution is unavailable, read those high-priority sections and matching routes directly; report the limitation.
2. For child work, run `python3 scripts/read_context.py open --project-skill CHILD` using its canonical root. This supplies identity, compatibility, complete project instructions and constraints, current work, and locators. No active task means discuss the next work; do not choose one automatically.
3. On opening a child, including an older entry, run `scripts/upgrade_project.py check-updates --project-skill CHILD` once. Add `--read-only` for inspection. Share new notices. Use installed rules and programs directly. Only propose changed entry files for approval. Handle data migration separately.
4. Read a selected node or task with `read_context.py node|task --project-skill CHILD --id ID`. Related lists default to 10 entries per list; continue with --offset/--limit. Read selected reports, materials, protocols and glossary definitions only when needed. A relevant design reason must be understood before changing its meaning.

Before executing or resuming a 【任务】, understand the full task, including the user's instructions, contract, notes, relevant tree dependencies, reports and authorized inputs. Follow all relevant pages and open the actual files. Never trade required context for fewer tokens. Resolve missing inputs or conflicting requirements first. For 【打包】, 【任务打包】 or 【归档】 follow references/research-content-tree.md.

## Continue work

Use already loaded context while it remains applicable; refresh affected context after revisions, changed tasks, instructions, notes or shared rules. Project revision alone does not detect working-file edits. Never skip a file the user asks to review because the revision matches.

For search use `scripts/search_project.py --project-skill CHILD --query TEXT --compact`; omit --compact for full coverage details. Routine tool calls use documented interfaces and results; inspect implementation for modification or diagnosis.

Existing project JSON/Markdown snapshots stay compatible and rebuildable. They are fallback/navigation outputs, not another research structure. Do not load the full JSON, MD and HTML together by default. Human pages retain interpretation and historical evidence; model reads use authority and focused output.

- To derive or maintain a reusable skill that generates its own project instances, or to repair workspace discovery, read `references/derived-skills.md`. Keep reusable runtime, development files, concrete data, and discovery links under separate ownership.
