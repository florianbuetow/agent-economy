# Correctness and operator workflows · 12 December 2026

Baseline `c34a974`. The review identified 13 repair targets. Items 14 and 15 complete the interaction design. The backlog in `openspec/specs/completion-backlog/spec.md` owns status. Each pair below lists the test first and its dependent implementation second.

## Delivery sequence

1. Start Court and Gateway (3, 5, 6), Task Board (2, 12) and attachment posting (1, 7) in parallel. The integration owner covers Agents and Bank (4, 11, 13). Prioritize the first six items within those assignments.
2. As a slot opens, start UI jobs (8–10, 14–15). One owner edits task.js. The posting lane owns task-posting.js. Coordinate any shared markup through the integration owner.
3. Integrate attachment recovery with the content identity checks. Exercise lost responses before and after each durable write. A saved posting must never silently become a separate financial commitment.
4. Review the combined diff, run focused suites and static checks, then root `just ci-quiet` on an isolated copy with disposable runtime data. Record commands, counts and unresolved results before closing tickets.

## Work packages

### 1. Recover one publication after a lost reply · T-248/T-249

**P0 · UI posting** — task-posting.js:475–535,674–748

When an attachment publish response is lost and Post is pressed again or the page reopens, reuse the original task and publication IDs and show the confirmed job exactly once without a second lock. Drop the reply after a successful write. Block a second prepare, reconcile the saved immutable record and require an explicit separate action to start a new job.

### 2. Bind upload retries to content · T-235/T-236

**P0 · Task Board** — asset_manager.py:992–1012,1127–1147

When a ready upload key is replayed with identical or changed content, return the same artifact for exact replay and a typed conflict for changed content, without replacing the original. Exercise poster inputs and worker outputs. Compare the staged file digest, size, name and media type. Check parallel same-key requests and cleanup. Keep exact replay available after lifecycle changes.

### 3. Serialize rebuttals with judging · T-250/T-251

**P0 · Court and Gateway** — court_writer.py:306–353,578–634 and ruling_orchestrator.py:460–483

When rebuttal submission and lease acquisition overlap in either order, include every accepted response in the ruling evidence and reject late first writes without a task projection. Fence both sides of the lease. Validate claim status and deadline at admission, then obtain the evidence snapshot under ownership. Preserve exact replay.

### 4. Dispute malformed math submissions · T-252/T-253

**P0 · Agents** — task_feeder/review.py:93–105,153–162,200–203

When the selected answer contains invalid UTF-8, produce a deterministic dispute before timeout while keeping transient download failures retryable. Inject malformed bytes through the download boundary. Assert a single dispute intent and no approval. Keep the existing file selection policy and classification behavior.

### 5. Protect slow panels from competing reclaim · T-254/T-255

**P0 · Court and Gateway** — court/config.yaml:29–71 and ruling_orchestrator.py:271,494,645

When a valid panel outlasts the original lease with a reclaim sweep running, keep one live owner and one decision while allowing abandoned runs to recover. Use a controlled clock or delayed judges. Renew under the existing owner token or enforce an adequate full execution budget. Test takeover after abandonment and stale-owner rejection.

### 6. Reject conflicting reputation acknowledgments · T-256/T-257

**P0 · Court and Gateway** — ruling_orchestrator.py:341–368,557–564 and feedback.py:265–283

When Reputation returns feedback_exists for a different record, leave the reputation step unacknowledged and recoverable while accepting exact replays. Exercise exact success and conflicting feedback. Retain the persisted ruling, avoid repeated payment and distinguish conflicts from an unavailable service.

### 7. Resume interrupted input uploads · T-258/T-259

**P1 · UI posting** — task-posting.js:614–720

When admission or one of several file uploads is interrupted and the page reloads, resume the same slots and reject mismatched reselected files before publication. Save verifiable slot metadata before admission. Re-select files after reload and reuse upload keys. Do not retain raw bytes. Cover remaining files, changed files, failures and confirmed completion.

### 8. Keep the latest job filter and navigation state · T-260/T-261

**P1 · UI jobs** — task.js:824–869

When list responses or pagination finish out of order or a user returns with Back, show only rows and errors for the active filters and restore them on navigation. Delay an old response and error behind a newer one. Scope requests by generation and query. Persist status and scope in the URL, retaining the current list route.

### 9. Close the task event subscription gap · T-262/T-263

**P1 · UI jobs** — task.js:1722–1761,1858–1865

When one change occurs between snapshot retrieval and live subscription or refreshes overlap, show the latest task without waiting for another event or letting an older response regress it. Capture a cursor before the initial read, replay from that cursor and guard overlapping detail and bid requests. Verify with a single event and reversed response order.

### 10. Make My Work complete across both roles · T-264/T-265

**P1 · UI jobs** — task.js:757–815,871–898 and routers/tasks.py:52–77

When the only actionable job is beyond the first 100 rows or belongs to the worker, surface poster and worker obligations, expose incomplete reads and never claim an empty queue on partial data. Test 101 jobs, worker delivery and rebuttal eligibility, failed pages and empty results. Page by the authoritative total with progress checks. Keep All Jobs and monitoring reachable.

### 11. Distinguish unavailable balances from zero · T-266/T-267

**P1 · Agents** — math_worker/loop.py:311–313,337–339,676–683

When balance lookup fails or returns malformed data during selection or bidding, avoid decisions based on invented balances and retain genuine zero as valid. Test transport errors, missing fields and zero. Validate the response before either model call and use the runtime dependency recovery path.

### 12. Read consistent Task Board health counts · T-268/T-269

**P2 · Task Board** — task_manager.py:220–229

When publication overlaps a health request, return total_tasks equal to the sum of all reported status counts from one snapshot. Control the interleaving with a fake store. Derive totals from the complete grouped result and preserve zero-valued status keys.

### 13. Close partially initialized Bank clients · T-270/T-271

**P2 · Bank** — central_bank_service/core/lifespan.py:52–84

When registration or lifespan fails after clients open, close every initialized resource exactly once even when startup fails. Inject registration failure, a running-context exception and normal shutdown. Register cleanup immediately after construction in reverse acquisition order.

### 14. Put the next decision and its consequences first · T-272/T-273

**Workflow · UI jobs** — task.html:306–354 and task.js:1357

When a poster or worker opens a job at a decision point, show actor, role, current decision, applicable deadline and financial consequence ahead of secondary activity. Test phone and desktop. Keep offered reward, accepted price and confirmed payment distinct. Preserve file access, keyboard operation and the existing task phases.

### 15. Preserve drafts and focus on live refresh · T-274/T-275

**Workflow · UI jobs** — task.js:1056–1170,1468–1759

When live data changes while a person is entering a bid, dispute, feedback or rebuttal, preserve compatible input, focus and selection without permitting stale mutations. Drive live refresh while typing and after a phase change. Preserve only applicable controls. Explain a conflict and require review when action eligibility changes. Keep T-227/T-228 pending-action recovery coverage.

## Interaction contract

- **My Work** opens from Jobs and separates decisions from browsing. Group choosing a worker, delivering, reviewing and responding to a dispute. Keep the full directory, reports, agents, activity and service health accessible. Use verified deadlines only.
- **Decision view** puts identity, state, deadline and consequence together. Keep the specification and files near the decision. Approval can precede payment confirmation. Show both states truthfully.
- **Recoverable posting** progresses through preparation, file transfer, reward locking and confirmation. A lost reply yields an uncertain state with a same-operation recovery action. Only confirmed success clears the draft.
- **Continuity** keeps filters in navigation history and preserves compatible form input during refresh. Conflicts show refreshed facts. Check keyboard focus, 390/768/1440 px layouts and zoom. Keep the existing dark monospace design and service contracts.

## Verification and release

Run new marked pytest files against unchanged behavior first, using `uv run pytest <new-file> -q` within the owning project. Only a failure demonstrating the stated gap unlocks implementation. Record any existing coverage or contradiction instead of manufacturing a failure. Repeat after each repair with adjacent suites, then project style, type and security checks. Browser tests use isolated fixtures. Cross-service tests must use disposable databases and leave the operator's data alone.

Use `git diff --check` and inspect new files before publication. Keep the root gate independent of focused checks. Leave unproven items open. If a repair fails, revert only its isolated changes after preserving evidence and keep related tests and dependencies visible. Never erase a live posting, lease, payment or artifact as a rollback strategy.

Automatic bid policy, versioned delivery, changes to quality scoring and new infrastructure are outside this plan. Reuse T-235/T-236 for upload identity. T-227/T-228 and T-237/T-238 cover related pending actions, separate from ordinary live refresh and attachment publication.

## Contract reconciliation · 12 December

The requested content-validation and conflicting-feedback repairs change two legacy expectations. This records the narrow acceptance changes under the delivery-governance scenario “Tests are added”.

- T-236 replaces the temporary AST-06 opaque-key characterization in `test_adversarial_upload_replay.py`. A changed upload under a committed key must yield 409. Retain the successful exact retry, original identity and single-artifact assertions.
- T-257 follows Reputation's current producer contract in `services/reputation/src/reputation_service/services/feedback.py:265–283`. It returns an exact replay successfully and uses 409 feedback_exists for a conflicting record. Update the stale Court retry fixtures in `test_wp06_retry_clean.py` to simulate successful exact replay, preserving the original convergence and single-settlement assertions. Require a conflicting response to leave delivery incomplete in a separate regression. No special treatment based on mock type or omitted error details.

## Verification record

Run the following checks from each listed project with its own environment. The browser cases run against controlled responses unless the row specifies a live stack.

| Project | Test command | Failure observed before repair | Result after repair |
|---|---|---|---|
| agents | `uv run pytest -q tests/unit` | Invalid UTF-8 produced no dispute. Invalid balances reached selection or bidding in 14 cases. | 1,029 passed, including retries and a valid zero balance |
| services/central-bank | `uv run pytest -q tests/unit` | Registration and running-context errors both left clients open | 286 passed, including normal shutdown |
| services/task-board | `uv run pytest -q tests/unit/test_t235_upload_replay_content.py tests/unit/test_t268_health_snapshot.py tests/unit/routers/test_adversarial_upload_replay.py` | Changed content returned success. The health query mixed two snapshots. | 51 passed across the expanded upload and health selection, including parallel changed requests |
| services/ui | `uv run pytest -q tests/unit/test_t260_t264_job_queue.py tests/unit/test_g1_task_page_browser.py tests/unit/test_t198_task_documents_browser.py` | Open rows under Submitted, lost URL filters and false all-clear on a later page | 27 passed |
| services/ui | `uv run pytest -q tests/unit/test_t262_live_snapshot.py tests/unit/test_q_task_overview_browser.py tests/unit/test_adversarial_stale_acceptance_browser.py` | The initial snapshot preceded the cursor and delayed results replaced fresh detail | 10 passed |
| services/ui | `uv run pytest -q tests/unit/test_t272_t274_decision_view.py tests/unit/test_dispute_waiting_state_browser.py tests/unit/test_adversarial_lifecycle_reflow_browser.py tests/e2e/test_ui_usability.py` | Review lacked a deadline in the header at all three widths. Refresh moved the selection from 2–6 to 19–19. | 64 passed, including reflow and keyboard checks |
| services/ui | `uv run pytest -q tests/e2e/test_t248_live_input_recovery.py` | The original browser path allocated a second intent or skipped missing input files in controlled tests. | Live seven-service proof passed after three lost replies and reloads. One task, one artifact with the original digest, one escrow, one debit. |

The live recovery fixture drops replies only after the actual HTTP request succeeds. Reissuing a multipart request through a browser interception helper produced a conflicting retry in the first experiment. The final test lets the browser send the original file and verifies the stored digest. It does not infer a duplicate charge from a duplicate browser intent.

### Parallel checks

- Court and DB Gateway reproduced three and two failures respectively before repair. Court's 16 focused checks and Gateway's 15 focused checks passed. Both service-level `just ci-quiet` runs exited 0. Coverage includes delayed judges, cancellation, refreshed evidence, expired or superseded ownership, conflicting feedback and retained delivery acknowledgments.
- UI's `tests/unit/test_t248_t258_input_posting_recovery.py` passed all four cases. The original lost-response path failed to produce the saved job link. The independent review caught a remaining lost-admission window, so the file journal now precedes admission. The 22 existing posting recovery checks, one existing input posting check and the two-tab deleted-source scenario passed.
- The verification copy uses the same normal PATH and independent environments. The Task Board formatting and concurrent upload case were included before Task Board CI. The Court acknowledgment test and UI changes were included before those service stages. The repeated repository PATH scan reported zero findings.

## Integrated acceptance · 12 December 2026

All 34 changed files at `09e8bae` matched the isolated verification copy byte for byte. The first run exposed a session-scoped Playwright fixture that kept an event loop active for later UI modules. Reusing the module-scoped browser fixture fixed the failure. The affected sequence passed 21/21, then independent UI CI passed. The second run hit two five-second readiness timeouts in the Court process-restart tests. Both passed unchanged in isolation and inside the final full run. No timeout or assertion was relaxed.

The final root `just ci-quiet` exited **0** with the following output excerpts.

```text
1029 passed, 3 skipped, 124 deselected, 1 warning in 18.86s
334 passed in 9.72s
504 passed, 7 warnings in 654.63s (0:10:54)
425 passed in 414.37s (0:06:54)
124 passed in 151.42s (0:02:31)
✓ Full CI passed (libs + services + agents + tools + integration + ui-e2e + e2e)
```

The 124 cases deselected by the agents' non-E2E phase ran in the final live phase. Three external API-key checks for OpenAI, Mistral and LM Studio were skipped by the existing suite. All seven service pipelines passed, followed by 540 per-service integration tests, 504 cross-service and runtime checks, 425 UI browser tests and 124 live end-to-end tests. This closes T-235/T-236 and T-248 through T-275 only.
