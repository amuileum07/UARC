# Contributing to UARC

Thank you for contributing to UARC. This guide gets you from a fresh clone to a
verified pull request quickly and points to the right architectural and testing
rules for your change.

## 1. Quick orientation (start here)

Read in this order depending on what you are changing:

1. [Architecture & Module Map](docs/ARCHITECTURE.md) — system boundaries, data
   flows, module ownership and full documentation index.
2. [Development Setup](docs/DEVELOPMENT.md) — local Python/Node toolchains and
   dev-server commands.
3. [Coding Style](CODING_STYLE.md) — strict Pydantic DTOs, SI units, solver
   isolation, Ruff/Biome/Prettier conventions.
4. [CI & Release Guide](docs/CI_RELEASE_GUIDE.md) — which regression tests to
   add per change area and how release verification works.

## 2. Local setup

Requires **Python 3.13.x**, [uv](https://docs.astral.sh/uv/getting-started/installation/),
**Node.js 22.20+**, and the pnpm version pinned in `package.json`.

From the repository root:

```bash
corepack pnpm --dir frontend install --frozen-lockfile
corepack pnpm build
cd backend
uv sync --locked
uv run --locked uarc
```

For hot-reloading UI edits, run `corepack pnpm dev` in one terminal (repository
root) and `uv run --locked uarc --dev-url http://localhost:5173` in another
(`backend/`).

Optional CAD/CFD work (whole-rocket STEP recognition and local SU2 solving)
additionally uses `--with cadquery-ocp-novtk==8.0.1.1.0 --with gmsh`. SU2 is
installed on the first solve or by `uarc-data install-su2`; `SU2_RUN` selects
another SU2 8.x `bin/` directory. See
[docs/STEP_ROCKET_KO.md](docs/STEP_ROCKET_KO.md). Core CI runs without those
optional dependencies, so any test requiring `OCP`, `gmsh`, or `SU2_CFD` must
skip cleanly when absent.

## 3. Where to make changes

| Task | Primary files to inspect / edit | Key tests to run / extend |
| --- | --- | --- |
| Add or change a design/config/result field | `backend/app/schemas/*.py`, then run `backend/scripts/export_frontend_types.py` | `backend/tests/test_design.py`, `test_engine.py`, `frontend/src/lib/bridge.test.mjs` |
| Edit mass/inertia compilation or material presets | `backend/app/design.py`, `materials.py`, `cad.py`, `interference.py` | `backend/tests/test_design.py`, `test_materials.py`, `test_assembly.py` |
| Change aerodynamics (`subsonic_v1`, `compressible_v1`, `su2_rans_sa_v1`) | `backend/app/aerodynamics.py`, `compressible_drag.py`, `component_drag.py`, `su2*.py` | `backend/tests/test_aerodynamics.py`, `test_compressible_drag.py`, `test_su2.py` |
| Add or fix a file importer (`.ork`, STL, STEP, weather CSV/XLSX) | `backend/app/importers/*.py` | `backend/tests/test_importers.py`, `test_step_rocket.py`, `test_weather_files.py` |
| Change flight execution, Monte Carlo, or worker lifecycle | `backend/app/simulation/*.py`, `storage.py` | `backend/tests/test_physics.py`, `test_jobs.py`, `test_flight_analysis.py`, `test_files.py` |
| Modify terrain or weather providers | `backend/app/terrain*.py`, `weather.py`, `frontend/src/features/environment/` | `backend/tests/test_terrain_sources.py`, `test_weather.py`, `frontend/src/lib/terrain.test.mjs`, `weather.test.mjs` |
| Update desktop IPC bridge or native window lifecycle | `backend/app/bridge.py`, `main.py`, `desktop_runtime.py`, `frontend/src/lib/bridge.ts` | `backend/tests/test_desktop.py`, `test_logging.py`, `frontend/src/lib/bridge.test.mjs` |
| Edit UI panels, 2D/3D previews, or workspace state | `frontend/src/features/`, `components/`, `lib/`, `workspace*.tsx` | `frontend/src/lib/*.test.mjs`, `frontend/scripts/desktop_check.test.mjs` |
| Add an airframe part type | `backend/app/schemas/design.py`, `design.py`, then its entry in `frontend/src/lib/parts.ts` (TypeScript reports a missing one) | `backend/tests/test_design.py`, `frontend/src/lib/parts.test.mjs` |
| Add or change interface text | `t("한국어 원문")` in the component and `frontend/src/locales/en.ts` | `frontend/src/lib/i18n.test.mjs` |
| Add or change a message the backend shows | The Korean string in `backend/app/` and `frontend/src/locales/en.backend.json` | `backend/tests/test_translations.py` |
| Change the stability margin | `backend/app/stability.py`, `frontend/src/lib/stability.ts` | `backend/tests/test_stability.py`, `frontend/src/lib/stability.test.mjs` |
| Work on avionics/radio benches or virtual hardware | `backend/app/avionics/`, `app/radio/`, `backend/bench/` | `backend/tests/test_avionics*.py`, `test_radio.py`, `test_libraries.py` |

## 4. Non-negotiable architectural rules

- **Pure, strict DTOs (`app/schemas/`):** inherit from `EngineConfig`
  (`extra="forbid", strict=True`), keep lossless JSON round-trips, and never
  import RocketPy, pywebview, storage, or simulation modules in `app/schemas/`.
- **Regenerate TypeScript DTOs after schema changes:** run
  `uv run --locked python scripts/export_frontend_types.py` from `backend/` and
  format `frontend/src/lib/types.ts` with Prettier. CI rejects out-of-sync DTOs.
- **Process isolation:** keep `Flight`, `Rocket`, `Motor`, and `Environment`
  runtime instances inside `spawn` workers (`app/simulation/worker.py`). Only
  the host writes SQLite (`app/storage.py`).
- **SI units and explicit frames:** m, kg, s, Pa, K, N, kg·m²; distinguish ASL
  vs AGL and tail-to-nose body coordinates explicitly.
- **Hermetic offline tests:** unit tests must never hit the live network or
  modify user data directories. Validate both valid paths and boundary errors.
- **One path for design changes:** use `edit` or `change` from the workspace, so
  that undo and the edited state stay correct.
- **Honest physics scope:** never tune empirical constants to mimic another
  simulator, and document verified ranges and limitations in
  [docs/AERODYNAMICS.md](docs/AERODYNAMICS.md) and
  [docs/VALIDATION.md](docs/VALIDATION.md).

## 5. Checks required before opening a PR

Run these locally (they mirror [`.github/workflows/ci.yml`](.github/workflows/ci.yml)):

From `backend/`:

```bash
uv run --locked ruff check app scripts tests
uv run --locked ruff format --check app scripts tests
uv run --locked python -m unittest discover -s tests -v
```

If you touched any Pydantic schema in `backend/app/schemas/`:

```bash
uv run --locked python scripts/export_frontend_types.py
```

From the repository root:

```bash
corepack pnpm --dir frontend format:check
corepack pnpm check
corepack pnpm --dir frontend test
corepack pnpm build
corepack pnpm --dir frontend exec node scripts/build-workspace-check.mjs ../dist/workspace-check
```

Remove the temporary `dist/workspace-check` directory after verifying it builds.
If your change affects native packaging, GUI/WebGL startup, or worker/file
portability, also review the native checks in
[docs/CI_RELEASE_GUIDE.md](docs/CI_RELEASE_GUIDE.md).
