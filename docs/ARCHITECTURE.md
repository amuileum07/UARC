# UARC Architecture & Module Map

This document explains how UARC is structured, how data moves across process
boundaries, which dependency rules each layer enforces, and where every module,
script, and technical guide lives.

For local setup commands see [DEVELOPMENT.md](DEVELOPMENT.md); for coding
conventions see [CODING_STYLE.md](../CODING_STYLE.md); for contribution steps
see [CONTRIBUTING.md](../CONTRIBUTING.md).

---

## 1. High-level system architecture

UARC is a **single-machine desktop application** (not a web service). A React +
Dockview UI runs inside a native `pywebview` window and communicates with Python
exclusively through serialized JSON calls on `window.pywebview.api`. Heavy
numerical flights and optional CAD/CFD tools run in isolated child processes so
the UI thread stays responsive and native library crashes or cancellations can
be reaped cleanly.

```mermaid
flowchart TD
    subgraph UI["Frontend (frontend/src/ — React, TypeScript, Vite)"]
        App["App.tsx (Dockview layout)"]
        Ctx["workspace.tsx + workspaceContexts.tsx\n+ useRunHistory.ts + useEnvironmentSync.ts\n(Design / Environment / Simulation / Playback)"]
        Features["features/ (rocket, environment, results)"]
        PureLib["lib/*.ts (pure geometry, edit, terrain, weather, forms)\n+ generated lib/types.ts"]
        BridgeTS["lib/bridge.ts (typed JSON IPC client)"]
        App --> Ctx
        Ctx --> Features
        Features --> PureLib
        Ctx --> BridgeTS
    end

    subgraph Host["Desktop Host Process (backend/app/)"]
        Main["main.py + desktop_runtime.py + windows_runtime.py"]
        BridgePy["bridge.py + bridge_handlers/ (JSON IPC facade & domain mixins)"]
        Schemas["schemas/*.py (14 strict Pydantic V2 DTO modules)"]
        Domain["Domain compilers & solvers\ndesign.py, aerodynamics.py, compressible_drag.py,\nsu2_drag.py, component_drag.py, materials.py,\ncad.py, terrain*.py, weather.py, importers/"]
        Jobs["simulation/jobs.py (bounded queue, 1 worker + 8 pending)"]
        Storage["storage.py + storage_snapshots.py + storage_telemetry.py\n(host-only SQLite, atomic snapshots, .npy/CSV reader)"]
        Main --> BridgePy
        BridgePy --> Schemas
        BridgePy --> Domain
        BridgePy --> Jobs
        Jobs --> Storage
    end

    subgraph Children["Isolated Child Processes"]
        Worker["simulation/worker.py (spawn)\n-> engine.py + monte_carlo.py + RocketPy"]
        StepProc["importers/step_worker.py (Open CASCADE, installed on demand)"]
        CfdProc["su2_mesh.py (Gmsh) + SU2_CFD (SU2 8.x), installed on demand"]
        Bench["avionics/ + radio/ + bench/ (C++ / virtual hardware)"]
    end

    BridgeTS -- "window.pywebview.api (JSON)" --> BridgePy
    Jobs -- "spawn + frozen SimulationConfig" --> Worker
    Worker -- "atomic result files + .npy" --> Storage
    Domain -- "subprocess" --> StepProc
    BridgePy -- "Su2Job subprocess" --> CfdProc
    BridgePy --> Bench
```

---

## 2. Core runtime data flows

### A. Design edit, preview, and 6-DOF flight simulation

```mermaid
sequenceDiagram
    participant UI as React Workspace
    participant Bridge as bridge.py
    participant Design as design.py
    participant Jobs as simulation/jobs.py
    participant Store as storage.py
    participant Worker as simulation/worker.py (spawn)

    UI->>Bridge: preview_design(design_json)
    Bridge->>Design: RocketDesign.validate -> compile_design()
    Design-->>UI: DesignPreview (SimulationConfig + mass/CG/inertia + Cd0/CP report + stability margin)

    UI->>Bridge: submit_design(design_json)
    Bridge->>Jobs: enqueue(design, compiled SimulationConfig)
    Jobs->>Store: snapshot input assets & write queued run metadata (SQLite)
    Jobs-->>UI: RunRecord (queued)
    Jobs->>Worker: spawn isolated process with frozen input.json
    Worker->>Worker: build RocketPy objects -> Flight (+ optional Monte Carlo / sensors)
    Worker->>Store: write telemetry.npy, summary.json, solver.log, complete.json
    Jobs->>Store: commit succeeded state (SQLite) + notify UI
    UI->>Bridge: get_summary(run_id) / get_telemetry(run_id, query)
    Bridge->>Store: read summary + decimated mmap rows
    Store-->>UI: FlightSummary + TelemetryResult
```

### B. Whole-rocket STEP to SU2 CFD to portable `.uarc` replay

1. **Import (`importers/step_rocket.py` → `step_worker.py` → `airframe.py`):**
   Open CASCADE triangulates closed solids in a child process; `airframe.py`
   aligns the body axis, chains cylindrical tubes with conical transitions and
   boattails, fits the nose meridian, and measures fin planforms and symmetric
   cross-sections (`square`, `double_wedge`, `hexagonal`, `airfoil`, `beveled`).
2. **Mesh & Solve (`su2.py` → `su2_mesh.py` → `SU2_CFD`):**
   `exterior()` converts the editable `RocketDesign` moldline, including conical
   transitions and boattails, into a `1/(2n)` symmetry-sector geometry JSON; `su2_mesh.py` runs Gmsh in a clean child
   process; `Su2Job` runs SU2 8.x RANS-SA per Mach point, verifies 60-iteration
   residual/Cauchy convergence (retrying a failed Mach once with fixed, smaller
   time steps and unchanged criteria), extracts 3D pressure drag from
   `forces_breakdown.dat`, and pairs it with `friction_drag()` (`su2_drag.py`).
3. **Portable Replay (`su2_drag.py` + `simulation/engine.py`):**
   The solved `Su2Drag` table (including wetted `DragSurface` patches and
   `geometry_sha256`) is stored inside `.uarc`. Replaying flights requires **no**
   Open CASCADE, Gmsh, or SU2; editing any external moldline dimension changes
   `geometry_hash()` and invalidates stale CFD data automatically.

---

## 3. Dependency boundaries (enforced architectural rules)

| Layer | May depend on | Must NOT depend on |
| --- | --- | --- |
| `backend/app/schemas/` | stdlib, Pydantic | `rocketpy`, `pywebview`, `app.simulation`, `app.bridge`, `app.storage`, `app.design` |
| `backend/app/simulation/engine.py` | `app.schemas`, `aerodynamics`, `su2_drag`, `component_drag`, `terrain_flight`, RocketPy, NumPy/SciPy | `pywebview`, `app.bridge`, `app.storage`, `app.design` |
| `backend/app/su2_drag.py`, `aerodynamics.py`, `compressible_drag.py` | `app.schemas`, stdlib, NumPy/SciPy | `gmsh`, `OCP`, `SU2_CFD`, `pywebview`, `app.storage` |
| `backend/app/bridge.py`, `backend/app/bridge_handlers/` | `app.schemas`, domain modules, `JobManager`, `LibraryStore` | RocketPy runtime objects (`Flight`, `Rocket`, `Motor`, `Tank`) |
| `frontend/src/lib/*.ts` | pure TypeScript / browser-free helpers + generated `lib/types.ts` | React state/DOM (except `bridge.ts`, `diagnostics.ts`, `i18n.ts`, `webgl.ts`) so Node unit tests run headless |
| `frontend/src/lib/types.ts` | Generated strictly by `backend/scripts/export_frontend_types.py` | Hand edits (overwritten by CI DTO check) |

---

## 4. Complete module layout

### Backend (`backend/app/`)

| Group / Path | Files | Responsibility |
| --- | --- | --- |
| **DTO Schemas** (`app/schemas/`) | `common.py`, `aerodynamics.py`, `analysis.py`, `circuit.py`, `design.py`, `diagnostics.py`, `environment.py`, `libraries.py`, `propulsion.py`, `radio.py`, `rocket.py`, `simulation.py`, `terrain.py`, `weather.py` | Authoritative Pydantic V2 models (`EngineConfig`), strict validation, JSON Schema & TypeScript DTO source |
| **Design & Materials** | `design.py`, `design_files.py`, `cad.py`, `interference.py`, `materials.py`, `sensor_presets.py` | Editable component design → joint placement and mass/CG/inertia compilation, on-demand overlap check, `.uarc` validation/export, STL/CAD mass properties, offline material & sensor catalogues |
| **Aerodynamics & SU2 CFD** | `aerodynamics.py`, `transonic_drag.py`, `compressible_drag.py`, `component_drag.py`, `stability.py`, `su2_drag.py`, `su2.py`, `su2_mesh.py`, `su2_install.py`, `python_tools.py`, `downloads.py` | Preview stability margin, `subsonic_v1`, `subsonic_v2`, `compressible_v1`, paired CFD increments, portable `su2_rans_sa_v1` lookup, local Gmsh/SU2 job runner, pinned SU2 download |
| **Importers** (`app/importers/`) | `openrocket.py`, `stl.py`, `step.py`, `step_worker.py`, `airframe.py`, `step_rocket.py`, `weather.py`, `measurements.py`, `flight_record.py` | Bounded offline importers for `.ork`, `.stl`, `.step`/`.stp` parts and whole rockets, CSV/XLSX weather and Monte Carlo measurement CSVs |
| **Simulation Engine & Jobs** (`app/simulation/`) | `engine.py`, `terrain_flight.py`, `monte_carlo.py`, `calibration.py`, `worker.py`, `jobs.py`, `__main__.py` | RocketPy assembly, terrain-contact adapter, sequential Monte Carlo & sensor simulation, `spawn` worker entry point, bounded host queue |
| **Environment (Terrain & Weather)** | `terrain.py`, `terrain_sources.py`, `weather.py`, `http.py` | AWS Terrarium / OpenTopography / local GeoTIFF DEM grids, Open-Meteo / Wyoming soundings, fixed-endpoint TLS HTTP client |
| **Desktop Host, CLI & Storage** | `__main__.py`, `main.py`, `bridge.py`, `bridge_handlers/{cad_cfd,avionics,environment,simulations}.py`, `cli.py`, `storage.py`, `storage_snapshots.py`, `storage_telemetry.py`, `config.py`, `desktop_runtime.py`, `windows_runtime.py`, `logging.py`, `native_output.py` | CLI dispatch (`uarc`, `uarc-data`), pywebview window lifecycle, JSON IPC facade & domain mixins, SQLite metadata store, bounded asset snapshots, telemetry decimation/CSV export, Windows prerequisite wizard, JSONL & fd-level diagnostics |
| **Avionics & Radio Benches** (`app/avionics/`, `app/radio/`, `backend/bench/`) | `avionics/*.py` (23 modules), `radio/*.py` (6 modules), `bench/{drivers,esp32s3,lora_bridge,offline,sketch,virtual}/` | Closed-loop flight-controller verification, KiCad/pin-map schematic import, Arduino/GitHub/ZIP library store, LoRa/XBee codec & replay, isolated C++ shims |

### Frontend (`frontend/src/`)

| Path | Responsibility |
| --- | --- |
| `App.tsx`, `main.tsx`, `styles.css` | Top-level Dockview workspace composition, header controls, global CSS tokens |
| `workspace.tsx`, `workspaceContexts.tsx`, `useRunHistory.ts`, `useEnvironmentSync.ts` | Application state split across 4 render-isolated contexts (`Design`, `Environment`, `Simulation`, `Playback`) with dedicated run-history and terrain/weather sync hooks. Design changes and undo go through the `lib/designHistory.ts` reducer |
| `locales/` | English text by Korean source: `en.ts` for the interface, `en.backend.json` for engine messages |
| `components/` | Reusable schema-driven form controls (`ConfigFields.tsx`, `Fields.tsx`), alerts and panel menu (`Alerts.tsx`, `ViewMenu.tsx`), validated JSON editor (`DesignJson.tsx`), error boundary |
| `features/rocket/` | Rocket design editor (`Editor.tsx`, `Settings.tsx`, `Materials.tsx`, `DragEditor.tsx`, `CadAssembly.tsx`, `StepRocket.tsx`, `Su2Controls.tsx`, `OpenRocket.tsx`, `CircuitImport.tsx`, `FlightAnalysis.tsx`, `SensorSettings.tsx`, `LibraryManager.tsx`, `RocketView.tsx` [2D SVG], `Rocket3D.tsx` [Three.js]) |
| `features/environment/` | Launch site search, weather forecasts/files (`Environment.tsx`, `Weather.tsx`, `WeatherFile.tsx`, `SiteSearch.tsx`), terrain sources & Cesium 3D globe (`TerrainSources.tsx`, `TerrainMap.tsx`, `useCesiumMap.ts`, `cesiumScene.ts`, `awsTerrain.ts`, `mapTerrain.ts`) |
| `features/results/` | Run history, summary metrics, SVG charts, Monte Carlo/sensor summaries & CSV export (`Results.tsx`, `Query.tsx`, `AnalysisResults.tsx`, `FlightFit.tsx`) |
| `lib/` | Pure logic (`geometry.ts`, `assembly.ts`, `cadMesh.ts`, `edit.ts`, `designHistory.ts`, `parts.ts` [part type registry], `forms.ts`, `templates.ts`, `stability.ts`, `i18n.ts`, `panels.ts`, `runStatus.ts`, `materials.ts`, `sensorPresets.ts`, `analysis.ts`, `telemetry.ts`, `geography.ts`, `terrain.ts`, `weather.ts`, `preview.ts`, `history.ts`), IPC/runtime helpers (`bridge.ts`, `diagnostics.ts`, `webgl.ts`), generated `types.ts`, and `*.test.mjs` unit tests |

### Scripts (`backend/scripts/`)

| Category | Scripts |
| --- | --- |
| **Schema & Fixture Generators** | `export_frontend_types.py`, `create_step_example.py`, `import_cad_part.py`, `su2_drag_table.py`, `export_flight_sensors.py` |
| **Aerodynamic & Performance Audits** | `validate_aerodynamics.py`, `validate_su2_highspeed.py`, `validate_su2_boattail.py`, `benchmark_backend.py` |
| **Avionics & Virtual Hardware Checks** | `build_avionics_bench.py`, `check_flight_sensors.py`, `check_virtual_hardware.py`, `check_virtual_protocols.py`, `check_library_ui.js` |
| **Packaging & Release** | `build_python.py`, `build_desktop.py`, `release_desktop.py` |
| **End-to-End Smoke & UI Acceptance** | `smoke_python.py`, `smoke_bundle.py`, `smoke_gui.py`, `smoke_desktop.py`, `desktop_check.js`, `diagnostics_check.js`, `probe_webgl.js`, `probe_workspace.js` |

---

## 5. Modularity status & future structural work

Core layer boundaries have zero violations. The four primary single-file
hotspots (`bridge.py`, `storage.py`, `workspace.tsx`, and `TerrainMap.tsx`) have
been decomposed into domain mixins, focused storage helpers, React sync hooks,
and a Cesium scene controller without breaking external IPC, DTO, or render
isolation contracts:

- **`backend/app/bridge.py` + `backend/app/bridge_handlers/`:** `DesktopBridge`
  remains the thin JSON IPC facade & logging/diagnostics boundary while CAD/CFD,
  avionics, environment, and simulation endpoints live in dedicated mixins.
- **`backend/app/storage.py` + `storage_snapshots.py` + `storage_telemetry.py`:**
  SQLite metadata and lock ownership stay in `storage.py`, while bounded input
  snapshotting and mmap telemetry decimation / CSV export are isolated helpers.
- **`frontend/src/workspace.tsx` + `useRunHistory.ts` + `useEnvironmentSync.ts`:**
  async history watching and terrain/weather auto-sync live in dedicated hooks
  while preserving the 4-context render-isolation boundary.
- **`frontend/src/features/environment/TerrainMap.tsx` + `useCesiumMap.ts` + `cesiumScene.ts`:**
  imperative Cesium viewer setup, imagery attachment, and entity rendering are
  separated from the declarative toolbar and status panel.

Remaining optional structural work for future contributors:

1. **Flat top-level `backend/app/*.py`:** aerodynamics/SU2 (6 files),
   terrain/weather (3 files), and OS runtime/logging (4 files) can be grouped
   into domain subpackages later if top-level navigation becomes crowded.
2. **Large domain files (`design.py`, `su2.py`, `airframe.py`, `Editor.tsx`):**
   prefer extracting cohesive helpers when adding major features rather than
   expanding existing monolith functions.

---

## 6. Documentation index

### Onboarding, Architecture & Process
- [README.md](../README.md) `[EN]` — Project overview, installation, aerodynamic reliability scope, roadmap.
- [CONTRIBUTING.md](../CONTRIBUTING.md) `[EN]` — Contributor quickstart, change routing table, PR checklist.
- [CODING_STYLE.md](../CODING_STYLE.md) `[EN]` — Python/TypeScript coding conventions and DTO/engine rules.
- [docs/ARCHITECTURE.md](ARCHITECTURE.md) `[EN]` — System architecture, data flows, dependency rules, module map (this document).
- [docs/DEVELOPMENT.md](DEVELOPMENT.md) `[EN]` — Source setup, checks, runtime data layout, release summary.
- [docs/CI_RELEASE_GUIDE.md](CI_RELEASE_GUIDE.md) `[KO]` — Feature-to-test matrix, CI verification standards, release procedure.
- [docs/PACKAGING.md](PACKAGING.md) `[EN]` — Python wheels, PyInstaller bundles, diagnostics, desktop acceptance, PyPI Trusted Publishing.
- [docs/VALIDATION.md](VALIDATION.md) `[EN]` — Chronological verification log and recorded test/CI runs.
- [docs/RELEASE_NOTES.md](RELEASE_NOTES.md) `[EN]` — Release notes template embedded in GitHub Releases.

### Rocket Design, Aerodynamics & Simulation
- [docs/DESIGN.md](DESIGN.md) `[EN]` — Component coordinates, mass/inertia equations, material catalogue.
- [docs/AERODYNAMICS.md](AERODYNAMICS.md) `[EN]` — `subsonic_v1`, `subsonic_v2`, `transonic_v1`, `compressible_v1`, `su2_rans_sa_v1` equations, NACA/RASAero II validation tables, limits.
- [docs/STEP_ROCKET_KO.md](STEP_ROCKET_KO.md) `[KO]` — Whole-rocket STEP recognition, beveled fin sections, local Gmsh/SU2 CFD workflow.
- [docs/DESIGN_INPUTS_KO.md](DESIGN_INPUTS_KO.md) `[KO]` — STL/STEP CAD assembly parts, paired CFD `component_drag`, measurement CSVs.
- [docs/OPENROCKET.md](OPENROCKET.md) `[EN]` — Supported `.ork` import mapping and explicit rejections.
- [docs/FLIGHT_ANALYSIS.md](FLIGHT_ANALYSIS.md) `[EN]` — Monte Carlo dispersion, sensor presets/noise models, CSV exports.
- [docs/GUI.md](GUI.md) `[EN]` — Desktop UI, 3D rendering, terrain/weather requirements and acceptance criteria.
- [backend/README.md](../backend/README.md) `[EN]` — Backend CLI, bridge methods, storage/worker limits, engine API.
- [frontend/README.md](../frontend/README.md) `[EN]` — Frontend workspace controls, map/weather/terrain behavior, pnpm checks.

### Avionics, Virtual Hardware & Telemetry
- [docs/AVIONICS_BENCH.md](AVIONICS_BENCH.md) `[EN]` — Closed-loop flight controller bench and isolated USB board builds.
- [docs/MCU_FIRMWARE_KO.md](MCU_FIRMWARE_KO.md) `[KO]` — In-app firmware tests for each microcontroller.
- [docs/AVIONICS_OFFLINE_KO.md](AVIONICS_OFFLINE_KO.md) `[KO]` — PC-only avionics verification suite and fault injection.
- [docs/AVIONICS_P0_KO.md](AVIONICS_P0_KO.md) `[KO]` — P0 follow-up verification on the PC candidate controller.
- [docs/AVIONICS_VERIFICATION_GAPS_KO.md](AVIONICS_VERIFICATION_GAPS_KO.md) `[KO]` — Open hardware/firmware verification gaps.
- [docs/FLIGHT_SENSOR_INTEGRATION_KO.md](FLIGHT_SENSOR_INTEGRATION_KO.md) `[KO]` — Schematic/pin-map import through sensor preset & flight software checks.
- [docs/VIRTUAL_HARDWARE_KO.md](VIRTUAL_HARDWARE_KO.md) `[KO]` — Virtual I²C/SPI/UART hardware checks and library manager.
- [docs/VIRTUAL_PROTOCOLS_KO.md](VIRTUAL_PROTOCOLS_KO.md) `[KO]` — Register-level sensor and radio protocol verification without boards.
- [docs/RADIO_TELEMETRY.md](RADIO_TELEMETRY.md) `[EN]` — Offline LoRa/XBee telemetry simulation, serial downlink and ground capture.
