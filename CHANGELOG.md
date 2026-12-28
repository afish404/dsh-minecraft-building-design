# Changelog

All notable changes to this project are documented here. This project follows [Semantic Versioning](https://semver.org/) and is initially aimed at DeepSeek Harness 0.4.0-rc.1.

## [1.0.0] — 2026-12-28

### Added

- Public release as a Host-only DeepSeek Harness bundle, named `dsh-minecraft-building-design`.
- Seven model tools:
  - `mc_analyze` — multi-region Litematica summary and optional full JSON.
  - `mc_validate` — structure, palette/bitstream, metadata and TileEntity validation, with optional official blockstate-resource checking.
  - `mc_render` — approximate previews from block models/textures in an official client jar.
  - `mc_study` — reference style cards, optionally with rendered previews.
  - `mc_learn_library` — incremental library learning with per-path version history and a catalog.
  - `mc_research_plan` — local-only network research decision, queries, guardrails, and optional decision record.
  - `mc_scaffold` — building project scaffolding with a runnable placeholder `build.py` and self-contained tool copies.
- Runtime skill `minecraft-building-design` with the design, research-permission, reference-learning, validation, preview, and delivery workflow.
- Building design handbook, tool reference, architecture/domain-extension notes, test record, Chinese and English display metadata, and an original icon.
- Self-contained smoke tests and GitHub Actions CI.

### Known limits

- Design scope is buildings only. Tunnel, bridge, and large-structure scaffolding are explicit reserved domains and are rejected.
- No client jar is bundled. Rendering and official-resource checking require a compatible jar; previews are approximate, not screenshots.
- Validation is not a full Java registry probe or an in-game test.
- The research planner performs no network I/O. The agent uses DSH's web tools only with client permission and a real research need.
