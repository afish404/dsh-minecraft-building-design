# Releasing

This repository is itself the DSH bundle package: `package.json`, `cordis.patch.yml`, and `index.js` are at the repository root. Do not publish the parent workspace or a generated building project as this plugin.

## Before tagging

1. Run the self-contained tests (Node 20+ and Python 3.9+):

   ```powershell
   $env:MC_DESIGN_PYTHON = 'C:\path\to\python.exe'   # or use PATH python/python3
   node tests/smoke.mjs
   ```

   `npm test` is equivalent; on Windows PowerShell with a restricted execution policy use `node tests/smoke.mjs` or `npm.cmd test`.

2. If tools, the renderer, validation, protocol handling, or DSH compatibility changed, also do the relevant manual checks:
   - real DSH `install_bundle`, then confirm the plugin is enabled/installed and tools/skill are live;
   - analyze/validate a valid projection with a compatible client jar;
   - render actual images and inspect them;
   - verify generated project `build.py`, validator copy, and no unexpected `.gitignore`/private-path content.
3. Update `CHANGELOG.md` under a new version and `package.json` `version` together. Update `docs/TESTING.md` with what changed and what remains unverified.
4. Check that no `*.jar`, `.mcdesign/`, `tests/_*`, `__pycache__/`, personal directories, or generated building outputs are staged. `git status --short` must show only intentional source changes.

## Tag and release

```powershell
git add .
git commit -m "Release vX.Y.Z"
git tag -a vX.Y.Z -m "dsh-minecraft-building-design vX.Y.Z"
git push origin main
git push origin vX.Y.Z
```

Create a GitHub Release from the tag. The generated source archives contain the complete checkout including `tests/` and `docs/`. Release notes should state the supported DSH range, any Minecraft/Litematica version assumptions, and whether a client jar was used for new manual checks.

GitHub Release **tags are mutable labels**; when giving a DSH Git install spec, also provide the full 40-character commit SHA of the release. A Git-spec install pinned to a branch or tag can be installed, but DSH's Git update flow expects a full commit.

## Plugin manager listing

A GitHub release does **not** by itself add the repository to DSH's official plugin Discover catalog. That requires a separate plugin-index/catalog submission under DSH's current market rules. Keep the repository's `README`, locale metadata, icon, LICENSE, and release notes accurate before submitting to any index.

## Compatibility notes

- Writer constants: Litematica Version 7 / SubVersion 1 / MinecraftDataVersion 5141 (Minecraft 26.4.1). Do not claim another game version from version fields alone.
- `engines.dsh` must match the range verified against the running DSH release; check the current DSH docs before widening it.
- Tests in CI do not use Mojang assets. Official-resource matching and renderer output remain manual checks with a compatible client jar.
