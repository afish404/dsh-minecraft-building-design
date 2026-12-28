# Minecraft Building Design — DeepSeek Harness plugin

[![CI](https://github.com/afish404/dsh-minecraft-building-design/actions/workflows/ci.yml/badge.svg)](https://github.com/afish404/dsh-minecraft-building-design/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

GitHub: [afish404/dsh-minecraft-building-design](https://github.com/afish404/dsh-minecraft-building-design) · MIT License

[中文完整说明](README.md) · [Tools](docs/TOOLS.md) · [Guide](docs/GUIDE.md) · [Architecture](docs/ARCHITECTURE.md) · [Skill](skills/minecraft-building-design/SKILL.md)

> Version **1.0.0** · Host-only bundle · DSH `^0.4.0-rc.1` · current domain: **buildings only**
>
> A local Minecraft building-design workflow for an agent: decide whether web research is warranted and allowed, learn style from past projections, work from references without copying them, design directly from prompts, and close the loop with independent validation and previews.

![Approximate plugin render of a real Litematica schematic; the display plinth is not part of the schematic](docs/preview.png)

## What it adds

- `mc_analyze` — read a Litematica schematic and summarize regions, size, layers, blocks/states, block entities, entities and SHA-256.
- `mc_validate` — structural validation plus optional vanilla client blockstate-resource checking; writes JSON and Markdown reports.
- `mc_render` — approximate PNG previews from the real block states and the official client jar's models/textures.
- `mc_study` — a compact, provenance-bearing style card for one or more references; no copyable coordinate map.
- `mc_learn_library` — incremental library scanning with per-path content history, indexes and a human-readable catalog; sources stay read-only.
- `mc_research_plan` — decides `search / local_only / blocked` from client permission, local evidence, current-information needs and expected research benefit. **It performs no network I/O.** Only an explicitly permitted agent may then use DSH's built-in web tools.
- `mc_scaffold` — creates a building project with a runnable placeholder `build.py`, brief/design docs, self-contained local validator/renderer/study tools, and review checklists.
- One runtime skill, `minecraft-building-design`, containing the design, research, reference-learning, validation and delivery workflow.

## Scope and safety

- **Buildings only.** `tunnel`, `bridge`, and `large_structure` are reserved domain adapters. `mc_scaffold` rejects them with `domain_not_supported`; generic projection tools still work on valid schematics.
- **No plagiarism.** Reference cards describe materials, proportions and construction language, not permission to copy coordinates, plans, roofs, rooms, images or paid drawings. Cite authors and URLs.
- **Permission gates research.** Forbidden or unclear web permission means no search/fetch. Allowed is permission, not an obligation. The plugin nor its research planner sends your brief anywhere.
- **No bundled Minecraft jar.** Rendering and official-resource checking require your own client jar. Rendering also needs Python 3.9+ with `numpy` and `Pillow`. The bundled/auto-detected DSH Python is tried automatically.
- **Previews are approximate.** They are not game screenshots. Entities, fluids, block-entity renderers and some special blocks may be skipped and are reported. Preview terrain/plinths are not in the schematic.
- **Validation has limits.** The optional client-resource check is not a full Java registry probe or in-game test. Be explicit about what was not tested.

## Install

Host-only bundle, no build step or npm dependencies.

### From GitHub (for users)

In an authorized DSH session:

```text
plugin_manager action=install_bundle
target=github:afish404/dsh-minecraft-building-design#<full-40-character-commit-sha>
```

Replace the placeholder with the full commit SHA of a release (or a commit you want to pin). **A full commit** is the reproducible Git spec; DSH's Git update flow requires it. A branch or tag can be installed, but is not updatable by that flow. Alternatively, `git clone https://github.com/afish404/dsh-minecraft-building-design.git` and use **Plugins → Add plugin** with the cloned directory. A GitHub repository is not automatically listed in DSH's official plugin Discover catalog; that needs a separate market/index submission.

For the easiest first install, the release tag works too (installation only; use a full commit if you want DSH's Git update flow):

```text
target=github:afish404/dsh-minecraft-building-design#v1.0.0
```

### From a local checkout (development/offline)

Install the **absolute package directory** through DSH Plugin Manager (`plugin_manager` `action: install_bundle` needs Full access/approval), or use **Plugins → Add plugin** for a local directory. Do not hand-edit profile manifests or run pnpm in the profile. Verify the plugin row and tools are live after installation.

## Configuration

Host plugin-row `config` / environment:

| Key | Env | Default |
|---|---|---|
| `python` | `MC_DESIGN_PYTHON`, `DSH_PYTHON` | explicit, then DSH-bundled Python, then `python` / `python3` / `py -3` (3.9+) |
| `clientJar` | `MC_CLIENT_JAR` | none; required for render, optional for resource validation |
| `libraryDirs` | `MC_LIBRARY_DIRS` (Windows `;`) | session workspace |
| `knowledgeDir` | `MC_DESIGN_KNOWLEDGE` | `<workspace>/.mcdesign/knowledge` |
| `defaultTimeoutMs` / `renderTimeoutMs` | — | 300000 / 900000 ms |

The scaffold, render, validation and study tools write only inside the session workspace; projects are never created over a non-empty directory. Source projections and the client jar are read-only. Research-plan records are opt-in.

## Quick examples

```json
{"tool":"mc_learn_library","arguments":{"libraryDirs":["D:\\references"]}}
{"tool":"mc_validate","arguments":{"file":"D:\\builds\\house.litematic","clientJar":"C:\\...\\client.jar","outDir":"checks"}}
{"tool":"mc_render","arguments":{"file":"D:\\builds\\house.litematic","clientJar":"C:\\...\\client.jar","outDir":"previews","views":["exterior","aerial","front"]}}
{"tool":"mc_research_plan","arguments":{"request":"cherry-wood two-storey cottage with deep eaves","webPermission":"allowed","localEvidence":"partial","researchBenefit":"strong","focus":"cherry wood cottage deep eaves","record":"research-decision.md"}}
{"tool":"mc_scaffold","arguments":{"name":"Cherry House","brief":"Two storeys, 3-block clear height, 1-block floor slab, exterior stairs only, no web research; learn local style without copying.","mode":"reference","webPermission":"forbidden","domain":"building"}}
```

The generated `build.py` starts with **one placeholder block**; it is a scaffold, not a finished building. Replace it, run the generated self-contained `tools/validate_litematic.py` and `tools/render_litematic.py`, actually inspect the images, then iterate and document.

Full Chinese documentation: [README.md](README.md), [workflow/skill](skills/minecraft-building-design/SKILL.md), [tool reference](docs/TOOLS.md), [handbook](docs/GUIDE.md), [architecture](docs/ARCHITECTURE.md), [test record](docs/TESTING.md).

## Development

Run `node tests/smoke.mjs` (equivalent to `npm test`) with Node 20+ and Python 3.9+. The self-contained suite registers the real entry point in a mock Cordis context, builds synthetic fixtures with the real codec, and exercises the real tools through their Python subprocess bridge: registration, analysis, structure validation without a client jar, style cards, incremental learning and per-path history, research decisions, building scaffolding with its self-contained validator, and failure paths. Rendering success and official-resource matching need local Mojang resources and manual verification. CI runs the suite on Ubuntu and Windows with Python 3.12.

See [CONTRIBUTING.md](CONTRIBUTING.md) for development rules and [SECURITY.md](SECURITY.md) for private vulnerability reporting.

## Files

`index.js` registers the tools, runtime skill and policy section. `lib/` contains runtime discovery/bridging, tool definitions, the research planner, scaffold creation and the domain adapter seam. `scripts/` contains the dependency-light Litematica codec/core, validator, renderer and style-learning tools. `templates/project/` is the building scaffold. `locale/` and `icon.svg` provide plugin-manager display metadata; `docs/` holds the handbook and reports.

The current writer constants target Litematica Version 7 / SubVersion 1 / MinecraftDataVersion 5141 (26.4.1); the reader accepts the v5–v7 region layout and flags unsupported major versions. Other game versions need explicit state/data-version checks, not assumed compatibility.

License: [MIT](LICENSE). The icon is original; the feature image is an actual approximate render produced by this plugin from the sample schematic in the author's workspace. The Mojang client jar, Java registry probe, and any third-party schematics are not included and are not covered by the MIT license; their own rights still apply.

This is an independent community plugin, not affiliated with or endorsed by Mojang/Microsoft or DeepSeek. Minecraft and related names belong to their respective owners; DeepSeek Harness belongs to its owner.
