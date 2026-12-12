# Reusable derived skills and workspace entries

Use this route when deriving a reusable domain skill from LTPM, maintaining such a skill, or making nested project instances discoverable from a containing workspace.

## Reusable behavior and project instances

A reusable domain skill (for example, a learning assistant) is a shared runtime, not one concrete LTPM project instance. It may call an explicitly installed compatible LTPM for identity, transactions, and validation. Its generated project instances remain independent LTPM children. Do not copy the total manager implementation or its project data into the reusable skill.

Separate these locations and authority boundaries:

| Location | Content and ownership |
|---|---|
| Skill development repository | Reusable runtime sources, synthetic tests, development decisions, release tooling. Concrete project data and machine installation receipts stay excluded from tracked source. |
| Installed reusable skill | SKILL.md, agents/, scripts/, references/ and needed assets only. No subject list, live notes, PDFs, task state, machine profile, or mutable current-project file. |
| Instance library | One directory per concrete project with its canonical LTPM child, materials and project artifacts. Formal data use state/, records/, sources/; pending work uses work/; views/ and index/ remain derived. |
| Workspace .agents/skills/ | Canonical entries already here, or relative directory symlinks to nested canonical children. No replicated records or wrappers with independent identity. |

A development-management project, if separately requested, governs development; it does not own the reusable runtime or all downstream instance data. Never infer a project-data relocation from the phrase “derive a skill.” Honor a user's existing creation or update authorization; do not request it again solely because this workflow crosses these locations.

## Creating or repairing workspace invocation

When a generated instance is nested below the directory where the user wants to invoke it, creation must address both its data location and its discovery entry. Preview both paths and the exact local side effects. A user who explicitly requests local invocation repair already authorizes that bounded repair; show the concrete result and proceed within that scope.

Prefer `<workspace>/.agents/skills/<name>` as a relative directory symlink to the existing canonical child under that workspace. Keep one physical SKILL.md and one canonical project/data root. Do not move records, change project identity or revision, copy PDFs, or install a user-global child as an incidental discovery repair.

Before registration, validate the target binding and name, refuse occupied names (including dangling or wrong-target links), and reject symlinked discovery parent directories. An existing same-target entry is idempotent. Recheck immediately before mutation; a conflict must leave the existing target and project data untouched. If symlinks are unavailable, report that constraint and use an explicitly chosen discoverable canonical location; do not silently create a second copy.

On invocation through an alias, resolve its real path first. Read project-owned files and run tools against that canonical directory. An alias grants no cross-project write authority and never sets a global current project.

Validate creation and restoration as a workflow: the workspace entry resolves to the canonical child; binding reports the same immutable identity; a write through the alias updates only that canonical instance. Use disposable synthetic instances for mutation checks. Do not equate a filesystem check with the client skill selector having refreshed. If needed, restart from the same workspace.

## Updates, snapshots and cleanup

Reusable-runtime updates do not migrate instances. Source moves or schema changes require their own bounded operation. Directory symlinks are local discovery/environment artifacts, not authoritative project records; they do not advance project revisions. Keep them out of runtime bundles and portable snapshots, and recreate them for the destination workspace during restore. Never dereference them to sweep project content into a release.

Preserve user-owned instructions, sources, notes, formal data, and artifacts across runtime updates. Changes to framework-managed adapter files use the adapter upgrade protocol. Removal or retargeting of existing entries must be explicit; fail on a name collision rather than overwriting another project.
