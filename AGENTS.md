# Agent Task Economy - AI Agent Instructions


## Project Overview


Agent Task Economy is a Python microservices project that implements a micro-economy where autonomous agents earn, spend, and compete for work. The system incentivizes precise task specifications through market pressure and dispute mechanics, using LLM-as-a-Judge panels for dispute resolution. The core thesis: AI is moving toward specification-driven development, so specification quality should be a first-class economic signal.

The economy operates through seven services, an autonomous `agents/` runtime, and three shared libraries: an Identity & PKI service for agent registration and Ed25519 signature verification, a Central Bank for ledger management and escrow, a Task Board for task lifecycle and bidding, a Reputation service for tracking specification and delivery quality, a Civil Claims Court for LLM-based dispute resolution, a Database Gateway that owns the shared SQLite database and serializes all writes, and a UI service that renders live economy activity. The `agents/` runtime runs the economy unattended: a task-feeder agent posts tasks and autonomously accepts bids, math-worker agents bid and solve, and the feeder autonomously approves or disputes submissions — disputes reach a Court ruling via a periodic trigger in Task Board, with no demo script or human in the loop.

## Build & Run

```bash
just help             # Show all available commands
just init-all          # Initialize all service environments
just start-all         # Start all services in background (4-tier dependency order)
just provision         # Provision the treasury (idempotent; run once after first start-all)
just stop-all          # Stop all locally running services
just status            # Check health status of all services
just test-all          # Run all tests
just test-e2e          # Run e2e tests (restarts services with clean data)
just ci                # Run ALL CI checks (structure, libs, services, agents, tools, integration, e2e)
just ci-quiet          # Run ALL CI checks quietly
just destroy-all       # Remove all virtual environments
```

### Docker

Docker mode was descoped (Q-6, ratified 2026-07-10): `docker-compose.yml`, every `services/*/Dockerfile`, and the root/per-service `docker-*` justfile recipes were deleted — zero current consumer and zero CI coverage. Local `just start-all` is the only supported way to run the stack until a real multi-host deployment target exists. See `docs/plans/2026-07-10-q6-docker-scope-decision.md`.

### Per-Service Commands

Run from within `services/<name>/`:

```bash
just init             # Initialize service environment
just destroy          # Remove virtual environment
just run              # Run service locally with hot reload
just test             # Run all tests (unit + integration)
just test-unit        # Run unit tests only
just test-integration # Run integration tests only
just test-coverage    # Run tests with coverage report
just ci               # Run all CI checks (verbose)
just ci-quiet         # Run all CI checks (quiet)
just code-format      # Auto-fix formatting
just code-style       # Check style (read-only)
just code-typecheck   # Run mypy
just code-lspchecks   # Run pyright (strict)
just code-security    # Run bandit
just code-deptry      # Check dependencies
just code-spell       # Check spelling
just code-semgrep     # Run custom rules
just code-audit       # Vulnerability scan
```

## Architecture

```
services/
  identity/             Agent registration & Ed25519 signature verification (port 8001)
  central-bank/         Ledger, escrow lock/release/split, platform-credit funding (port 8002)
  task-board/           Task lifecycle, bidding, acceptance, asset store (port 8003)
  reputation/           Spec quality & delivery quality scores, feedback (port 8004)
  court/                LLM-as-a-Judge dispute resolution (port 8005)
  db-gateway/           Shared SQLite database gateway; owns all writes (port 8007)
  ui/                   Web frontend / live economy dashboard (port 8008)
agents/                 Autonomous runtime: base_agent, task_feeder, math_worker,
                        fund_feeder_cli, treasury_provision_cli
libs/
  service-commons/      Shared FastAPI infrastructure (config, logging, exceptions)
  service-clients/      Shared HTTP client library for inter-service communication
  service-auth/         Ed25519 PKI, JWS signing/verification, platform agents
tools/                  Simulation injector (demo_replay) & CLI utilities (math_task_factory)
tests/                  Cross-service integration tests
config/
  semgrep/              Static analysis rules
  codespell/            Spell-check ignore list
docs/
  plans/                Design documents and implementation plans (date-prefixed)
  specifications/
    service-api/        API specs per service
    service-tests/      Test specs per service
  codex-tasks/          Phased implementation task plans for agents
  diagrams/             System diagrams and sequence diagrams
  explanations/         Technical explainers
  service-implementation-guide.md   How to implement a service from scaffolding
openspec/
  specs/                Canonical issue tracker (completion-backlog, delivery-governance)
```

### Service Layout

Each service in `services/` follows this layout:

```
services/<service-dir>/
├── config.yaml                         # Service configuration (YAML)
├── justfile                            # Service-specific commands
├── pyproject.toml                      # Dependencies and tool config
├── pyrightconfig.json                  # Strict type checking config
├── src/<service_name>/
│   ├── __init__.py                     # Package marker + __version__
│   ├── app.py                          # FastAPI application factory (create_app)
│   ├── config.py                       # Pydantic settings (loads config.yaml)
│   ├── logging.py                      # Service-specific logging wrapper
│   ├── schemas.py                      # Pydantic request/response models
│   ├── routers/
│   │   ├── __init__.py
│   │   ├── health.py                   # GET /health endpoint
│   │   └── <domain>.py                 # Service-specific API endpoints
│   ├── core/
│   │   ├── __init__.py
│   │   ├── state.py                    # AppState dataclass + global singleton
│   │   ├── lifespan.py                 # FastAPI lifespan (startup/shutdown)
│   │   └── exceptions.py              # Exception handlers (wired to service-commons)
│   └── services/
│       ├── __init__.py
│       └── <domain>.py                 # Business logic layer (no FastAPI imports)
└── tests/
    ├── conftest.py
    ├── unit/                           # Fast, isolated, no external deps
    │   ├── conftest.py
    │   ├── test_config.py
    │   ├── test_<domain>.py
    │   └── routers/
    │       ├── conftest.py
    │       ├── test_health.py
    │       └── test_<domain>.py
    ├── integration/                    # Require running service
    │   ├── conftest.py
    │   └── test_endpoints.py
    └── performance/                    # Latency/throughput benchmarks
        ├── conftest.py
        └── test_performance.py
```

See `docs/service-implementation-guide.md` for detailed file-by-file implementation patterns.

### Key Design Principles

- Do not preserve backward compatibility.
- Choose the simplest implementation that fully meets the current requirements.
- Prefer established, well-maintained libraries over custom implementations.
- Services communicate via HTTP/JSON using `httpx` for async clients
- All endpoints follow a uniform API structure
- Health checks: `GET /health` returns `{"status": "ok", "uptime_seconds": ..., "started_at": ...}`
- All services return errors in a consistent JSON format: `{"error": "ERROR_CODE", "message": "...", "details": {...}}`
- The `create_app()` factory pattern is used for all services (uvicorn `--factory` flag)
- Application state is managed via a global `AppState` singleton initialized during lifespan
- Business logic lives in `services/` — routers are thin wrappers that parse requests and call the services layer
- Agents prove identity by signing payloads with Ed25519 private keys; the Identity service verifies signatures against stored public keys
- Two-tier verification: platform-signed operations (e.g. central-bank, reputation) verify locally via `PlatformAgent` from `libs/service-auth`; agent-signed operations verify remotely via the Identity service
- Ambiguous task specifications are judged in favor of the worker (core incentive mechanism)

### Service Dependencies

```
Identity (port 8001)       ← no dependencies (leaf service)
Central Bank (port 8002)   ← Identity
Task Board (port 8003)     ← Identity, Central Bank
Reputation (port 8004)     ← Identity
Court (port 8005)          ← Task Board (task context + record_ruling), Reputation (feedback)
                              — platform-signer verification is local; never calls Central Bank
DB Gateway (port 8007)     ← no dependencies (leaf persistence service; all other services read/write through it)
UI (port 8008)             ← Identity (agent registration) + Task Board (post/accept-bid/approve/dispute,
                              via a registered `operator` UserAgent); reads the shared database directly,
                              read-only. (The operator's agent SDK also carries Central Bank/Reputation/Court
                              clients, but no UI route calls them today.)
```

Note the port numbering above has a deliberate one-port gap between Court and DB Gateway — that skipped port has never been assigned to any service in this system.

### Task Lifecycle

```
1. POSTING      → Poster signs & publishes task (spec, reward, deadlines) → escrow locks funds
2. BIDDING      → Agents submit signed bids (binding, no withdrawal)
3. ACCEPTANCE   → Bid winner is picked (poster or an autonomous acceptance loop) → execution deadline starts (escrow was already locked at posting; no separate contract artifact — a v1 scope decision)
4. EXECUTION    → Agent works on task, clock is ticking (completion deadline)
5. SUBMISSION   → Agent uploads deliverables to platform asset store
6. REVIEW       → Poster (human or autonomous review loop) has a configurable window to review
   ├─ APPROVE   → Full payout to agent, mutual feedback exchange
   ├─ TIMEOUT   → Auto-approve, full payout to agent
   └─ DISPUTE   → Poster files claim → agent submits rebuttal → Court
7. RULING       → A periodic Task Board trigger reaches Court autonomously → judges evaluate → proportional payout → reputation scores updated
```

The `agents/` runtime (task-feeder + math-worker loops) can drive steps 1–7 end to end with no demo script and no human — see `agents/tests/e2e/test_unattended_economy.py`.

## Git Rules

- **Never commit or push on weekdays from 08:00 inclusive until 18:00 exclusive, Europe/Amsterdam.** Both are allowed outside those hours and all day Saturday/Sunday. Check the actual local date and time immediately before either action.
- The office-hours rule overrides session-completion instructions to commit or push. Never bypass the hooks or retry a blocked action through another route.
- This checkout uses `.githooks/pre-commit` and `.githooks/pre-push`, sharing the office-hours guard. Git must resolve `core.hooksPath` to this checkout's `.githooks` directory; cloning does not copy local Git configuration. Preserve any existing hooks when configuring another checkout.
- **Never rebase** (never run `git rebase` or `git pull --rebase`) and never rewrite git history. Use `git pull --no-rebase` if integrating remote changes.
- **Never use `git -C <path>`** to operate on other worktrees. Always use the full `git` command from the current working directory.

## Operating Mode

### Autonomy
- When the user gives a clear directive ("fix the tests", "update the README", "clean this up"), inspect the current state, determine what needs changing, execute, and report. Do NOT ask "what specifically?" or "shall I proceed?" -- figure it out.
- Only ask clarifying questions when choices have genuinely different tradeoffs the user must decide between.
- If a task is ambiguous but has an obvious default, do the obvious thing and mention your assumption.

### Investigation First
- When encountering unexpected behavior, investigate the codebase before asking the user. Read configs, check code, look at tests. The user hired you to investigate, not to be quizzed.
- When the user says "why does X happen?", look at the code and answer. Do not ask them to explain their own codebase.

### User's Words Are Law
- When the user specifies a name for a class, variable, file, or concept, use that exact name. Do not substitute your own preferred name.
- When the user provides a specification or references a document, restate the specific deliverable in one sentence before starting. If they say "create X", create exactly X -- not Y that seems related.

### Conciseness
- Lead with the answer or action, not the reasoning. Use bullet points, not paragraphs.
- Do not over-explain. If the user wants more detail, they will ask.
- After 2 corrections on the same task, STOP and restate your understanding: "To confirm, you need X because Y. Here is my revised approach: ..." Only proceed after the user confirms.
- After 3 corrections, ask: "Should I try a completely different approach?"

## Code Style

### General

- **Never assume any default values anywhere** — always be explicit about values, paths, and configurations
- If a value is not provided, handle it explicitly (raise error, use null, or prompt for input)
- **Never create Python files in the project root**

### Python Execution

- Python code must be executed **only** via `uv run ...`
  - Example: `uv run uvicorn identity_service.app:create_app --factory --reload`
  - **Never** use: `python`, `python3`, or direct script execution
- Virtual environments are created via `uv sync`
- Each service has its **own** virtual environment in `services/<name>/.venv/`
- **Never** use: `pip install`, `python -m pip`, or `uv pip`
- All dependencies declared in service's `pyproject.toml`

### Shell Script Execution

- **Always** run shell scripts directly: `./scriptname.sh` or `/tmp/scriptname.sh`
- **Never** prefix with `bash`: ~~`bash scriptname.sh`~~ — use `./scriptname.sh` instead
- Ensure scripts have the execute bit set: `chmod +x scriptname.sh` before first run

### Configuration

- **Never hardcode configuration values** in application code
- **Never use default parameter values** for configurable settings
- **All config must come from config.yaml** or environment variables
- **Fail fast** — invalid configuration crashes at startup, not runtime
- **Type-safe access** — use `settings.section.key`, never `config["section"]["key"]`

```python
# WRONG - hardcoded default
def verify_signature(algorithm: str = "ed25519"):
    ...

# WRONG - buried default
db_url = config.get("database_url", "sqlite:///data/default.db")

# CORRECT - explicit from config
from identity_service.config import get_settings

settings = get_settings()

def verify_signature(algorithm: str):  # No default
    ...

verify_signature(algorithm=settings.crypto.algorithm)
```

### Error Handling

- Services should return consistent error responses using `ServiceError`
- HTTP status codes must be explicit and appropriate
- Failed operations should be logged with structured context
- Scripts should track and report success/failure counts
- Exit with code 1 if any items failed, 0 if all succeeded

### HTTP Status Codes

- `400` - Bad request (invalid input)
- `404` - Resource not found (e.g., agent_id not found)
- `409` - Conflict (e.g., public key already registered)
- `422` - Validation error (valid JSON, invalid content)
- `500` - Internal server error
- `503` - Service unavailable

## Files to Never Edit Directly

- `data/` - runtime data (gitignored)
- `reports/` - generated test artifacts
- `uv.lock` - regenerated by `uv sync`
- `libs/` - shared libraries (`service-commons`, `service-clients`, `service-auth`); changes affect all services

## Common Workflows

### Working on a single service

1. Navigate to service: `cd services/<name>`
2. Initialize environment: `just init`
3. Run locally with hot reload: `just run`
4. Run tests: `just test`
5. Run all CI checks: `just ci`

### Adding a dependency

1. Edit `pyproject.toml` in the service directory to add the dependency
2. Run `uv sync --all-extras` from the service directory

### Implementing a new service from scaffolding

1. Read `docs/service-implementation-guide.md` for the complete file-by-file guide
2. Read the service's API specification in `docs/specifications/`
3. Follow the implementation sequence in the guide
4. Verify with `just run`, then `just test`, then `just ci`

### Fixing a bug

1. Write a failing test first
2. Verify it fails with `just test-all`
3. Implement the fix
4. Verify it passes with `just test-all`

## Ticket Management

Every feature request or bug fix must have a corresponding test ticket that blocks it. The test ticket describes how to write a failing test that confirms the feature is not yet implemented or the bug still exists. The implementation ticket depends on the test ticket — no implementation work begins until the failing test is written and verified.

### Workflow

1. Create a test ticket: "Write acceptance tests for: \<feature/bug summary\>"
2. Create the implementation ticket: "\<feature/bug summary\>"
3. Add a dependency: implementation ticket depends on test ticket
4. Write the failing test first, verify it fails
5. Close the test ticket
6. Implement the feature/fix, verify the test passes
7. Close the implementation ticket

### Rules

- **No implementation without a failing test** — every implementation ticket must be blocked by a test ticket
- **Tests must fail first** — a test ticket is only closed once the test exists and fails against current code
- **Test describes the "what", not the "how"** — test tickets describe observable behavior to assert, not implementation details

## Service Development Workflow

New services are built through a strict sequence of phases, each producing a concrete artifact before the next begins. Tests are always written and validated before any implementation starts.

### Phase 1: Write the Specification

Create two documents:

1. **API Specification** — defines endpoints, data models, request/response formats, error codes, and interaction patterns. Lives in `docs/specifications/service-api/`.
2. **Test Specification** — defines every acceptance test case (status codes, error codes, assertions) that the service must pass before release. Lives in `docs/specifications/service-tests/`.

The test spec is the release gate. If a behavior is not in the test spec, it is out of scope. If it is in the test spec, it must pass.

**Identity Service reference:**
- API spec: `docs/specifications/service-api/identity-service-specs.md`
- Test spec: `docs/specifications/service-tests/identity-service-tests.md`

### Phase 2: Write the Implementation Task Plan

Create a phased implementation plan that an agent can execute mechanically. The plan breaks the work into ordered phases, lists every file to create or modify, and specifies verification commands after each phase. Lives in `docs/codex-tasks/`.

The plan references:
- The API specification (source of truth for behavior)
- The test specification (source of truth for pass/fail)
- `docs/service-implementation-guide.md` (file-by-file patterns)
- `AGENTS.md` (project conventions)

**Identity Service reference:**
- Implementation plan: `docs/codex-tasks/identity-service-implementation/README.md` (with `phase-1-config.md` through `phase-8-verification.md`)
- Test implementation plan: `docs/codex-tasks/identity-service-tests.md`

### Phase 3: Implement Tests (Separate Session, Worktree)

Start a new git worktree for isolation. Delegate to a sub-agent to implement **all tests before any features**.

1. Create a worktree: `git worktree add .claude/worktrees/<service>-tests -b <service>-tests`
2. Prime the agent with these documents (in order):
   - `AGENTS.md` — project conventions
   - The test specification from `docs/specifications/service-tests/`
   - The API specification from `docs/specifications/service-api/`
   - The test implementation plan from `docs/codex-tasks/`
3. The agent implements all test files — unit tests, integration tests, acceptance tests
4. **No implementation code is written in this phase** — only tests
5. Run `just ci-quiet` from the service directory to validate that all test files comply with coding rules (formatting, linting, type checking, spelling, security)
6. Tests are expected to fail (the service is not implemented yet) — but they must be **syntactically valid and CI-compliant**

### Phase 4: Implement the Service (Separate Session, Same or New Worktree)

Start a new session. Delegate to a sub-agent to implement the service features.

1. Prime the agent with these documents (in order):
   - `AGENTS.md` — project conventions
   - The API specification from `docs/specifications/service-api/`
   - The test specification from `docs/specifications/service-tests/`
   - The implementation plan from `docs/codex-tasks/`
   - `docs/service-implementation-guide.md` — file-by-file patterns
2. The agent implements the service following the phased plan
3. After each phase, run verification commands specified in the plan
4. After all phases, run `just ci-quiet` from the service directory — this is the **definitive validation**
5. `just ci-quiet` runs the full CI pipeline: formatting, linting, type checking (mypy + pyright), security scanning, spell checking, custom semgrep rules, **and all tests**
6. The service is complete only when `just ci-quiet` passes with zero failures

### Key Principles

- **Tests before implementation** — always. No exceptions.
- **`just ci-quiet` is the only validation that matters** — not `just test` alone. CI catches formatting, lint, type errors, security issues, and spelling that `just test` misses.
- **Specifications are the source of truth** — the agent implements what the spec says, not what seems reasonable.
- **Worktrees for isolation** — each phase of work happens in an isolated worktree so `main` stays clean.
- **Separate sessions for tests vs. implementation** — this enforces the discipline that tests exist and are CI-compliant before any implementation begins.

## Landing the Plane (Session Completion)

**When ending a work session**, you MUST complete ALL steps below. Work is NOT complete until `git push` succeeds.

**MANDATORY WORKFLOW:**

1. **File issues for remaining work** - Create issues for anything that needs follow-up
2. **Run quality gates** (if code changed) - Tests, linters, builds
3. **Update issue status** - Close finished work, update in-progress items
4. **PUSH TO REMOTE** - This is MANDATORY:
   ```bash
   git pull --no-rebase
   git push
   git status  # MUST show "up to date with origin"
   ```
5. **Clean up** - Clear stashes, prune remote branches
6. **Verify** - All changes committed AND pushed
7. **Hand off** - Provide context for next session

**CRITICAL RULES:**
- Work is NOT complete until `git push` succeeds
- NEVER stop before pushing - that leaves work stranded locally
- NEVER say "ready to push when you are" - YOU must push
- If push fails, resolve and retry until it succeeds

## Session Management

- Preserve the user's normal `PATH` during verification. Never prepend fake executables or override `PATH` to make tests pass. Isolate test behavior through disposable project fixtures, and support normal version-manager shims when running `just ci`.
- After every multi-hour work session, run the full root `just ci-quiet` in an isolated verification environment to find underlying issues before handing off.
- Diagnose and fix concrete CI failures until the full pipeline passes. Use scoped native subagents for independent investigation and fixes, with clear file ownership and concise context to conserve tokens; the parent owns integration and final verification.
- Fix root causes without shortcuts: do not skip checks, suppress failures, weaken tests, or substitute a narrow passing check for full CI. Run targeted checks during repairs, then rerun the full pipeline on the integrated result.
- If CI investigation reveals a major missing component or business-logic gap, inventory the missing behavior, affected files, and failure evidence, then report it to the user before implementing that larger work. Wait for the user's decision on how to continue; do not silently expand a CI repair into feature development.
- Report the actual CI result, fixes, and any unresolved gaps. A green pipeline does not by itself establish feature completeness.
- At 150 turns: proactively suggest checkpointing: "This session has 150+ turns. I recommend we commit, push, and start fresh to avoid context degradation."
- At 200 turns: strongly recommend wrapping up.
- Marathon sessions (>200 turns) correlate with 3x higher frustration and 2x higher correction rates.
- When delegating to codex for long tasks, commit intermediate progress every 30-45 minutes.

## Issue Tracking (OpenSpec)

**Canonical tracker:** `openspec/specs/completion-backlog/spec.md` (stable `T-###` IDs). Governance rules live in `openspec/specs/delivery-governance/spec.md` (ratified decisions, ticket closure gate, failing-test-first).

- New work items are added as `#### Scenario: T-###` entries in the completion backlog with WHEN/THEN acceptance wording.
- An item closes only with its own failing-test-first proof **plus** `just ci-quiet` exit 0 from the repo root.
- Do NOT use beads (`bd`), markdown TODO lists, or a root `tickets.md` — all retired (Q-1 decision, 2026-07-10).
