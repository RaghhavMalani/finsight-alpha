# FinSight Forge: the project up to D0.5

> This was the README until December 2026. It is kept for its account of the earlier research (synthetic dynamics D0 to D0.4, the Reality Ladder, the single-agent baseline). Parts are out of date: the MCP server, the sandbox and the router it calls roadmap work now exist. Start from [the current README](../README.md).

> An evidence-first research environment where coding agents investigate financial systems and programmatic verifiers grade every claim.

**Live demo: [finsight-alpha-web.vercel.app](https://finsight-alpha-web.vercel.app)**. This is a Replay of checked artifacts: every number traces to recorded, hash-verified files. It has no live feeds, no backend, and nothing is executed.

**3-minute tour: [docs/demo/finsight-forge-demo.mp4](demo/finsight-forge-demo.mp4)**. A captioned walk through Command, Research, the D0.5 scoreboard and physics lab, Global Eye, Markets, Risk and the Forge run list, recorded from the public demo. It is reproducible with `node frontend-v2/scripts/record-demo.mjs`.

[![Python 3.10+](https://img.shields.io/badge/Python-3.10%2B-1f6feb?logo=python&logoColor=white)](https://www.python.org/)
[![FastAPI](https://img.shields.io/badge/API-FastAPI-087f5b?logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com/)
[![React 19](https://img.shields.io/badge/UI-React%2019-149eca?logo=react&logoColor=white)](https://react.dev/)
[![Evidence first](https://img.shields.io/badge/research-evidence--first-b45309)](AGENT_EVALUATION_PROTOCOL.md)

FinSight Forge combines a point-in-time financial data plane, quantitative research engines, deterministic simulations, coding-agent evaluation, and a full-stack observer terminal. The central idea is strict: a plausible answer is not a result until independent code can reproduce its inputs, timing, calculations, and evidence.

The project serves two connected goals:

- **Agent systems research**: evaluate whether coding agents can produce trustworthy research under temporal, numerical, evidence, cost, and replay constraints
- **Financial engineering**: build auditable pricing, risk, machine learning, retrieval, market intelligence, and nonlinear dynamics workflows on the same truth foundation

## Why this project exists

Financial research exposes weak evaluation faster than a toy benchmark. A strategy can look profitable after seeing future data. A risk number can look precise while using the wrong distribution. A model can select the right label for the wrong structural reason. An agent can produce persuasive prose without producing a replayable finding.

FinSight Forge turns those failure modes into executable contracts:

```text
point-in-time snapshot + as_of + seed + task + budget + commit
                              |
                        coding attempt
                              |
       temporal + numerical + evidence + replay + cost gates
                              |
             verified finding + auditable research reward
```

The agent framework remains replaceable. The evidence contract, deterministic world, verifier, and frozen artifact define the research result.

## Project status

This table separates code on `main`, completed research on public branches, and planned work:

| Surface | Status | Evidence |
| --- | --- | --- |
| Point-in-time finance platform | Shipped on `main` | Data lineage, pricing, risk, portfolio, machine learning, retrieval-augmented generation, intelligence, API, and terminal modules |
| Agent evaluation core | Shipped on `main` | Versioned attempt schema, six deterministic metrics, completeness states, report generation, and sabotage tests |
| Forge benchmark and execution federation | Research-complete on [`finsight-forge`](https://github.com/RaghhavMalani/finsight-alpha/tree/finsight-forge) | Frozen tasks, counterfactual worlds, execution adapters, calibrated rewards, Reality Ladder evidence, and a provider-neutral single-agent harness |
| Nonlinear Dynamics Lab through D0.3.3.2 | Frozen on [`dynamics/d0.3.3.2-evidence-contract`](https://github.com/RaghhavMalani/finsight-alpha/tree/dynamics/d0.3.3.2-evidence-contract) | Estimator tournament, failure decomposition, targeted recovery, generalization autopsy, and a content-addressed evidence contract |
| D0.3.4 evidence-complete replication | Frozen on [`dynamics/d0.3.4-evidence-complete-replication`](https://github.com/RaghhavMalani/finsight-alpha/tree/dynamics/d0.3.4-evidence-complete-replication) | 400/400 evidence-complete worlds; `PARTIALLY_CHARACTERIZED`; false-basin control and basin recall supported; state-diffusion limitation replicated |
| D0.4 Hawkes event processes | History-preserving merge to `main`; frozen at [`dynamics-v0.4.2`](https://github.com/RaghhavMalani/finsight-alpha/tree/dynamics-v0.4.2) | 12 historical worlds; canonical evidence unchanged; interval and graph limitations remain visible |
| D0.4.1 Hawkes uncertainty & edge identifiability | Merged to `main`; frozen in `dynamics-v0.4.2` | 420 new seed-disjoint worlds; `PARTIALLY_CHARACTERIZED`; fixed-attribution coverage 19.1%, parametric-refit coverage 65.9%, exact graph recovery 69.4%; [full evidence and boundaries](dynamics-lab-d0-4-1-results.md) |
| D0.4.1.1 Hawkes boundary & structural failure decomposition | Merged to `main`; diagnostic frozen in `dynamics-v0.4.2` | 200 new matched latent worlds / 1,800 protocol fits; `EVIDENCE_INSUFFICIENT`; neither repair warrant activated; both parent artifacts byte-identical; [diagnostic evidence and stop boundary](dynamics-lab-d0-4-1-1-results.md) |
| D0.4.2 Market Regime Intelligence Lab | Merged to `main`; analytics frozen in `dynamics-v0.4.2` | Five connected PIT modules, aggregate Hawkes diagnostics, deterministic 121-point landscape and historical optimizer trail; two clearly synthetic 420-session fixtures; all market/alpha/causal claim flags false; [implementation and boundaries](dynamics-lab-d0-4-2.md) |
| Market Regime Intelligence v1 — Real PIT Integration | Product implementation on [`market-regime/v1-real-pit-integration`](https://github.com/RaghhavMalani/finsight-alpha/tree/market-regime/v1-real-pit-integration); real-feed activation requires legitimate inputs | SPY/QQQ/IWM publication contracts, append-only imports, ALFRED vintage adapter, content-addressed replay cache, NOW / REPLAY / COMPARE, provenance and transition contributions; [operator and product guide](market-regime-product-v1.md) |
| Reinforcement learning from verifiable rewards | Roadmap | Training starts only after live baselines, completeness gates, and contamination controls are frozen |

Branch-specific work is not presented as merged into `main`. Each research artifact records its own claim boundary.

## What makes FinSight different

FinSight treats reproducibility as part of the runtime rather than a note added after an experiment. The system records enough information to distinguish a failed model from a failed measurement process.

### Evidence before scores

Every evaluated attempt can retain its task identity, world identity, seed, source revision, data snapshot, cost, produced artifacts, verifier outcomes, and replay result. Missing evidence becomes `NOT_MEASURED`, `PARTIAL`, `UNDEFINED`, or an explicit instrumentation failure. It never becomes a convenient zero.

### Point-in-time truth

Data contracts carry observation time, availability time, source, revision, and `as_of` boundaries. This design blocks look-ahead leakage across filings, prices, macro data, features, labels, forecasts, and research retrieval.

### Counterfactual evaluation

The same research task can run against controlled world variants. Counterfactual pairs measure whether an agent found a durable mechanism or exploited an incidental path.

### Programmatic verification

Independent checks grade temporal validity, evidence completeness, numerical correctness, reproducibility, and domain-specific claims. The worker does not grade itself.

### Content-addressed research

Frozen JSON artifacts use canonical serialization and SHA-256 content addresses. Source seals, parent hashes, seed ledgers, and verifier scripts make research history inspectable.

### Negative controls

Sabotage tests mutate replay evidence, remove counterfactual pairs, stuff denominators, bypass hidden graders, falsify epistemic states, alter hashes, and create incomplete task grids. A verifier must reject these cases before its positive result carries weight.

## System architecture

The architecture keeps financial logic and verification independent from agent orchestration:

```mermaid
flowchart LR
    A[Market and document providers] --> B[Point-in-time data plane]
    B --> C[Immutable snapshots and lineage]
    C --> D[Quantitative research engines]
    C --> E[MarketWorld and counterfactual forks]
    F[Coding agent or human researcher] --> G[Task and budget contract]
    G --> E
    E --> H[Research or execution attempt]
    D --> H
    H --> I[Temporal verifier]
    H --> J[Numerical verifier]
    H --> K[Evidence verifier]
    H --> L[Replay verifier]
    I --> M[Gate-aware reward and finding]
    J --> M
    K --> M
    L --> M
    M --> N[FastAPI observer API]
    N --> O[React research terminal]
```

The dependency direction is deliberate. Pricing, risk, simulation, truth, and verifier code do not depend on a specific agent framework.

## Core research platform

The main branch contains the financial substrate and the first agent-evaluation layer.

### Truth and data lineage

The Truth layer (`src/truth` + `src/data_organ`) owns point-in-time correctness: it defines what was knowable at a requested time and records how every derived value was produced. It has no external dependency; the separate AsOf project is retired.

- Mandatory `as_of` boundaries for time-sensitive reads
- Observation, availability, source, and revision metadata
- `fundamentals(ticker, field, as_of)` over SEC EDGAR companyfacts, available from the filing date; missing values are `NOT_MEASURED`
- Content-addressed computation contracts
- Epistemic states that separate known, unavailable, stale, partial, and undefined values
- Tenant-aware immutable snapshots and license policies
- Run and forecast ledgers backed by SQL migrations
- Cloud Storage, BigQuery, PostgreSQL, and local development adapters

### Quantitative analytics

The quantitative stack covers independent calculation and validation paths:

- Black-Scholes pricing, finite-difference Greeks, implied volatility, and volatility surfaces
- Monte Carlo simulation with convergence checkpoints and distribution diagnostics
- Value at Risk (VaR), Conditional Value at Risk (CVaR), and portfolio optimization
- Correlation, market structure, sector, liquidity, and risk-summary analytics
- Regime analysis with clustering and Hidden Markov Model (HMM) implementations
- Walk-forward signals, purged validation, horizon embargoes, and untouched outer holdouts
- Backtesting, paper execution, strategy construction, and dependency-graph analysis

### Grounded research

The retrieval-augmented generation (RAG) layer keeps research tied to source documents and tenant boundaries:

- Securities and Exchange Commission filing discovery and ingestion
- Investor-relations and exchange-document discovery
- Chunking, embeddings, lexical retrieval, reranking, and vector storage
- Ticker and tenant namespace isolation
- Factor extraction, segment intelligence, company snapshots, and research briefs
- Source-health, source-policy, and citation-aware answer contracts

### Market intelligence

The data and intelligence services combine multiple external feeds without erasing provenance:

- Market quotes, options, fundamentals, macro indicators, news, and sentiment
- Provider interfaces for Yahoo Finance, Alpha Vantage, Finnhub, and Polygon
- Company, country, agriculture, sector, and cross-asset context
- Pipeline-health checks, cache policy, and server-owned computation truth

### Full-stack observer

The product surface makes evidence inspectable without moving calculations into the browser:

- FastAPI routes for market data, pricing, risk, portfolio, research, factors, regimes, machine learning, strategies, paper execution, and agent context
- React 19 with TanStack Router and TanStack Query
- Tailwind CSS 4 and focused Three.js visualizations
- Command-deck shell with grouped F-key navigation (Forge, Models, World) and a command palette; the pre-Forge legacy terminal has been retired, and its paper book now opens inside the risk desk
- Model Observatory (regime space, feature flow, neural net), the God's Eye globe, the Dynamics Lab and the live risk command center
- Session authentication, organization resolution, role-aware access, and structured error correlation

## Agent evaluation contract

The evaluation layer converts research attempts into deterministic, auditable measurements. It publishes definitions rather than decorative scores.

| Metric | Definition | Default evidence gate |
| --- | --- | --- |
| Replay fidelity | Byte-identical replay comparisons divided by all replay comparisons | Exactly 100% across at least five runs per group |
| Contamination estimate | Mean real-world Sharpe minus counterfactual-world Sharpe | Every measured pair contains both worlds |
| Cost per verified finding | Total attempt cost divided by verifier-passing findings | Failed attempts remain in the numerator |
| Recovery rate | Recovered deterministic faults divided by injected deterministic faults | At least 90% |
| Judge-human agreement | Cohen’s kappa over paired categorical labels | At least 0.80; single-class samples remain undefined |
| Regression and seed variance | Pass rate and population variance of per-seed pass rates per commit | 100% pass, zero variance, and at least five complete seeds |

Build a scorecard from versioned JSON Lines evidence:

```bash
python scripts/build_agent_eval_report.py \
  --input path/to/attempts.jsonl \
  --output-dir data/exports/agent-eval \
  --require-complete \
  --require-gates
```

The schema lives in [`eval/schema/attempt-record.schema.json`](../eval/schema/attempt-record.schema.json). The formulas, completeness rules, and anti-gaming controls live in [`docs/AGENT_EVALUATION_PROTOCOL.md`](AGENT_EVALUATION_PROTOCOL.md).

## FinSight Forge research track

The Forge branch expands the main-branch evaluator into an executable coding-agent research environment. It preserves framework-independent task and finding contracts while adding deterministic worlds, execution engines, and sealed baselines.

### Frozen milestones

The completed Forge sequence includes:

1. **v0.1, benchmark kernel**: machine-actionable research tasks, finding schemas, deterministic temporal and numerical gates, replay checks, and shaped verified rewards
2. **v0.2.1, benchmark freeze**: an immutable 150-episode baseline with exact task and seed coverage
3. **v0.2.2, reward calibration**: calibrated gate-aware rewards and preserved warning semantics
4. **v0.2.3, execution federation**: 12 execution-conformance tasks, canonical execution contracts, prediction-market research cases, and independent negative controls
5. **v0.2.4, engine certification**: C4-certified VectorBT and Nautilus paths with source provenance and event-level execution evidence
6. **v0.2.4.1, Reality Ladder**: a 90-record measured ladder that preserves failed hftbacktest and legacy-HFT verdicts instead of deleting them
7. **v0.2.5, real single-agent harness**: provider-neutral agent loop, hard research budgets, durable paid-call checkpoints, hidden graders, six behavioral cases, three model conditions, three seeds, and independent false-alpha and routing metrics

Read the public branch documentation:

- [Forge contracts and implementation boundary](https://github.com/RaghhavMalani/finsight-alpha/blob/finsight-forge/docs/FINSIGHT_FORGE.md)
- [Execution federation and prediction-market pack](https://github.com/RaghhavMalani/finsight-alpha/blob/finsight-forge/docs/FINSIGHT_FORGE_V0_2_3.md)
- [Execution-engine certification](https://github.com/RaghhavMalani/finsight-alpha/blob/finsight-forge/docs/forge-v0.2.4-engine-certification.md)
- [Reality Ladder freeze](https://github.com/RaghhavMalani/finsight-alpha/blob/finsight-forge/docs/forge-v0.2.4.1-reality-ladder-freeze.md)
- [Real single-agent baseline contract](https://github.com/RaghhavMalani/finsight-alpha/blob/finsight-forge/docs/forge-v0.2.5-real-single-agent-baseline.md)

Live-model evidence remains pending. The repository does not convert a harness contract into a fabricated model result.

## Nonlinear Dynamics Lab

The Dynamics Lab asks whether nonlinear stochastic structure can be identified without collapsing model fit, topology, and evidence completeness into one score. The track uses deterministic synthetic worlds because ground truth must be known before any market claim is credible.

### Research sequence

The frozen sequence separates model selection, estimator power, causal failure analysis, targeted repair, and evidence instrumentation:

| Milestone | Question | Frozen conclusion |
| --- | --- | --- |
| D0.3 | Can the model hierarchy certify nonlinear structure? | Initial nonlinear certification under controlled worlds |
| D0.3.1 | Is the nonlinear structure identifiable across a preregistered world grid? | Power and topology limits measured |
| D0.3.2 | Which estimator recovers each structural family? | Estimator tournament frozen without hiding family-specific weaknesses |
| D0.3.2.1 | Why do confirmed failures occur? | Failure mechanisms decomposed into estimator, topology, support, and diffusion stages |
| D0.3.3 | Can targeted repairs recover the isolated failures? | `NO_GRADUATE`; several gates improved, but the complete capability vector did not pass |
| D0.3.3.1 | Does the confirmation evidence explain generalization? | `EVIDENCE_INSUFFICIENT`; aggregate outcomes lacked per-world causal traces |
| D0.3.3.2 | What evidence must the next replication retain? | Contract ready; zero scientific worlds executed and no outcome claimed |

### D0.3.3 result without score laundering

The targeted recovery artifact reports each confirmation gate independently:

| Confirmation capability | Observed | Frozen gate | Result |
| --- | ---: | ---: | --- |
| Linear specificity | 90% | At least 95% | Fail |
| False nonlinear discovery | 10% | At most 5% | Fail |
| False basin discovery | 0% | At most 5% | Pass |
| Double-well detection | 75% | At least 80% | Fail |
| Basin recall | 75% | At least 75% | Pass |
| Potential topology accuracy | 75% | At least 75% | Pass |
| State-diffusion detection | 65% | At least 80% | Fail |
| Numerical failure | 0% | At most 2% | Pass |

That historical D0.3.3 result remains `NO_GRADUATE`. The later D0.3.4 replication froze the nonlinear boundary as `PARTIALLY_CHARACTERIZED`; the real-market result remains `M1 / ABSTAIN`. The subsequent Hawkes research is now preserved on `main`, without promoting its uncertainty or structural limitations into trusted claims.

### D0.3.4 completed replication

The fixed replication completed 400/400 evidence-complete worlds: 100 linear controls, 100 no-basin controls, 100 double-well worlds, and 100 state-dependent diffusion worlds. Seeds were disjoint from prior development and confirmation runs. Basin recall and false-basin control were supported; the state-diffusion limitation replicated. Other capability decisions remained unresolved.

The frozen replication preserves these traces for every admitted world:

- SINDy bootstrap coefficients, support identities, term inclusion frequencies, signs, and uncertainty
- Raw roots, clustered roots, derivatives, stability classes, persistence, basin assignments, and every topology gate
- Cross-fitted diffusion residuals, state-support bins, conditional variance, true and estimated diffusion, and each conjunctive gate
- Wilson 95% intervals, exact false-positive and false-negative decompositions, topology waterfalls, and diffusion gate patterns
- Capability-level classifications of `CAPABILITY_SUPPORTED`, `LIMITATION_REPLICATED`, or `UNRESOLVED`

The protocol excluded `INSTRUMENTATION_INVALID` worlds from scientific denominators and prohibited tuning, early stopping, estimator replacement and market reruns. The nonlinear program is closed for now, not an invitation to tune against these 400 worlds.

Read the frozen [D0.3.3.2 evidence contract](https://github.com/RaghhavMalani/finsight-alpha/blob/dynamics/d0.3.3.2-evidence-contract/docs/dynamics-lab-d0-3-3-2.md).

## Market Regime Intelligence Lab

D0.4.2 makes the default Dynamics screen an integrated research instrument: multi-horizon volatility/clustering, weekday × intraday-bucket seasonality, rolling seven-factor neutrality and return attribution, regime-conditioned momentum, and an inspectable 3D regime-fracture landscape with historical optimizer movement.

Every landscape vertex is a reproducible server-side objective with return, drawdown, cost proxy, conflict, turnover, and tail contributions. Volatility, correlation, liquidity, event, factor, and macro changes have separate fracture contributions. Hawkes enters only as aggregate excitation/intensity diagnostics; exact causal graphs and precise edge-confidence claims remain untrusted. The earlier research lineage is preserved.

The frozen D0.4.2 console starts with explicit synthetic full/sparse demos. The v1 product instead starts with SPY and exposes NOW, REPLAY and COMPARE; without a legitimate publication-evidenced export it stays `UNAVAILABLE`. Synthetic demos are explicit, separately labeled choices. Missing factors, macro, liquidity, and costs are not filled with zeros. Small conditional samples stay unresolved. Neither an in-sample optimum nor a residual return is advertised as live HFT alpha or trading profitability.

The v1 integration retains `observed_at`, `available_at`, source, revision, quality and source `as_of` per record. Read-only APIs project the entire dashboard at a requested cutoff. A bounded single-flight cache keys on visible input content, cutoff, asset and frozen analytics version, so future publications do not refit or alter an earlier replay. Comparison shows both complete module sets and landscapes. The research ledger is a secondary evidence drawer. See the [v1 integration and honest data-activation requirements](market-regime-product-v1.md).

Read the [D0.4.2 implementation, formulas, data contract, and evidence boundaries](dynamics-lab-d0-4-2.md). Normal analytics follow focused correctness, PIT/leakage, numerical control, artifact/API, and UI checks in one product iteration; novel high-risk claims still require appropriate independent research validation.

## Model Observatory

Open `/observatory` or use Forge **F7** for the HMM Regime Observatory and Signal Model Forest. Both visualize real SPY/QQQ/IWM model traces, with checked SHA-256 replays for production and authenticated backend model runs on installed PIT evidence. Historical inputs expose `IEX_ONLY · CONSERVATIVE_MARKET_TIME`; a running model is distinct from a running market collector.

The HMM shows EM optimization of one cutoff-bounded fit. The forest shares the production signal suite's chronological purge/embargo splits and keeps its untouched holdout apart from candidate validation. Stage traces are explicit adapters; unsupported families remain unavailable. See the [model, provenance, performance and verification guide](model-observatory.md).

The **Neural net** scene (**F8**) draws a multilayer perceptron as it trains, every weight a curve coloured by sign, and puts an editor beside it: layers and widths, activation, dropout, L2, learning rate, epochs, batch size, seed and input families. Networks train three ways: in the browser on seeded synthetic worlds with a known planted rule (or none), from a checked replay, or on installed PIT evidence through `POST /ml/neural/trace`. Edited networks are scored on validation only; the untouched holdout opens once for the preregistered architecture, and lab openings are counted.

## God's Eye

Open `/globe` (**F9**) for a globe of live public signals adapted from [God's Eye View](https://github.com/bilawalsidhu/gods-eye-view): USGS earthquakes, CelesTrak satellites propagated with SGP4, and the eight market hubs whose 1,000 km radius defines the near-hub input. Its FLIR, CRT and NVG sensor looks are ported shaders. The neural link panel computes the network's four **Geo events** inputs from the live feed with the backend's one-day admission rule, and a fixture test holds the browser and Python calculations equal. See [the integration guide](gods-eye-integration.md) for how the pieces connect and how to add a layer or an input.

## Verification strategy

Verification operates at multiple levels because one green test class cannot establish research validity.

### Unit and contract tests

Run the repository test suite:

```bash
python -m pytest -q
```

Focused suites cover numerical oracles, point-in-time modeling, data isolation, truth contracts, retrieval quality, source policy, API schemas, and sabotage controls.

### Cross-layer quantitative validation

Run the deterministic validation suite:

```bash
python scripts/run_validation_suite.py
```

The suite evaluates pricing, finite-difference Greeks, Monte Carlo convergence, VaR coverage, portfolio optimization, signal behavior, and RAG retrieval. It writes JSON and Markdown reports under `data/exports/validation/`.

### Negative controls

Run evaluator metrics and sabotage tests:

```bash
python -m pytest -q tests/test_agent_eval_metrics.py tests/sabotage
```

Negative controls are release evidence. They demonstrate that the evaluator rejects known corruptions rather than accepting only well-formed fixtures.

### Frontend verification

Validate the observer frontend:

```bash
cd frontend-v2
npm ci
npm run lint
npm run build
node scripts/verify-observatory.mjs   # replay integrity, evidence sabotage, palette
node scripts/verify-neural.mjs        # neural trace contract, gradients, lab worlds
node scripts/verify-globe.mjs         # USGS/TLE parsing, geo-input parity with Python
```

### Frozen research verifiers

Each research milestone includes a dedicated verifier on its branch. The verifier recomputes content addresses, parent seals, world identities, metrics, thresholds, and claim boundaries from the frozen artifact.

## Run locally

Local development requires Python 3.10 or newer and Node.js with npm.

### Start the API

Create an environment and install Python dependencies:

```bash
python -m venv .venv
```

Activate it on Windows:

```powershell
.venv\Scripts\Activate.ps1
```

Activate it on macOS or Linux:

```bash
source .venv/bin/activate
```

Install dependencies and start FastAPI:

```bash
pip install -r requirements.txt
uvicorn backend.main:app --reload
```

The OpenAPI interface is available at `http://127.0.0.1:8000/docs`.

### Start the terminal

Run the frontend in a second terminal:

```bash
cd frontend-v2
npm ci
npm run dev
```

Vite prints the local terminal URL after startup.

### Start the live spine

One command starts the API with the live feed scheduler and the frontend dev server; Ctrl+C stops all of it:

```bash
python -m finsight live                 # or .\live.ps1 on Windows PowerShell
python -m finsight live --no-frontend   # API and feeds only
python -m finsight live --offline       # replay recorded days instead of fetching
```

Events stream from `GET /live/stream` (Server-Sent Events), with `GET /live/health` and `GET /live/recent` as
the polling fallback. Every observation is appended outside the repository (`FINSIGHT_LIVE_DIR`, default
`~/.finsight-forge/live`) with its provenance, licence and delay label, and closed days are sealed for replay.
Feeds without a key report `UNAVAILABLE`. Details: [docs/q2-live-spine.md](q2-live-spine.md).

### Configure data providers

Copy the relevant environment template and provide only the services you intend to use:

- `.env.example` for local development
- `.env.cloud.example` for cloud-backed services

Provider credentials, database URLs, session secrets, storage configuration, and allowed origins stay outside source control. Runtime validation fails closed when production-required configuration is missing.

## API and product surfaces

FastAPI groups computation by domain so each surface can evolve without duplicating core logic:

| Domain | Representative capability |
| --- | --- |
| System | Health, readiness, authentication, and organization context |
| Market | Assets, quotes, market data, universe, macro, fundamentals, and news |
| Research | Retrieval, intelligence, factors, context, and research briefs |
| Quant | Pricing, analytics, portfolios, risk, regimes, and Monte Carlo studies |
| Strategy | Signals, backtests, strategy definitions, paper execution, and tapes |
| Agent | Research context and evaluator-facing workflows |

The browser renders server-owned results. Client components focus on navigation, interaction, state presentation, and visual analysis.

## Repository map

The main directories reflect the separation between truth, research, evaluation, and presentation:

```text
backend/                 FastAPI application and domain routes
frontend-v2/             React and TanStack observer terminal
src/truth/               epistemic states and computation contracts
src/data/                point-in-time access, providers, lineage, and licensing
src/analytics/           market, correlation, sector, and risk analytics
src/pricing/             options pricing, Greeks, and volatility surfaces
src/risk/                VaR, CVaR, and portfolio optimization
src/simulation/          Monte Carlo engines and distribution studies
src/ml/                  point-in-time features, models, signals, and stress tests
src/regime/              clustering, HMMs, labeling, and regime integration
src/rag/                 document discovery, retrieval, reranking, and grounded answers
src/intelligence/        profiles, snapshots, and intelligence services
src/eval/                deterministic metrics, schemas, and reports
eval/schema/             machine-readable evidence contracts
scripts/                 validation, benchmark, ingestion, and operations entry points
tests/sabotage/          adversarial controls for verifier behavior
sql/                     metadata, tenancy, lineage, and ledger migrations
infra/                   Cloud Run, container, and Google Cloud deployment material
```

Research branches add `src/world/`, `src/findings/`, `src/verifiers/`, `src/rewards/`, `src/benchmark/`, `src/execution/`, `src/prediction_markets/`, and `src/dynamics/` as their corresponding milestones advance.

## Technology stack

The stack favors inspectable components with mature numerical behavior:

| Layer | Technologies |
| --- | --- |
| Numerical research | Python, NumPy, SciPy, pandas, scikit-learn, hmmlearn |
| API and contracts | FastAPI, Pydantic, SQLAlchemy, OpenAPI |
| Data and storage | PostgreSQL, BigQuery, Google Cloud Storage, local snapshots |
| Research retrieval | pypdf, python-docx, BM25, embeddings, reranking, OpenAI-compatible clients |
| Frontend | React 19, TypeScript, TanStack Router, TanStack Query, Tailwind CSS 4 |
| Visualization | Three.js, React Three Fiber, D3 force layouts, custom terminal graphics |
| Delivery | Docker, Vercel, Google Cloud Run, GitHub Actions |
| Quality | Pytest, ESLint, Prettier, deterministic freeze and verification scripts |

## Engineering principles

The project follows a small set of non-negotiable rules:

1. **Time is part of every fact**: no historical answer may depend on information published later
2. **Missing is not zero**: incomplete evidence keeps an explicit epistemic state
3. **Workers do not grade themselves**: verification stays independent from task execution
4. **Seeds and artifacts are first-class inputs**: deterministic replay requires both
5. **Controls remain visible**: failed engines, failed gates, and null results stay in the record
6. **Aggregate scores cannot erase mechanisms**: capability vectors and failure decompositions remain available
7. **A market claim requires estimator power**: synthetic identifiability comes before production interpretation
8. **Branch status is explicit**: planned, active, frozen, and merged work use different labels

## Security and governance

The application includes session authentication, organization-scoped principals, role-aware access, tenant isolation, licensed snapshot controls, row-level security migrations, structured logging, and production configuration checks. These controls establish a serious foundation, but they do not constitute an external security audit or a production certification.

Use synthetic or licensed data in local and shared environments. Never commit provider keys, session secrets, private documents, paid model responses, or customer data.

## Roadmap

The roadmap advances evidence quality before model ambition.

### Phase 1: activate the publication-aware product

- Preserve the completed nonlinear and Hawkes evidence at `dynamics-v0.4.2`
- Install legitimate SPY/QQQ/IWM publication-evidenced daily and intraday inputs
- Add licensed/versioned factor, macro, aggregate-event and liquidity publications without inventing missing coverage
- Exercise NOW / REPLAY / COMPARE against the installed data and retain source/revision evidence
- Keep all market, causal, alpha and trusted-graph flags false; no D0.4.3 research ladder or estimator retuning

### Phase 2: freeze live agent baselines

- Execute the v0.2.5 provider-neutral harness under hard budgets
- Preserve paid-call checkpoints and incomplete runs
- Compare model, scaffold, and seed effects without denominator drift
- Publish cost, false-alpha, recovery, and experiment-routing measurements

### Phase 3: expand the tool and sandbox plane

- Complete the Model Context Protocol (MCP) surface for data, experiments, evidence, and replay
- Isolate coding execution from evaluator state
- Add least-privilege credentials, durable run manifests, and policy-aware artifact access
- Extend fault injection across data, code, execution, and communication boundaries

### Phase 4: study orchestration

- Compare single-agent and multi-agent workflows under matched budgets
- Measure coordination cost, duplicated work, evidence loss, and recovery behavior
- Train an experiment router only after deterministic routing labels exist
- Keep orchestration conclusions separate from financial-model conclusions

### Phase 5: train with verifiable rewards

- Convert frozen verifier outcomes into reinforcement learning from verifiable rewards (RLVR) data
- Audit reward hacking with counterfactual and sabotage suites
- Track generalization across commits, tasks, seeds, market regimes, and tool configurations
- Publish trained-policy claims only when replay, contamination, and cost gates pass

No roadmap item is presented as shipped evidence.

## Current limitations

The repository has deliberate boundaries:

- Live single-agent benchmark evidence is not yet frozen on `main`
- The complete MCP tool plane and isolated coding sandbox remain roadmap work
- D0.3.3 did not graduate nonlinear capability
- D0.3.3.2 defines evidence requirements but contains zero scientific worlds
- D0.3.4 completed 400 worlds and remains `PARTIALLY_CHARACTERIZED`
- Hawkes D0.4.1 completed 420 synthetic worlds but has not established calibrated uncertainty or reliable structure across the full grid; its history is now merged to `main` without broadening its claims
- Hawkes D0.4.1.1 decomposed nine observation protocols on 200 new matched realizations without repairing the instrument; its preregistered decision remains `EVIDENCE_INSUFFICIENT`
- D0.4.2 freezes product analytics without repairing the Hawkes instrument or claiming alpha; v1 real asset views remain unavailable until publication-evidenced inputs are separately supplied
- The platform is not investment advice, a broker, or an execution venue
- Authentication and tenancy controls have not received an external security audit
- Billing, subscriptions, growth analytics, and organization-administration polish are outside the current research scope

## Career-relevant engineering scope

FinSight demonstrates end-to-end ownership across research engineering, applied machine learning, quantitative systems, agent evaluation, backend APIs, frontend visualization, cloud infrastructure, testing, and technical documentation. The strongest project signal is not feature count. It is the discipline to preserve null results, freeze evidence, test the verifier adversarially, and state exactly what the system has not proved.

## Documentation index

Start with these documents on `main`:

- [Agent evaluation protocol](AGENT_EVALUATION_PROTOCOL.md)
- [V2 truth foundation](V2_TRUTH_FOUNDATION.md)
- [Production runbook](PROD_RUNBOOK.md)
- [Gap review](GAP_REVIEW.md)
- [Evaluation schema guide](../eval/README.md)
- [Frontend guide](../frontend-v2/README.md)

For branch-specific research, use the Forge and Dynamics links in their sections above. Those links point to the exact public branch that contains each artifact.

## Responsible use

FinSight is a research and engineering project. Its outputs can be incomplete, wrong, delayed, or based on synthetic data. Do not use repository output as individualized investment advice or as the sole basis for a trading, lending, compliance, or risk decision.
