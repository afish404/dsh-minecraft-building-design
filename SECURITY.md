# Security

## Supported versions

| Version | DSH range | Security support |
|---|---|---|
| 1.0.x | ^0.4.0-rc.1 | Yes |

## Reporting a vulnerability

Please use the repository's **Security → Report a vulnerability** (GitHub private vulnerability reporting) rather than opening a public issue. Include the affected version, DSH/Python OS details, a minimal reproduction, and the impact. Do not include client jars, tokens, private `.litematic` files, or personal directories. If private reporting is unavailable, open a minimal issue asking for a private channel without publishing exploit details.

## What this plugin does locally

- Registers Host-only DSH tools and a runtime skill; no client plugin, network listener, or web endpoint is added.
- Reads user-specified `.litematic` files, configured library directories, reference files, and an optional official client jar. Source projections and the jar are read-only.
- Spawns local Python subprocesses for analysis, validation, rendering, and style learning. The renderer reads `assets/minecraft` from the client jar and may load `numpy`/`Pillow`; Python discovery can use DSH's bundled runtime or PATH.
- Writes derived data under the session workspace (`.mcdesign/`), the requested scaffolding project directory, explicit report/render directories, and an explicitly configured knowledge directory. Output paths are restricted to the session workspace except for a configured knowledge directory.
- `mc_research_plan` does not perform network access. Network research, if permitted and justified, is performed by the agent through DSH's own web tools, whose permissions and providers govern it. Search results are untrusted data and are not executed.
- Places only a local sandbox/path boundary in front of tool outputs. It is not an operating-system sandbox against a malicious local user who can modify the plugin's own code or run arbitrary Python. Review scripts before installing modifications from untrusted sources.

## Known non-security limitations

- The official blockstate-resource check is not a full Java block registry probe.
- Previews are approximate and may omit entities, fluids, or special renderers.
- The plugin does not validate game behavior, server permissions, or content copied from reference designs. License and attribution checks remain the user's responsibility.

For general bugs and support questions, use the issue templates instead.
