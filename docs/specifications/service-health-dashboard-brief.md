# Service-health dashboard design brief

Status: confirmed by the owner on 2026-12-09 (placement: own page plus nav
flag; scope of this document: brief only). It is the design input for T-244
(failing acceptance tests) and T-245 (implementation) in
`openspec/specs/completion-backlog/spec.md`. No dashboard code exists yet.

Source requirements: `PRODUCT.md` (Runtime boundary), the "Seven-service health
dashboard" requirement in the completion backlog, and
`docs/plans/2026-11-05-open-economy-decisions.md`.

## Job and audience

An operator or observer wants to know whether the economy's services are up
before trusting what the other pages show, or after an action failed. They
arrive mid-task, often from an error message. The page is a tool: scanning and
accuracy matter more than expression.

## Outcome and proof

Within one poll interval of a service becoming unhealthy or unreachable, the
person can name the affected service from any page and open one page that
shows the state of all seven. The page only states what the UI backend has
measured. It makes no claim about why a service failed.

## Selected direction

- A new page, `/services.html`, linked from the primary nav on every page as
  "Services".
- A status indicator in every page's nav. When all seven are healthy it reads
  "Services OK". Otherwise it reads "N of 7 services down" (or "degraded") and
  links to the page. The text carries the meaning; colour only reinforces it.
- The page is one list of exactly seven rows in dependency order: Identity,
  Central Bank, Task Board, Reputation, Court, DB Gateway, UI.
- Visual language is the existing one: dark surfaces, monospace type, the
  semantic green, amber and red tokens, the shared `.card` and `.status-badge`
  classes. No new decoration, charts or animation.

## Scope and boundaries

- In scope: the page, the nav indicator, a UI backend endpoint that returns
  bounded health results for the seven services, and configuration for the
  service addresses, poll interval and per-service timeout.
- Out of scope: restart or any other control, host supervision, history or
  uptime charts, alerting outside the UI, and feeder or worker agent state.
  Agents are economic participants and are launched independently; they never
  appear in this contract.
- The existing pages keep their behaviour. The nav gains one link and one
  indicator.

## States and ranges

Each row shows the service name, its state as a word, the time of the last
check and the time of the last successful check.

| State | Meaning | Wording |
|---|---|---|
| Healthy | `/health` answered `ok` within the timeout | "Healthy" |
| Degraded | `/health` answered with a non-ok status | "Degraded" plus "reported a non-ok status" |
| Unavailable | no answer, a timeout, or a non-2xx response | "Unavailable" plus "no response", "timed out" or "error" |
| Recovered | healthy now, unhealthy at the previous poll | "Healthy (recovered HH:MM:SS)" until the next poll |
| Unknown | first load, before any result | "Checking" |

Page-level states:

- Loading: seven rows are present with "Checking"; nothing is hidden.
- Partial failure: healthy services stay visible and in place; unhealthy rows
  are not reordered, so positions stay learnable.
- The health endpoint itself fails: the page says the UI backend could not be
  reached, keeps the last known rows marked stale with their timestamps, and
  the nav indicator reads "Service status unknown".
- All seven healthy is the common case and must read as quiet, not celebratory.

## Interaction and layout

- One column list on every viewport; each row is a single line on desktop and
  wraps to two lines below 600px. No horizontal scrolling.
- The list is a `role="status"` region so state changes are announced politely.
  A change to unhealthy is announced once, not on every poll.
- The page shows the configured refresh interval and the time of the last
  poll, and offers a "Check now" button. Polling pauses while the tab is
  hidden and runs once on return (`ATE.setVisibleInterval`).
- The nav indicator is a link with a text label, reachable by keyboard, with a
  44px target on touch and narrow screens.
- No entrance or pulse animation. Reduced motion needs no special case.

## Constraints and open decisions

- Addresses of the seven services, the poll interval and the per-service
  timeout come from `services/ui/config.yaml`. No defaults in code; missing
  values fail at startup.
- The endpoint checks the services concurrently with a bounded timeout, so one
  slow service cannot delay the others or the response.
- Error text shown to the user is a fixed vocabulary. Upstream response bodies,
  stack traces, addresses and ports are not shown.
- The UI reports on itself from the same endpoint; if the browser cannot reach
  the UI backend at all, the page-level failure state above applies.
- Text contrast of at least 4.5:1, no text below 11px, and state never
  conveyed by colour alone.
- For the builder to settle in T-244: the exact response schema of the health
  endpoint, and whether "Degraded" needs more than Task Board's
  `background_loops` signal.
