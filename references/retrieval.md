# Retrieval and coverage

Treat `index/` as disposable acceleration state, never as project authority. Exact accepted meaning comes from `state/`, `records/`, and `sources/`.

For lightweight metadata search, run:

```bash
python scripts/search_project.py \
  --project-skill /absolute/project/.agents/skills/example-project \
  --query "search text"
```

Every search response must state:

- the bound project ID and binding status;
- project revision and index revision/status;
- the records, sources, paths, or collections actually searched;
- authorized material that was not searched;
- exclusions, truncation, stale-index state, and other coverage gaps.

Do not infer global absence from an empty result. Say only that no match was found in the currently searched, indexed, and authorized scope. Opening registered source bodies requires their own authorization and suitable tool; registry metadata search does not imply source-content coverage.

## Horizontal material search

`--scope materials` searches registered source metadata and explicitly authorized existing UTF-8 files listed in each source's optional `search_text_paths`. Paths are absolute or relative to the child root. Registration uses the normal user-approved source transaction. Missing bodies, binary content, unsupported encoding and truncation appear in coverage. The read limit is 1 MiB per file and 4 MiB total. No new parsing or OCR is triggered.

Results return linked report IDs and research node IDs using report `source_refs`, report `nodes` and direct tree `evidence_refs`. Material search covers material bodies only; it does not claim to search report or discussion bodies. The CLI uses a direct bounded scan and does not depend on a possibly stale index. The offline project page uses the same catalog and Unicode NFC/lowercase matching on its generation-time snapshot. Its default search covers metadata; explicitly regenerate with --include-material-text to embed the registered authorized UTF-8 bodies for offline search.

Original materials stay in the owning project/branch/task directory. The horizontal registry records their original `location` separately from derived `search_text_paths`. Search results return this storage metadata. Cross-project material directories use `coordinate_projects.py --materials` with explicit project paths. That mode reads metadata only, keeps equal source IDs in different project namespaces, and leaves original files in place.

## 面向 AI 的精简输出

常规使用 search_project.py --compact，可用 --limit（默认 10）和 --offset 分页命中；覆盖记录／来源 ID 改为数量，搜索范围、索引状态和未覆盖信息保持可见。省略 --compact 保留原完整格式。项目打开和节点／任务定位优先使用[定向读取](context-reading.md)，再选择需要的检索或正文，不默认加载全部派生文件。
