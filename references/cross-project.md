# Explicit cross-project coordination

Use this mode only when the user explicitly requests comparison or coordination across named managed projects. It is read-mostly and does not replace either project's normal conversation binding.

Read the existing per-project `views/project-map.json` snapshots with:

```bash
python scripts/coordinate_projects.py \
  --project-skill /absolute/project-a/.agents/skills/project-a \
  --project-skill /absolute/project-b/.agents/skills/project-b
```

Report every participating `project_id`, binding status, revision, searched scope, and unsearched scope. Read detailed records only when the comparison requires them and authorization covers them.

Never create a merged authority or multi-project transaction. If the analysis suggests changes, produce a separate proposal set for each destination `project_id`. Commit those proposals only from the respective project's separately bound context after its own user decisions, validation, revision handling, and receipt.

## Horizontal material directory

For directory lookup across named projects, add `--materials` to the command above. Optionally add `--query "keyword"` to filter registered metadata. Each participant receives its own `material_directory`, including project identity, source ID, original `location`, searchable-text locators and linked reports/nodes. Materials remain vertically stored within their owning project, branch or task; the directory supplies references for reuse. Matching names or source IDs do not merge records across projects.

This operation reads registration and citation metadata only. It does not open originals or searchable-text bodies. Follow a selected locator and confirm the needed read scope before reading detailed material. Normal source registration and formal changes continue through separate project transactions.
