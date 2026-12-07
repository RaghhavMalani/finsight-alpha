# U6 stage 3: F5 Theory Tournament scoreboard and physics lab

The F5 workspace (`/dynamics`) gets a new milestone, **D0.5**. It covers the frozen `dynamics-d0.5` tournament (#54, #55) and five views of the fitted dynamics.

The invariants are the repo's own:
- The UI states only what the evidence states.
- Every visual channel encodes a real quantity.
- Anything the evidence does not support reads **UNAVAILABLE** or **not estimated**. It is never drawn as if it were.

## Data path

`scripts/export_dynamics_d05_view.py` is the only bridge from the evidence to the UI. It writes `frontend-v2/src/dynamics05/data/d05-view.<sha16>.json`.

- **Inputs:**
  - the frozen `eval/dynamics_d05/**`, first checked with `scripts/verify_dynamics_d0_5.py` (anchored);
  - for the realized-volatility path only, the licensed published inputs. These are read through `src.dynamics_d05.data.load_published` and gated by `src.data.license_policy.derived_publication_license`, which must return ACTIVE with `publish_derived`.
- **What it publishes:** derived quantities only. It publishes no raw returns and nothing from the local-only scope.
- **Self-description:** the export records the freeze sha256, the source file hashes, the licence attribution and its own sha256.
- **Import rule:** the UI imports the export with `?url`, as the Global Eye projection does (#41). Nothing is added under `frontend-v2/public`, `public/artifacts` or the replay manifest.
- **Determinism:** the export is deterministic, and a test re-runs it and compares bytes.

## Views and what each may claim

| View | Computed from | Honest limits shown in the UI |
|---|---|---|
| **Scoreboard** | holdout files, `holdout-report.json`, development files | **EXPLORATORY** banner (deviation 2). For each series: QLIKE, MCS membership at block 60, SPA p, Holm p and label. Bootstrap-block sensitivity. Calibration and stability. The local-only replication shows agree/disagree only. |
| **Read before the verdicts** (every view, above the tabs) | `near_threshold` in the export: α, the Holm SPA p, the Holm multiplier (m − rank), the Monte Carlo SE √(p(1−p)/reps) × multiplier, the raw draw count and the cut; plus the local-only AGREE/DISAGREE labels | US `BEATS_PERSISTENCE` is flagged **NEAR THRESHOLD**: Holm SPA p 0.0498 against α 0.05, a margin of 0.0002 against a Monte Carlo SE of 0.0031 (249 of 10,000 draws against a cut at 250). The US replication **DISAGREE** is shown in the same strip. The rule (\|α − p\| ≤ 2 SE) is a display note only; no label is reclassified. |
| **3D phase space** | Delay embedding (log RV₂₀ at t, t−20, t−40) of the realized-volatility target, computed by the sealed target code from the licensed series. Points are coloured development or holdout by the frozen plan; the purge/embargo gap between the two is in neither class and is not drawn. | It is a picture of the data, not of a model. Holdout points are public history. Points are thinned to every 5th origin, and the export states that. |
| **Potential landscape** | The fitted drift of the OU finalist (on x = ln of annualized trailing 20-session variance), the SINDy finalist (its 20-step map's increment, standardised) and the Heston finalist (CIR mean drift on the EWMA(0.94) variance proxy; κ per year, θ annualized variance). U(x) = −∫ drift. | The landscape is drawn only inside each model's fitted support (SINDy `zmin`..`zmax`; elsewhere, the observed range). The potential is defined only up to a constant. India's SINDy is linear AR(1), so its potential is a parabola and the view says so. |
| **Fokker–Planck density** | The analytic OU transition density N(μ + (x₀−μ)e^{−θt}, σ²(1−e^{−2θt})/2θ) for the fitted OU finalist. It is animated over t = 0…60 sessions from x₀ at the 10th, 50th and 90th percentiles of ln v over every admissible origin of the sealed sample. | The density belongs to the model, not to the market. The real holdout realisations are overlaid as an unconditional histogram, so a miscalibrated fit shows visibly. Under reduced motion the animation is replaced by a step slider. |
| **Hawkes excitation** | The fitted univariate Hawkes finalist for each series: μ, α, β, branching ratio n. The kernel φ(t) = α e^{−βt}; the expected cascade size 1/(1−n); the expected offspring per generation nᵏ. | Each series is a separate univariate fit. **No cross-series contagion is estimated.** The network has self-loops only, and the cross edges read "not estimated". β sits at the estimator's lower bound, exp(−2.3), on both series, so the decay is **not identified**, and that is shown on the kernel. n, 1/(1−n) and nᵏ are computed at that bound-constrained β and inherit the caveat. |
| **Regime-instability (bifurcation) view** | The SINDy finalist's map z′ = Σ cₖzᵏ (US: c₀ + c₁z + c₂z²; India: thresholded to c₁z), its fixed points and their stability \|f′(z*)\| < 1, swept over the persistence coefficient across c₁ ± 1.96·SE, where SE is the registered `persistence_se_hac` (the HAC SE of the OLS slope of z₊₂₀ on [1, z], a linear-term reference, not the SE of c₁ inside the polynomial). | The sweep is a counterfactual around the fitted point, and only the fitted point is estimated. It is plotted only inside the fitted support. India's linear map has one fixed point, and the view says no bifurcation is possible. |

There is no claim of predictive validity or economic utility. All claim flags stay false and are shown as such.

## Performance and access

- **Lazy loading:** three.js and react-three are lazy-loaded, only when the 3D phase-space view mounts (the landscape is drawn as 2D SVG). The `/dynamics` initial JS must stay **≤ 260 KB** (gzip). A new verifier measures this in CI.
- **Accessibility:**
  - Every view has a data-table alternative.
  - Keyboard: the view tabs work as tabs, and each slider has a label.
  - Reduced motion is respected.
  - No horizontal scroll at 390 px, and text is at least 11 px.

## Verification

`frontend-v2/scripts/verify-dynamics05.mjs` runs in the browser CI shard. It:
- reads the export itself and recomputes, then compares with what the page renders:
  - each scoreboard number and label;
  - the OU density mean and variance at the t values shown;
  - the expected cascade size;
  - the fixed points and their stability;
- checks the EXPLORATORY banner, the "not estimated" cross edges and the "not identified" decay;
- checks the initial-JS budget and that three.js is absent from the initial chunks;
- runs sabotage: a re-hashed export with one tampered value must fail.

`verify-num` covers the new numbers through `<Num>` replay origins.

## Implementation notes

What was built, and where this spec was corrected against the frozen code and data. The corrections are already made in the text above.

**Fact corrections**

1. **OU state (landscape, Fokker–Planck).** The OU finalist `ou[transform=log]` models x = ln v, where v is the annualized trailing 20-session *variance* (decimal²). It is log variance, not log volatility. θ is per session (persistence e^{−20θ}) and σ is per √session. The phase-space axes are a different quantity, ln RV₂₀ = ln v / 2 (log volatility). The export states both units.
2. **Heston.** The fit's state is the EWMA(0.94) annualized-variance proxy. κ is per year (τ = 20/252), θ is an annualized variance, and ξ is not estimated (`contenders.py`). Only the CIR mean drift κ(θ − v) is drawn, with U(v) = κ(v − θ)²/2 per year.
3. **SINDy SE (regime sweep).** The registered `persistence_se_hac` is the Newey–West (20-lag) SE of the OLS slope of z₊₂₀ on [1, z]. It is not the SE of c₁ inside the selected polynomial. The sweep uses it as stated, and the view prints this basis.
4. **SINDy maps.** The US finalist is `sindy[degree=2,threshold=0.05]`, c = (−0.07525, 0.6209, 0.07148).
   - It has a stable fixed point at z* ≈ −0.1916 (|p′| ≈ 0.593, inside the support).
   - Its second real root, z ≈ 5.496, is unstable (p′ ≈ 1.41) and lies outside the fitted support and beyond the [zmin − 0.5, zmax + 0.5] output clip. It is therefore not a fixed point of the fitted, clipped map. It is listed in the fixed-point table with that statement and is not drawn.
   - Across c₁ ∈ [0.5498, 0.6919] the in-support picture does not change, so there is no bifurcation in the interval.

   The India finalist is `sindy[degree=3,threshold=0.05]`, thresholded to c = (0, 0.6409, 0, 0). That is linear AR(1), with one fixed point at z = 0, so no bifurcation is possible.
5. **Hawkes.** Time is in sessions. β = exp(−2.3) = 0.10026 on both series, the lower bound of the frozen estimator's log-β box (`src/dynamics/hawkes_identifiability.py`). n = α/β, the cascade 1/(1 − n), nᵏ and the stationary rate μ/(1 − n) are all computed at that bound-constrained β, and the view says they inherit the non-identification.
6. **Phase space.** `make_plan`'s purge/embargo gap (25 origins per series) belongs to neither class and is not drawn. Thinning takes every 5th admissible origin, indexed from the first admissible origin.
7. **Fokker–Planck.** The x₀ values are the 10th/50th/90th percentiles of ln v over every admissible origin of the sealed sample. The holdout histogram holds the realised ln y_t (forward 20-session variance) at the 504 stage-2 holdout origins. It is unconditional, so it is compared with the curves but is not conditioned on any x₀. At t = 0 each density is a point mass: no curve is drawn, and the view says so.
8. **Lazy loading.** The landscape is 2D SVG, so three.js loads only with the 3D phase-space view.

**Initial-JS budget**

Method: the sum of the gzip -9 sizes of every unique same-origin JS body fetched on first load. This is the method `verify-terminal-browser.mjs` uses, but it counts all JS, including the generated metadata modules. The budget is read as 260,000 bytes, the stricter reading of "KB".

- Before this change, `/dynamics` was already **270,641 B (264.3 KiB, 43 files)**, over budget, because `DynamicsNavigator.tsx` imported every lineage milestone component eagerly.
- The navigator now lazy-loads those ten components (DynamicsLab, FailureMicroscope, EventDynamicsWorkbench, EventIdentifiabilityObservatory, GeneralizationAutopsy, NonlinearWorkbench, PowerObservatory, RepairMicroscope, ReplicationConsole, TournamentObservatory) behind one Suspense boundary.
- Measured on the production preview (`VITE_ENABLE_LOCAL_LIVE=true`, as in CI):
  - `/dynamics`: about **235.3 KB (229.8 KiB, 44 files)**;
  - the D0.5 deep link: about **249.5 KB (243.7 KiB, 45 files)**.
- three.js is absent from both. Opening the phase view loads it in its own chunk; the verifier checks this as a positive control.
- `verify-terminal-browser.mjs`'s full matrix (not run in CI) also lists `/dynamics` at ≤ 224 KiB, by its own method, which excludes generated metadata. That assertion was not re-run here.

**Data path and publication**

- `scripts/export_dynamics_d05_view.py` runs the anchored `verify_dynamics_d0_5` logic first and refuses on any failure. It checks every source file against its freeze hash.
- It checks `derived_publication_license(dataset_key, …)` = ACTIVE with `publish_derived` before it calls `load_published`.
- It cross-checks that `make_plan` matches the registered fit window and holdout, and that the recomputed SINDy m/s match the registration.
- It publishes derived quantities only, rounded to 10 significant digits (phase coordinates to 6). No raw returns are published, and nothing comes from the local-only scope.
- The local-only AGREE/DISAGREE labels (US DISAGREE, India AGREE) are read from the frozen `docs/dynamics-d0-5-results.md`, which the freeze hashes.
- The export lives at `frontend-v2/src/dynamics05/data/d05-view.<sha16>.json`. It is pinned by the generated `d05-pin.generated.ts` (`?url` import, SHA-256 checked on load). It is marked `-text` in `.gitattributes` and is excluded from Prettier.
- `tests/test_dynamics_d05_view_export.py` runs hash, recomputation and honesty checks everywhere. Its byte-determinism test is skipped where the licensed inputs are absent (CI).

**UI and verification**

- **Scoreboard.** The scoreboard is itself tabular, so its tables are its data-table alternative. Each other view has an opened-on-demand data table.
- **Status.** The status banner is EXPLORATORY (deviation 2). All four claim flags are shown as false.
- **`verify-dynamics05.mjs`.** It recomputes from the export's raw parameters:
  - Holm adjustments and MCS membership;
  - Hawkes n, cascade, rate, half-life, kernel and nᵏ;
  - OU moments and densities;
  - potentials;
  - fixed points and stability, and the sweep statement;
  - the embedding's lag structure.

  It then compares every rendered value inside the D0.5 root with the pinned export (6,810 values at 1440 and 390 px). It recomputes the near-threshold block from the raw SPA p, α, reps and Holm rank, checks that the strip sits above the view tabs on every view, and a static sabotage that hides the note (`near` = false) must fail.
- **Sabotage.** A re-hashed export, re-pinned into the served chunk, with a tampered cascade size or QLIKE must fail. The same bytes without the re-pin must render UNAVAILABLE.
- **`verify-num`.** `/dynamics` stays report-only because of the sealed `FactorRegimeEvidence.tsx`. Each D0.5 view is scanned inside `[data-d05-root]` and enforced, and its pointers must resolve in the pinned export.
