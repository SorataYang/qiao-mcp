# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [0.9.0] - 2026-12-29

### Changed

- **Minimalist architecture (breaking)**: Refactored Qiao-MCP from 156 fine-grained
  wrapper tools and 4 catalog layouts (`discovery` / `domains` / `flat` / `slim`)
  into a direct 8-tool bridge modeled after `blender-mcp`, focused on the
  *Inspect -> Execute -> Visually Verify* loop and designed to pair cleanly with
  domain Skills.
- Slimmed `QtModelProvider`, `server.py`, `tools/envelope.py`, and `tools/schemas.py`
  while preserving `--headless` single-thread session routing, connection diagnostics,
  model lifecycle/instance guards, and all 7 read-only `bridge://model/*` MCP resources.
- Removed unused heavy runtime dependencies (`numpy`, `openpyxl`, `pandas`) from
  `pyproject.toml` and `uv.lock`.
- Removed legacy MCP prompts that were coupled to removed fine-grained tool names.

### Added

- Add `execute_qtmodel_code` to execute `qtmodel` Python snippets directly against the
  active desktop or `--headless` session with pre-injected `mdb`, `odb`, and `cdb`
  handles, capturing `stdout`/`stderr`, optional structured `result`, and tracebacks.
- Add `qiao_mcp.ast_guard` static Python AST safety guard (`QIAO_MCP_SAFE_MODE=1` by
  default) blocking high-risk system, network, dynamic-exec, and file-deletion calls.
- Add `get_model_summary` as a clean structured model summary tool alongside
  `check_qiaotong_connection`, `get_model_status`, `get_model_edit_readiness`,
  `save_model_screenshot`, `plot_analysis_result`, and `set_view_angle`.

## [0.8.1] - 2026-12-29

### Added

- Add `QIAO_MCP_CATALOG_LAYOUT=slim` layout exposing only `inspect_bridge` and
  `view_model` for lightweight Skills-first agent integrations while preserving
  existing `discovery`, `domains`, and `flat` modes.

## [0.8.0] - 2026-12-29

### Added

- Support bottom-following 2D tendons, associated beam IDs, tendon material
  statistics and original tapered section group definitions.
- Query check edit readiness, load combinations and reinforceable sections.
  Accept full section IDs in parametric reinforcement and allow definition-only
  case creation with `import_forces=False` on supporting desktops.
- Support environment- and CLI-driven headless QiaoTong mode
  (`QIAOTONG_HEADLESS=1` / `qiao-mcp --headless`) with lazy startup on a
  dedicated single worker thread, safe shutdown on server exit, and session
  routing for sync tools, async solves, durable jobs and MCP resources.

### Changed

- Lock qtmodel to 2.10.1 and extend the dependency range to `<2.11`.
  The existing 156 operations and three catalog layouts remain available.
- Distinguish a busy desktop from an absent server in edit diagnostics.

### Fixed

- Prevent previews and SDK-managed batches from committing pending work a
  second time. Check write permissions, model identity and batch outcomes.
  Report unconfirmed writes without replaying them.
- Respect desktop checking permissions and distinguish automatic combination
  previews from writes. Keep process launch, Python callbacks and transaction
  management outside the JSON gateway.

## [0.7.0] - 2026-12-07

### Added

- Default to a compact discovery catalog with `search_operations`,
  `get_operation_schema` and `execute_operation`; load full schemas on demand
  while retaining 156 operations, domain entry points and direct legacy calls.
- Add persistent analysis/check job handles, reconnectable polling and request-ID
  deduplication. Reconcile job status with the desktop without replaying uncertain
  writes or treating a restored handle as proof of a running worker.
- Add a source-based MCPB bundle with a pinned Python version, isolated locked
  installation checks and Windows/macOS/Linux CI verification jobs. Validate
  release attachments against their versions, source bytes and hashes.

### Fixed

- Document native checking case labels such as `P1 (ST)` and distinguish
  combination-definition kinds from checking load-table selectors; keep labels
  and selectors unchanged rather than guessing conversions.
- Clarify that checking reinforcement definitions are stored in the model while
  queries and solves can reuse an older CSAN snapshot. Document construction-stage
  prerequisites, partial setup failures and explicit regeneration without adding
  destructive automatic case recreation.
- Filter checking shear/torsion stirrup records by the requested element before
  pagination, including when the desktop ignores its element selector. Reject
  records whose identity cannot be verified instead of returning another element.
- Guard vertical-prestress checking parameters with `check_model` rather than
  `modify_model`, so dispatch no longer requires unlocking structural results
  or permission to edit structural tendons.
- Guard the gateway's `mdb.update_to_post` as a view operation, so result viewing
  remains available when model editing is disabled. Keep `update_to_pre` under
  the model-write guard and do not commit view switches.
- Preserve nodes and associated data during element deletion and node coordinate
  updates; forward explicit node-merge confirmation and preserve failure state.
- Correct custom/tapered-section details, element beta-angle payloads, straight
  tendon defaults and display reset behavior. Reject unavailable mass components
  and modal data instead of discarding inputs or fabricating results.
- Validate complete stage payloads and readback before replacement; refuse updates
  that could clear existing sub-steps. Preserve the installed SDK's stage-deletion
  capability guards, dependency errors and no-commit behavior on rejection.
- Validate complete checking material/case, stirrup, section-reinforcement and
  planned-lane definitions when the backend exposes the required contracts;
  retain explicit rejection when the locked SDK lacks them.
- Clarify result case/stage/extreme selectors, native units and concurrent-result
  semantics, and expose native integer bounds in public schemas.
- Reject moving-load result names whose native maximum/minimum/combined-envelope
  suffix contradicts the requested extreme. The desktop otherwise selects by
  name and silently ignores `envelop_type`; valid names remain unchanged.
- Send international vehicle and live-load case definitions without the SDK-only
  `version` field rejected by strict desktop DTOs. Both dedicated tools and the
  API gateway retain native defaults, validation, model guards and single-commit
  behavior; failed or uncertain writes are never replayed automatically.

### Changed

- Migrate from the bundled FastMCP in MCP SDK 1.29 to `MCPServer` in SDK 2.3.0,
  with a `>=2.3.0,<2.4` dependency range. Forward the original request Context
  through discovery, domain and legacy calls; use `CallToolResult` and the new
  Python field names while retaining the existing wire schemas and typed errors.
- Capture operation metadata through public registration instead of accessing
  `_tool_manager`; set the handshake version through the server constructor.
  Keep synchronous tools on the event loop to preserve the shared provider's
  execution order, and retain the existing explicit analysis workers and job store.
  SDK Discovery and Tasks extensions are not enabled by this migration.
- Update the reproducible qtmodel lock from 2.9.3 to the published 2.9.8 package;
  retain the existing dependency range and compatibility with reviewed older SDKs.
- Clarify that `apply_prestress.force` is tension control stress in Pa and is
  forwarded unchanged. Preserve backend-provided tendon strength, control stress
  and per-tendon force fields without fabricating unit metadata or solved results.
- Document and verify gateway support for source-build 2D tendon bottom-following
  points and associated element IDs, plus the capability-gated concrete-check
  report snapshot. Unsupported SDKs reject these requests without a write.

### Upgrade notes and known limitations

- Restart the MCP process and refresh the host's catalog after upgrading. Use
  `QIAO_MCP_CATALOG_LAYOUT=domains` for 15 domain tools or `flat` for all 156
  operation names when the client requires them in its discovery list.
- Locked installs use qtmodel 2.9.8. qtmodel 2.9.5/2.9.6 also require
  `construction_stage_definition=1` for stage deletion. qtmodel 2.9.7/2.9.8 restore
  the independent deletion route; desktop dependency errors still stop the commit.
- Source-build tendon/report extensions are not part of the published 2.9.8 lock.
  Inspect actual installed signatures and desktop capabilities before using them;
  a source build's version label alone does not establish feature availability.
  The dedicated `create_tendon_2d` tool keeps its three-value point schema.
- Published qtmodel 2.9.5 and 2.9.6 also lack complete global/construction/track
  setting set/get pairs, concurrent reaction settings and section-reinforcement
  snapshot readback. They still reject the native AASHTO terminal axle spacing
  marker. qtmodel 2.9.7/2.9.8 add full global/construction settings, tracking fields
  and the marker; snapshot/tracking requests still require matching desktop flags.
- Complete track configuration and complete section-reinforcement replacement
  remain unavailable on desktops without their declared contracts. Independent
  reinforcement readback/removal flags do not enable full replacement. AASHTO
  HS20 serialization checks do not establish native solver-export support.
- These client and package checks do not establish engineering accuracy, resolve
  existing desktop/kernel limitations or establish actual cross-platform CI success.

## [0.6.0] - 2026-10-15

This release includes all changes since GitHub release 0.5.1. Local versions
0.5.2–0.5.9 were development milestones and are not separate public releases.
See the [release and upgrade notes](https://github.com/SorataYang/qiao-mcp/releases/tag/v0.6.0).

### Changed

- Expose 15 domain tools with discriminated `request.operation` schemas while
  retaining all 153 operations, 601 business parameters and direct legacy calls.
  `QIAO_MCP_CATALOG_LAYOUT=flat` restores the original discovery list.
- Generate domain input/output schemas from the existing operation models;
  retain omission/null/empty-list semantics, permission checks, image content,
  structured responses and asynchronous solve progress. CI checks both catalogs.
- Lock qtmodel to 2.9.3 for reproducible installs while retaining the supported
  dependency range `>=2.6.3,!=2.9.0,<2.10` and its documented capability limits.
- Clarify selection boundaries, shared property/group/case namespaces, complete
  replacement versus partial updates, tendon positioning, native units, result
  selectors, pagination, screenshot defaults and file overwrite behavior.

### Added

- Bind supported model mutations and their commits to the model instance checked
  at tool entry. The SDK context also reaches background analysis threads; nested
  calls cannot silently rebind to a different project, and failed/cancelled calls
  clear their contexts. Requires both an SDK context and the desktop protocol.
- Bind explicit gateway `undo_model` calls to model/history revisions when the
  desktop advertises that protocol. Pending, uncertain or invalid revision state
  blocks that Undo; mismatch errors are preserved without replay or automatic Undo.
  Older SDK/desktop pairs retain the existing operation-state checks.

### Fixed
- Resolve node IDs from actual readback without enlarging the merge radius or
  selecting old nodes when merging is disabled; use automatic section numbering.
- Reject empty mutation selections, Boolean/fractional IDs and incomplete renumber
  mappings. Preserve applicable fields only after reading the unique target.
- Send the selected solver and explicit vibration-off setting; require confirmed
  solve success. Stabilize the idealized straight-beam workflows with one Rx restraint.
- Query actual group members, normalize typed check results and use only supported
  checking arguments. Commit node tandems, influence planes and membership removal.
- Retrieve PNG bytes from QiaoTong for storage on the MCP host, and map result-plot
  components and modal parameters to their native SDK arguments.
- Require native three-column temperature/live-load/check-combination layouts and
  the six-value threaded-bar definition. Expose maximum/minimum live-load selection.
- Preserve `remove_free_nodes` for explicit delete-all requests and report possible
  partial writes when a commit fails. Correct overwrite annotations and
  setting-replacement guidance, reinforcement units and tapered-section workflows.

### Upgrade notes and known limitations

- Refresh the client's tool catalog after upgrading. Existing operation calls are
  still accepted; clients requiring discovery membership should use `flat`.
- `add_custom_temperature` now requires `[reference, height, temperature]` rows;
  legacy two-column rows are rejected. Both renumbering lists must be complete,
  or both omitted for the documented whole-model mode.
- qtmodel 2.9.3 explicitly rejects 17 historical desktop routes, including model
  checking snapshots and full planned-lane creation/update, with `API_NOT_OPEN`.
  The error is preserved and no commit follows the rejected write.
- Initialize/open and legacy raw-path file commands cannot carry the new instance
  binding. Their original state checks and native payloads are preserved. Model
  instance binding is not transaction rollback or a cross-request review token.
- Older SDK capability gaps and the existing desktop engineering limitations
  remain documented. Offline validation does not establish solver accuracy or
  resolve the previously observed Rz/live-load/snapshot issues.

## [0.5.1] - 2026-10-13

### Fixed

- Correct self-weight routing, temperature profile shape/direction and selected-element
  temperature semantics. `add_custom_temperature` now accepts native three-value rows
  while preserving legacy two-value rows unchanged; no reference point is inferred.
- Clarify model-wide renumbering, project-setting defaults, section calculations,
  result prerequisites and backend-owned units/replacement behavior. Prestress
  confirmation text reports the native input without an unverified kN conversion.
- Correct tool annotations for known overwrites and align prompts/server guidance
  with the actual tool names, write scope and read-back limitations.

### Changed

- Publish Args descriptions once in input schemas when extraction is complete;
  preserve bilingual explanations, nested fields, examples, output contracts and
  all 153 tool names. Ambiguous layouts keep their full descriptions.

## [0.5.0] - 2026-10-12

This release includes all changes since the published 0.3.3. The work previously
labeled 0.4.0 was never released separately and is included here. B1–B4 add 20 tools
and one workflow prompt: 153 tools (151 with output schemas), 7 resources and
5 prompts.

Upgrading from 0.3.3 changes the `add_nodal_mass` parameters; see **Changed** below
and the [migration guidance](README.md#upgrading-from-033).

### Known backend limitations

Live testing with QiaoTong **26.1.116.1010** and qtmodel **2.9.2** passed basic
cantilever reaction, moment and translation checks, plus a subset of B1 queries
and state guards. Full engineering acceptance remains incomplete:

- The server's `GET-DEFORMATION` response returns an incorrect `rz`; the solver
  database retains the correct Rz. No replacement value is synthesized by Qiao-MCP.
- Live-load system selection rejects `clear_existing`, blocking the transversal
  workflow. International workflows share this prerequisite and were not run.
- The section-reinforcement, check-stirrup and check-case snapshot commands are
  unknown to that server build, so the full B3 workflow could not be verified.

Use a QiaoTong build that supports the required commands and check results on a
disposable model. A successful version or
connection check alone does not establish feature support. BS axle-force units
also remain unconfirmed upstream.

### Added

- **EN1991 factories, planned lanes and international cases.** Standard factories
  expose only effective options; user factories retain separate axle, length and
  HSLM controls. Dedicated planned lanes commit without inventing a getter.
  Typed international cases check vehicle standards and EN1991 duplicate lanes,
  preserve complete factor objects, and use authoritative server validation for
  lane/plane references. Three offline workflows cover definition-to-result order.
- **International vehicles and complete readback.** AASHTO, BS and EN1991 use
  separate typed parameter schemas, full add/update definitions and actual-ID
  readback. Native units are passed unchanged, including AASHTO percent `r`;
  BS axle-force units remain undocumented upstream and require verified exports.
  Vehicle/case queries preserve all fields with explicit local selection/pages.
- **Material and check-case snapshots.** Typed set/reset material overrides and
  set/remove concrete, seismic and strengthening definitions preserve native
  enums, stored units, six force flags and backend-owned properties. Existing
  concrete checking still imports the named model case before solving; the new
  definitions do not claim seismic/strengthening solver support.
- **Stirrup snapshots and bulk element assignments.** New tools preserve native
  field names, stored dimensions and model enums. Renumbering takes original_id;
  shear/torsion rows are fixed at five/three entries. None retains a family, []
  clears it, and zero means unassigned. Legacy CSAN tools keep their interfaces.
- **Complete section reinforcement snapshots.** New set/remove tools use model
  identifiers including I/J ends and tapered groups. Required fields preserve
  inactive parameter rows and actual points, use six-entry layer rows and model
  length units, and remain separate from legacy current-CSAN tools.
- **Complete result identifiers and a transversal workflow prompt.**
  `get_analysis_results(case_name_mode="full")` passes a verified case identifier
  unchanged; the default retains ordinary static `ST:` naming. The new
  `analyze_transversal` prompt connects diagnosis, definitions, actual IDs,
  explicit settings, solving and result queries without guessing result prefixes.
- **Transversal cases and explicit deletion.** Case definitions verify real
  vehicle/lane IDs before writing and construct reduction strings from typed
  positive factors. Deletion requires a name/ID, defaults to no cascade, and
  preserves backend rejection for references in combinations or operation settings.
- **Transversal vehicles and lanes.** Complete, typed add/update definitions use
  fixed kN/m, preserve ordered lane nodes and map distribution widths to the
  native field. Each write commits once and reads back the actual ID; missing or
  ambiguous readback reports the already-committed write. Native connectivity
  rejection is preserved. `get_transversal_data` returns paged definitions.
- **Explicit live-load configuration.** `configure_live_load_system` supports the
  five native systems and defaults to `clear_existing=False`.
  `configure_operation_stage` requires all four case lists, including empty ones,
  so replacing settings cannot silently omit a family. Both commit once without
  starting analysis; unavailable client parameters fail before writes.
- **Read-only edit diagnostics.**
  `get_model_edit_readiness` returns bridge-owned preparation diagnostics even
  when model operations are blocked, without switching stages or deleting results.
  Missing client APIs, unavailable connections and unknown responses never imply
  editing is safe; preparation tokens are returned opaquely, not retained/reused.
- **`query_model_data` uses kind-specific, closed input schemas** for nodes,
  elements, boundaries, static loads, node local axes and section summaries.
  It validates filters and preserves native pagination metadata without a second
  slice. Missing APIs fail explicitly; there is no full-download fallback.
  Qiao-MCP caps lists/pages at 500; section summaries use the upstream 100-ID,
  100-item limit.
- **`get_model_data` adds nine catalog/detail kinds**: material summaries/detail,
  load-case summaries/detail, load-combination summaries/detail, construction-stage
  summaries, actual element-end sections and spans. Existing kinds keep their text
  output; paged details send limit/offset to the server. Summaries are not promised
  to be lossless write-back snapshots.

- **Existing tools expose qtmodel 2.9 options without growing the tool catalog.**
  Construction stages accept `sub_steps`; materials accept `is_orthotropic` / `ey`;
  general and elastic supports accept `coordinate`, `extra_enabled` and the
  eight-value `extra_parameters`; unidirectional elastic supports also accept
  `axis_direction`. Influence planes accept `always_divided_by_beam_shape`, and
  live-load cases accept a parallel `sub_case_optimized` boolean list.
  Options default to `None` (omitted), preserving explicit `False`, `0` and `[]`.
  Unsupported options fail before writes on older qtmodel builds.
- **Gateway guidance covers operation-stage and deletion options.**
  `update_operation_stage_setting` accepts `transversal_load_cases` on supporting
  builds; its lists replace analysis selections rather than partially update them.
  `remove_material` defaults to `cascade=True`; `remove_tendon_property` defaults
  to `False`, with `True` deleting referenced tendons and loads without a dialog.
  Both deletion methods target all objects when neither name nor index is supplied.
- **Release checks run before either registry upload.** CI and publishing share
  the locked environment, lint, type checks, offline suite and wheel/stdio check.
  `scripts/check_release.py` verifies version/tag alignment, dependencies, Python
  requirements, source modules, README and entry points across the checkout,
  wheel and source distribution. Only the checked artifacts reach publication;
  failed TestPyPI lookups are not treated as permission to upload.

### Changed

- Audited the upstream 2.9.2 source tree, including native factor/flange definitions,
  effective-width calculations, statistics, compound merges and the new
  concrete-check signature. Gateway tests cover real SDK transport, permissions,
  one-commit writes and explicit rejection on older clients. Model weight-query
  documentation now specifies fixed N instead of display units.
- **Compatibility validation.** PyPI 2.9.2 and the upstream 2.9.2 source each pass the complete
  offline suite. 2.6.4, 2.8.2 and 2.9.1 have no failures, with missing-feature
  skips recorded separately. The two existing 2.6.3 `get_load_group_names`
  contract failures remain visible.
- **Tool selection guidance.** Section geometry evaluation, stored-property
  queries and model-wide recalculation now name their distinct scopes. Group
  membership guidance points to the existing dedicated removal tool. Server
  instructions also distinguish group, node-edit and stage-view alternatives;
  existing tool names and call signatures are retained.

- **qtmodel 2.9 support.** The dependency range is now `qtmodel>=2.6.3,!=2.9.0,<2.10`
  and the lock uses 2.9.2 (identical to an upstream source revision apart from its
  unbumped version label). Every direct mdb/odb/cdb call and model query was checked against
  actual SDK signatures, including the newer source-only concrete-check changes.
  The offline suite passes on 2.6.4, 2.8.2, 2.9.1 and 2.9.2.
  A pre-existing 2.6.3 limitation remains:
  it lacks `get_load_group_names`, required by the one-shot bridge workflows.
  2.9.0 is excluded: its `add_section` validates
  `sec_property` even when it is omitted, so creating a section without explicit
  properties fails on the client. The minor bound stays: 2.9.2 removed two modules
  that 2.9.1 shipped.
- **The model-state guard now applies to PyPI installs.** 2.9.0 is the first release
  wheel with `QtServer.get_model_state`; with an older QiaoTong that does not report
  model state, tools fail closed (`state_unknown`) instead of writing unguarded.
- **BREAKING: `add_nodal_mass` takes `mass`, optional `mass_x`/`mass_y`/`mass_z`
  and `rot_x`/`rot_y`/`rot_z`; `mass_rm` is removed.** See Fixed.
- **`add_shrink_function` requires a nonempty `shrink_data`**, as does
  `add_creep_function`'s `creep_data`; qtmodel 2.9 rejects empty curves.

### Fixed

- Support tools now enable additional parameters when only their values are
  supplied, matching current upstream semantics on older supporting SDKs too.
  Explicit False still clears them; omitted values preserve the existing setting.
  A failed commit reports that the support command may already have changed the model.
- **Concrete checking validates returned completion states.** Older SDK waiters
  may return stopped failure/cancellation states without raising. The provider
  preserves that status and `run_concrete_check` reports non-success states as
  errors; imports and solves are never replayed automatically.
- **CDB model snapshots require model-write permission and a model commit.**
  An explicit nine-method set shares the dedicated/gateway commit path. Legacy
  CDB queries, file operations and solvers keep their existing behavior. A failed
  commit reports that the preceding command already ran and must not be replayed.

- **Construction-stage updates retain fractional durations.** The tool now exposes
  a number rather than an integer. Stage creation refuses older clients that
  truncate fractional durations; integer durations remain compatible. Stage docs
  also correct installation/self-weight fields and start/end load flags.
- **Nodal mass was written into the wrong fields.** QiaoTong's `mass_info` is
  `(translational mass, inertia about X, Y, Z)` — confirmed by QiaoTong's own export
  logs, the query documentation and the 2.9 docstring. `mass_y`/`mass_z` were sent
  as rotational inertias, and a mass given only as `mass_z` had no translational
  mass at all. Isotropic masses now use the layout every build accepts;
  direction-specific masses use 2.9's `mass_xyz` and are rejected by older builds
  rather than merged.
- **Creep code `1000` means user-defined functions**, not AASHTO (which is `8`);
  added `9` = BS EN 1992-2:2005. `add_time_parameter` rejects custom functions
  without `code_index=1000`, `1000` without `creep_data`, and code parameter lists
  of the wrong length (1→4, 2→3, 3→4, 4→5, 5→3, 6→4, 7→4, 8→2, 9→5 values).
- **`run_analysis` no longer reports success for an unfinished solve.** qtmodel
  returns, rather than raises, when the user terminates the solve in QiaoTong or
  when the solver stops in a non-success state; the final state is now checked.
- **Lost write replies are reported as "outcome unknown".** qtmodel 2.9 raises
  `CommandOutcomeUnknownError` instead of silently resending a write (2.8.2 resent
  once, which could apply it twice). The error now tells the client not to retry and
  to read the model back first.
- **Validation matches qtmodel 2.9.** Custom materials (`mat_type=5`) require
  `data_info`; `update_section_property` takes exactly 26 or 29 values; load
  combinations accept `TV` (transverse moving-load case).

### Security

- **The API gateway blocks methods that act outside the bridge model.** qtmodel
  2.9's `post_python_file` reads any local file and posts it to any URL for
  execution; `prepare_model_edit` can irreversibly delete results and is meant for
  the host after user approval. Both are blocked, together with `ensure_running`,
  `set_url` and `set_version`, and with `export_api_help`/`export_qt_helper`, which
  write SDK help to any path on the MCP host. `wait_solve` is blocked like
  `do_solve`: it polls without a time limit by default; use `run_analysis`.
- **Every MDB write made through the gateway is committed.** 2.9 write APIs such as
  `delete_model_object` require `update_model`; previously only `add_`/`update_`/
  `remove_` methods were committed. Project, file and view commands are not.
  Methods that change nothing although their names lack a `get_`/`query_`/`calc_`
  prefix — the local helpers `list_parameter_section_types`,
  `build_parameter_section_*_spec` and `generate_curve_node_data`, and
  `resolve_node_selection` — are treated as reads: they need no write permission and
  trigger no commit.

## [0.3.3] - 2026-09-15

### Added

- **Real structured MCP outputs.** All 131 non-image tools publish output schemas.
  Explicit response models cover connection diagnostics, model state and bridge
  workflows; text tools retain the compatible `status`/`message` envelope. Images
  remain MCP image content. The SDK no longer silently treats bare `dict` annotations
  as unstructured output.
- **Executable input constraints.** The catalog exposes 59 parameters containing
  closed-set selectors and 32 parameters containing fixed-size or nonempty arrays,
  pagination ranges, positive workflow dimensions, and fixed-size DOF/coordinate
  rows. Node coordinates retain both `[x,y,z]` and `[id,x,y,z]` formats; tendon
  inputs retain straight and track positioning, and boundary removal accepts both
  English tokens and native Chinese names. Malformed schema inputs fail before
  connection/state probes or backend dispatch. Extensible design-code
  indices, backend-owned payloads and stage-number conventions remain documented
  rather than being constrained to a guessed list.
- **Protocol regression gates.** CI checks the built wheel's initialization,
  instructions, complete parameter descriptions, output schemas, a real structured
  response and MCP error handling without QiaoTong. The offline catalog uses the
  same registration function as the server.
- **Catalog startup is independent of bridge discovery.** Initializing the MCP
  server and listing tools do not probe QiaoTong. Diagnostics and guarded operations
  perform the connectivity checks when needed, so inspection does not wait on a
  desktop session or a scan of candidate HTTP ports.

### Fixed

- **Load combinations use `[case_type, case_name, factor]`.** Correct the previously
  reversed documentation and reject reversed/malformed rows before writing. The
  envelope rule is `combine_type=3`; `2` is discriminant combination. Document MDB
  versus CDB combinations and the backend's overwrite behavior.
- **Polygon sections use the native custom-loop section type and list container.**
  Validate finite 2D points, distinct vertices and nonzero signed area; close rings
  without modifying caller-owned data and wrap the outline/holes in the SDK's list.
  The payload is checked with qtmodel's actual local geometry builder.
- **Beam-end release flags match their documented meaning.** MCP `True=released`
  is converted to native qtmodel `False=free`; omitted ends are fully connected.
  Previously flags were forwarded with the opposite meaning and omitted ends used
  the SDK's all-free defaults. Tests inspect the actual SDK request payload.
- **Prestress and file-operation guidance.** Document dependencies, retry behavior,
  recovery queries, model-host file paths and `.bfmd` as the SDK-documented format.
  Empty tendon selections and zero-node creation no longer report success.
- **Additional parameter guidance.** Clarify native cable initialization modes,
  concrete/composite section-temperature categories and track-positioned tendon
  insertion triples, rather than describing them as strain, section shapes or XYZ
  coordinates in every mode.
- **Accurate operation annotations.** Connection diagnostics are read-only; generic
  API calls, combination replacement, deletion-capable check tools and file saves disclose destructive
  potential. Model state keeps the backend's status rather than forcing success.

## [0.3.2] - 2026-09-14

### Added

- **Parameter descriptions in MCP input schemas.** The registration wrapper
  copies Google-style docstring argument descriptions into the actual JSON Schema,
  including multiline descriptions while keeping injected Context out of inputs.
- **Optional `t_out` on `add_thickness` and `show_view` on `run_analysis`.**
  Separate in-plane/out-of-plane thickness and the QiaoTong solver progress
  window are exposed without changing existing defaults. Real API signatures
  are checked before opt-in calls, so unsupported builds fail before any write
  or solve rather than silently ignoring the option. The window does not alter
  background execution, polling or the total solve budget.
- **Offline coverage and usage guidance for fifteen new MDB management APIs:**
  twelve analysis-setting resets plus `copy_thicknesses`,
  `arrange_thickness_ids` and `remove_thicknesses`, using the existing gateway.
- **`get_model_status` tool and a model-state guard on every tool.** qtmodel 2.8
  exposes `QtServer.get_model_state()`, a snapshot QiaoTong owns: whether a model
  is open, whether the UI is in preprocessing / solving / postprocessing, whether
  the displayed stage is the base stage, and a `capabilities` map. Each tool is
  now classified (`model_read`, `model_write`, `stage_write`, `result_read`,
  `check_*`, `analysis_run`, `view`, `lifecycle`) and refused up-front when the
  bridge says that operation is not allowed, instead of failing half-way through
  a write.
  - Two "state unavailable" cases are deliberately handled differently:
    `guard_unavailable` (the installed qtmodel has no `get_model_state`) passes
    through, preserving 0.3.1 behaviour; `state_unknown` (qtmodel has the API but
    QiaoTong did not send `model_state`, i.e. the software is too old) fails
    closed, because with the 2.8.2 handshake gone this is the only signal that
    the software predates the feature.
- **qtmodel 2.8 overview kinds in `get_model_data`** — `summary`,
  `analysis_context`, `project_metadata`, `check_context`,
  `structure_group_summaries`. These are the single-round-trip, agent-oriented
  endpoints upstream added in 2.8 (`odb_model_overview`). Payloads are passed
  through unmapped (their schema is defined server-side); on qtmodel 2.6.3 they
  return an explicit "requires 2.8+" message rather than an error.

### Changed

- **Sync qtmodel source through 2026-09-08, including the query migration,
  typed model records and domain-module split.** Model queries now prefer `mdb`, with capability-based fallback
  to legacy `odb` builds. Existing-model section geometry maps to
  `mdb.get_model_section_shape`, not the local `get_section_shape` builder.
  Analysis results and visualization remain on `odb`. MDB `get_`, `query_` and
  `calc_` gateway calls require read permission and do not refresh the model;
  state-changing calls such as `calculate_section_property` retain the write guard.
- **Keep the published qtmodel dependency and lock unchanged.** Upstream still
  labels these commits 2.8.2. The 2026-09-08 source restores the helper
  deleted by the module split; offline compatibility checks now cover this latest
  source and the PyPI 2.8.2 build. The published wheel does not yet include the
  new options or management APIs; support is detected by capability, not version.
- **Dependency bound widened to `qtmodel>=2.6.3,<2.9`.** qtmodel 2.8.2 removed
  the strict version handshake (`get_connection_status` now always reports
  `compatible=True` once connected), so a qtmodel minor bump no longer forces a
  matching QiaoTong upgrade. `version_mismatch` can therefore only appear with
  qtmodel 2.6/2.7; docs and the `check_qiaotong_connection` description say so.
- **Compatibility table rewritten** to describe the pre- and post-2.8.2 matching
  rules, and to note that two builds of "2.8.2" exist: the PyPI wheel
  (2026-08-20) lacks `get_model_state`, while the upstream source at the same
  version has it. Qiao-MCP
  detects the capability, not the version.

### Fixed

- **Bridge workflows use resolved entity IDs.** Both templates build elements and
  supports from the node IDs read back in coordinate order, reuse the requested
  material and section by exact name, and allocate element IDs above the existing
  maximum. Incomplete node readback or unverifiable geometry stops before elements
  and supports are written. Missing continuous-bridge sections and invalid dimensions
  fail before geometry creation; property creation errors are no longer swallowed.
  Results include node, element, support, material and section IDs. Partial writes
  are not rolled back, and repeated workflows can add duplicate elements/supports.
- **Tool guidance matches the exposed catalog.** Material and section lookups now
  point to `get_model_data`. Load, stage, temperature, tendon, display and modification
  descriptions clarify units, prerequisites, tool selection and side effects.
- **MCP initialization reports the Qiao-MCP package version**, rather than the SDK
  version, so clients and directory inspections can identify the running release.
- **Partial plate updates retain `plate_type`.** Updating another property no longer
  silently changes a thick plate into a thin plate.
- **Correct the plate-thickness type description:** `thick_type=0` is an ordinary
  plate and `1` is a ribbed plate; unequal thickness is controlled by `t_out`.
- **Section-property recalculation retains model-write protection.** Both the
  dedicated tool and API gateway now require `modify_model`; the gateway no
  longer treats every `calculate_*` MDB method as a read-only query.
- **Typed query records stay structured.** Recursively normalize `to_dict()` /
  `Mapping` objects, including nested records and section properties, before
  MCP serialization. Materials, loads, boundaries, tendons, overviews, resources
  and gateway responses no longer become Python object representations.
  Public-attribute fallback remains for older qtmodel classes.
- **Import diagnostics distinguish an absent qtmodel package from a broken
  installation.** Missing internal modules or dependencies are reported with
  their original exception instead of misleadingly asking to install qtmodel.
- **`run_analysis` ignored its `read_timeout` budget on qtmodel 2.6.3+.** Since
  2.6.3 `mdb.do_solve` defaults to `sync=True`, under which QiaoTong blocks
  inside the HTTP request and `wait` / `max_wait` / `poll_interval` are never
  read (`if wait and not sync`). The provider passed `wait=True, max_wait=3600`
  believing it was polling; the effective limit was the request's default
  600-second read timeout, after which the tool reported a timeout while the
  solve carried on in the background. The provider now passes `sync=False`,
  restoring the background-task + poll path so `read_timeout` is the real total
  budget — the path upstream itself recommends for large models. Guarded by a
  new semantics test.

---

## [0.3.1] - 2026-08-15

### Added

- **Backend selection via `BRIDGE_PROVIDER`** — the 132 tools are now decoupled from
  any single backend. `create_provider()` dispatches by name with lazy imports, so a
  missing dependency in one backend does not break the others. Adding a backend means
  implementing `BridgeProvider` and registering one line — no tool-layer changes.
  QiaoTong (`qtmodel`) remains the default.
  - Unknown values fail at startup and list the valid choices, rather than silently
    falling back to the default. Selecting the wrong backend and connecting to a
    different application would only surface as incorrect analysis results.
- **MCP Registry metadata** (`server.json`) for publication to the
  [official registry](https://registry.modelcontextprotocol.io/), including the
  `mcp-name` ownership marker required for PyPI verification.

### Fixed

- **Abstraction leak in the startup path** — the server log read
  `QtModelProvider._unavailable_reason`, a backend-private attribute. Any second
  backend that did not happen to use the same attribute name would raise
  `AttributeError` during import, before any tool could run. `unavailable_reason()`
  is now part of the `BridgeProvider` contract, with a default implementation that
  stays compatible with the existing attribute.

### Documentation

- Corrected the QiaoTong links: official page is
  <https://www.brdi.com.cn/Software.html>; the user manual is at
  <https://soratayang.github.io/>.
- Added a "Backend Selection" section and a three-step guide for adding a backend.

---

## [0.3.0] - 2026-08-14

### ⚠️ BREAKING CHANGES

- **Minimum QiaoTong version is now 2.6.3** (qtmodel API version 2.6.3)
  - Previous versions (0.1.x, 0.2.x) required qtmodel 2.6.2
  - Users must upgrade QiaoTong software to 2.6.3+ before installing qiao-mcp 0.3.0
  - See [Version Compatibility](README.md#compatibility) for the full compatibility matrix

### Added

- **`get_connection_status` tool** — comprehensive connection diagnostics that distinguish three failure modes:
  - `qtmodel_not_installed` — package missing, run `uv add qtmodel`
  - `software_not_running` — QiaoTong not launched, start the application
  - `version_mismatch` — QiaoTong API version incompatible with qtmodel, upgrade software
  - Returns structured JSON with `status`, `message`, `action`, and version metadata
- **Smart localhost guidance** — when connection fails and `QIAOTONG_HTTP_URL` points to localhost/127.0.0.1, the tool now suggests checking if the user is connecting from a different machine (e.g. macOS client → Windows QiaoTong) and prompts for the LAN IP
- **Node ID tracking** — `create_nodes_linear` now returns the actual node IDs assigned by QiaoTong backend, even when numbering differs from the requested `start_id`
  - Prevents silent numbering mismatches that would cause downstream element creation to fail
  - Reports ID sequences compactly (e.g. "1–10, 15, 20–25") while preserving order

### Changed

- **Version strategy shifted from mirroring qtmodel to independent semver** — qiao-mcp versions now evolve independently; qtmodel compatibility is declared via dependency bounds and documented in the compatibility table
- **Dependency pinning tightened**:
  - `qtmodel>=2.6.3,<2.7` (was `>=2.6.2` without upper bound in 0.2.x)
  - `mcp>=1.29,<2` (was `>=1.0.0,<2` — now reflects actual usage of 1.29+ APIs)
- **`create_nodes_linear` now honors `start_id`** — fixed silent ignore of `start_id` parameter (was hardcoded to `numbering_type=1`; now uses `numbering_type=2` to respect user-specified IDs)

### Fixed

- **Crash when qtmodel installed but QiaoTong not running** — `get_connection_status` no longer raises `TypeError: argument of type 'NoneType' is not iterable` when `active_url` is `None`
- **Misleading localhost connection advice** — corrected internal comment and tool message that incorrectly suggested "Windows HTTP.sys rejects 127.0.0.1 Host headers" (actual issue: localhost can't reach a different machine's QiaoTong instance)
- **Unhandled exceptions during provider initialization** — QtModelProvider now catches all connection errors and wraps them in actionable unavailability messages

### Documentation

- **README rewritten** — Version Compatibility section now shows a clear table mapping qiao-mcp versions to required qtmodel/QiaoTong versions, replacing the old encoding-based explanation
- **Bilingual error messages** — all tool error messages now include both English and Chinese (中文) guidance

---

## [0.2.1] - 2024-08-04

### Fixed

- CI: Fix backmerge and publish workflow issues

---

## [0.2.0] - 2024-08-03

### Added

- Initial public release
- Support for qtmodel 2.6.2
- Core modeling tools: nodes, elements, materials, sections, loads, boundary conditions
- Solve and query tools for structural analysis results
- Generic API gateway for qtmodel methods not yet wrapped

[Unreleased]: https://github.com/SorataYang/qiao-mcp/compare/v0.8.1...HEAD
[0.8.1]: https://github.com/SorataYang/qiao-mcp/compare/v0.8.0...v0.8.1
[0.8.0]: https://github.com/SorataYang/qiao-mcp/compare/v0.7.0...v0.8.0
[0.7.0]: https://github.com/SorataYang/qiao-mcp/compare/v0.6.0...v0.7.0
[0.6.0]: https://github.com/SorataYang/qiao-mcp/compare/v0.5.1...v0.6.0
[0.5.1]: https://github.com/SorataYang/qiao-mcp/compare/v0.5.0...v0.5.1
[0.5.0]: https://github.com/SorataYang/qiao-mcp/compare/v0.3.3...v0.5.0
[0.3.3]: https://github.com/SorataYang/qiao-mcp/compare/v0.3.2...v0.3.3
[0.3.2]: https://github.com/SorataYang/qiao-mcp/compare/v0.3.1...v0.3.2
[0.3.1]: https://github.com/SorataYang/qiao-mcp/compare/v0.3.0...v0.3.1
[0.3.0]: https://github.com/SorataYang/qiao-mcp/compare/v0.2.1...v0.3.0
[0.2.1]: https://github.com/SorataYang/qiao-mcp/compare/v0.2.0...v0.2.1
[0.2.0]: https://github.com/SorataYang/qiao-mcp/releases/tag/v0.2.0
