# Contributing

Thanks for improving **dsh-minecraft-building-design**. The plugin is a Host-only DeepSeek Harness bundle that teaches an agent a building-design workflow and provides local Litematica tools.

## Ground rules

- Keep the current design scope clear: **buildings** are supported. Tunnel, bridge, and large-structure scaffolding are deliberately rejected until a real domain adapter exists.
- Do not commit Mojang client jars, private worlds/projections, `.mcdesign/` knowledge, tokens, or personal absolute paths. Use generated fixtures or a synthetic `.litematic` in tests.
- Learn references; do not add tooling or documentation that encourages copying another builder's layout, roofs, rooms, images, or paid drawings.
- Rendering is approximate. Do not describe a preview as a game screenshot or claim in-game verification without actually testing in a compatible Minecraft client.
- Network research is opt-in and permission-gated. The plugin itself has no HTTP client; only explicit client permission and a real need justify an agent calling DSH's web tools.

## Development

No dependency install or build step is required for the plugin. Node 20+ is needed for tests; Python 3.9+ is needed for the tool scripts. Rendering additionally needs `numpy` and `Pillow` plus an official client jar. The optional client jar is not part of the test path because it is not redistributed.

```powershell
# DSH ships its own Python; or use any Python 3.9+
$env:MC_DESIGN_PYTHON = 'C:\path\to\python.exe'
node tests/smoke.mjs
```

`npm test` is equivalent. On Windows PowerShell, if the `npm.ps1` execution policy blocks `npm`, use `node tests/smoke.mjs` or `npm.cmd test`.

For a direct checked-in-package install in a local DSH session:

```text
plugin_manager:
  action: install_bundle
  target: <absolute path to this repository>
```

Normal end-user installation is described in [README.md](README.md#安装) and should use the public GitHub repository, not a developer's local path.

## Code layout

- `index.js` registers tools, the runtime skill, and the policy prompt section.
- `lib/runtime.js` resolves Python and the session working directory, runs subprocesses, and enforces output path boundaries.
- `lib/tools.js` defines the seven tools and their bounded summaries.
- `lib/research.js` is the local-only research planner.
- `lib/scaffold.js` creates building projects; `lib/domains.js` is the explicit domain-extension seam.
- `scripts/` contains the dependency-light Litematica codec/core, validator, renderer, and style-learning tools. They are copied into generated projects, so keep them self-contained (standard library except the render modules).
- `templates/project/` is the building scaffold template.
- `skills/`, `docs/`, `locale/`, and `icon.svg` are part of the delivered plugin surface. Keep documentation and example paths portable.

## Tests

`node tests/smoke.mjs` is a self-contained mock-DSH test: it registers the real plugin entry point, generates synthetic projection fixtures with the real codec, and calls the tools through their real Python subprocess bridge. It covers analysis, structure validation without a client jar, style study, incremental library learning with version history, research decisions, building-only scaffold creation, and representative failure paths. The CI workflow runs it on Ubuntu and Windows with Python 3.12.

If you change behavior that depends on a real client jar (official blockstate-resource matching, renderer output, or in-game compatibility), add a manual test note with the exact Minecraft version and resource jar; do not make CI download or redistribute Mojang assets.

## Style and scope of changes

- Keep public summaries concise; details belong in reports/files. Never dump the whole render log or traceback into a tool summary.
- Preserve the user's source projections: study/analysis/validation/render must not modify inputs.
- Keep domain-neutral code free of building-specific assumptions. Building rules belong in the skill, handbook, and `templates/project/`.
- Update `CHANGELOG.md` for behavioral, installation, or compatibility changes.
- Prefix commits with a short imperative subject and explain any changed checks or unverified areas in the PR template.

## Submitting

Open an issue for substantial behavior or scope changes first. Pull requests should describe the user-visible change, tests run, and any unverified limits. By contributing, you agree your contribution is licensed under the repository's [MIT License](LICENSE).

Maintainers should follow [docs/RELEASING.md](docs/RELEASING.md) for version bumps, changelog updates, tagging, and GitHub releases.
