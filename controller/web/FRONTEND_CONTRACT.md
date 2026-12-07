# Meshstrata frontend contract — F00

Baseline: 2026-11-10. This is the shared contract for P01–P10. The UI is an offline
**Prototype · Demo data** workspace. P01–P10 provide interactive frontend modules. Simulated state does not verify Controller, Agent,
Mihomo, frp, certificates, authentication, DNS or network reachability.

## Ownership and entry points

- `src/app/`: router, navigation, layout, demo controls. `App.vue`: providers only.
- `src/components/`: shared presentation, Controller information and the infrastructure sandbox.
- `src/domain/index.ts`: shared entities, IDs, states, issue shape and collection types.
- `src/demo/`: deterministic seed factory and singleton reactive workspace.
- `src/composables/`: drafts/dirty guard, query state, formatting, finite simulated tasks.
- `src/locales/{en,zh-CN}.ts`: common bilingual resources; `src/i18n.ts`: namespace loader.
- `src/features/<feature>/`: pages, private components/composables, `locales/{en,zh-CN}.ts`.
- `scripts/check-foundation.mjs`: meaningful pure foundation checks, no server or API.

All reserved page entry files from task §2.2 exist with default exports. Routes
lazy-load those files. P01 owns overview; P02 nodes; P03 node-detail; P04 routes;
P05 route-editor; P06 egress; P07 subscriptions; P08 rule-profiles; P09 activity;
P10 settings and auth. Keep these entry paths. Each business task edits only its
feature directories and its own `documents/frontend-delivery/Pxx.md`. Shared
changes go to the integration session; do not overwrite app, domain, workspace,
common components or other features. F00 did not create further chats.

## Routes and navigation

Use `pageLocation(name, params?, query?)` and `entityLocation(kind, id)` from
`src/app/router.ts`, with `<RouterLink :to="...">` or `router.push(...)`.
`PageName` is exported from `app/routes.ts`. Never concatenate object URLs.
Hash history makes the physical URL `/#/nodes/hk`; no Go fallback is necessary.

| Route name | Logical path | Parameters / controlled query |
| --- | --- | --- |
| overview | /overview | — |
| nodes | /nodes | q, mode, location, status, environment |
| node-new | /nodes/new | step=basics/install/verify |
| node-detail | /nodes/:nodeId | tab=overview/protocols/dns/connectivity/routes |
| routes | /routes | q, nodeId, status |
| route-new | /routes/new | step=exit/paths/options/review, exitNodeId, draftId, panel |
| route-detail | /routes/:routeId | tab=overview/measurements/resources/history, panel |
| route-edit | /routes/:routeId/edit | step as above, draftId, panel |
| subscriptions | /client-config/subscriptions | q, status, sync, routeId |
| subscription-new | /client-config/subscriptions/new | step=basics/routes/policy/review, routeIds, profileId, draftId, returnTo |
| subscription-detail | /client-config/subscriptions/:subscriptionId | tab=overview/entries/config/usage, panel |
| subscription-edit | /client-config/subscriptions/:subscriptionId/edit | step as above, profileId, draftId, returnTo |
| rule-profiles | /client-config/rule-profiles | q |
| profile-new | /client-config/rule-profiles/new | draftId, returnTo |
| profile-edit | /client-config/rule-profiles/:profileId/edit | draftId, returnTo |
| activity | /activity | tab=events/releases/logs, kind, entityType, entityId, status, q |
| release-detail | /activity/releases/:releaseId | — |
| settings | /settings | section=general/ports/relay/location/certificates/client/logs/admin |
| login | /login | returnTo |

Lists additionally accept positive page/pageSize (1–9999), sort=name/-name/updatedAt/-updatedAt.
`routeIds` is a comma-separated stable ID string. `panel` is one of egress,
check-egress, preview. Shared parser is `app/query.ts`: unknown keys, repeated
values and invalid enum values are removed with replace navigation. Bounded q
is plain display/search input; filters/IDs are bounded alphanumeric reference
strings. Features validate object existence and business-specific filter values.
No credentials in query, params, hash or returnTo. Changing a feature's query
contract requires integration coordination.

`safeReturnTo(unknown)` accepts known internal paths only and sanitizes their
query. It rejects external/protocol-relative URLs, backslashes, fragments,
control characters, unknown routes, and login loops. Nested returnTo is removed.
Call it again before consuming returnTo. It validates routes, not authorization
or object existence. Use `pageLocation('overview')` as fallback.

`/` redirects to overview, `/client-config` to subscriptions. Unknown paths show
Not Found. Entity pages check their collection for the requested ID;
missing IDs display Not Found with the parent-list link. Feature implementations
must preserve that behavior and never silently select another entity. Page
metadata controls breadcrumbs, active parents and translated document title.
Login has a standalone layout, without authentication protection. Browser back
restores saved scroll positions; list filters remain in URL. No automatic
filter/entity redirection is performed.

## Shared components

All labels supplied as props are already translated by the caller. Events use
Vue `defineEmits` tuple signatures. Naive UI message/dialog providers are mounted
at app level; use `useMessage()` / `useDialog()` in descendants.

| Component | Props | Emits / slots |
| --- | --- | --- |
| PageHeader | title: string; description?: string | actions slot |
| DemoNotice | none | none |
| StatusBadge | status: string; label?: string | none; label overrides common status translation |
| QueryStamp | queriedAt?, expiresAt?, scope?: string | none; locale time, Not Queried, Stale |
| EmptyState | title?, description?, actionLabel?: string; filtered?: boolean | action(), clear() |
| ErrorState | issue: Issue; retryable?: boolean | retry() |
| EntityLink | kind: node/route/subscription/profile/release; id, label: string | standard RouterLink |
| ConfirmImpactDialog | show: boolean; title: string; impacts: string[]; busy?: boolean | update:show(boolean), confirm(), cancel() |
| RoutePath | nodes: readonly {id, name}[] | ordered textual links |
| ValidationSummary | issues: readonly Issue[] | focus(field: string) |
| TaskFeedback | state: idle/running/success/error/cancelled | cancel() |
| FeaturePlaceholder | feature, page: string | common pending wrapper; replace in business pages |
| ControllerInfo | none | explicit optional read; used in Settings |

ConfirmImpactDialog's caller performs the action and closes show on completion;
confirm does not close it or mutate data. Issue is `{code, params?, field?}`.
Common codes map to `errors.CODE`; feature codes may be full keys such as
`features.nodes.errors.PORT_IN_USE`. Feature error text remains feature-owned.
Use StatusBadge.label for feature-specific states.

### Stable P06 drawer exports

Types live in `features/egress/types.ts`; both components have default exports.
They currently only explain pending implementation and close. They do **not**
emit save/completed, validate input, or claim checks succeeded.

- EgressPolicyDrawer props: `show: boolean`, `terminalNodeId: ID`, optional
  `routeId`, `draftId`, `policyId`, `readonly: boolean`.
  Emits `update:show(value: boolean)`, `save(policy: EgressPolicy)`, `cancel()`.
  Future save returns the non-sensitive edited policy; owning caller coordinates
  workspace updates/revision changes and invalidates draft validation.
- CheckEgressDrawer props: `show: boolean`, `routeId: ID`, optional
  `subscriptionId`, `entryId`, `targetId`, `scope: 'route' | 'target_only'`.
  Emits `update:show(value: boolean)`, `cancel()`, `completed(checkIds: ID[])`.
  Future checks are explicitly simulated, stored in workspace.checks; completed
  references those stable IDs. Closing must cancel any finite UI task.

P05/P04/P07 can compile against these now. P06 owns actual UI and should preserve
this surface or request a coordinated contract change. Stub closure supports
Naive UI focus return and Escape; actual focus behavior awaits browser testing.

## Domain and workspace

`domain/index.ts` exports Node, Listener, Route/RouteRevision, Link,
ReverseTunnel, EgressTarget, EgressPolicy, Measurement, EgressCheck, RuleProfile,
DomainSet, Subscription, SubscriptionEntry, Release, Event, UsageSnapshot,
Settings, Draft, Workspace, Issue and state unions. Node control/tunnel/verification
are independent. Route draft/published revisions are separate snapshots; release
per-node applied/verified/rollback and cleanup are separate. Unknown measurement
values are null, not zero. Scope/method/revision/time travel with observations.
Target DNS belongs to nodes; policies have no per-route DNS. No credential value
exists in these persistent models.

```ts
import { useWorkspace } from '../../demo/workspace'
import type { Node } from '../../domain'
const { workspace, commands } = useWorkspace()
// workspace is deep readonly and reactive: derive lists/counts with computed().
const node = workspace.nodes.find(n => n.id === 'hk')
if (node) {
  const edited: Node = JSON.parse(JSON.stringify(node))
  edited.name = 'My demo node'
  commands.upsert('nodes', edited)
}
```

Commands: `upsert(collection, entity)`, `remove(collection, id)`,
`saveDraft(draft)`, `updateSettings(patch)`, `reset(scenario = 'normal')`.
Collection names correspond to Workspace array fields. Commands are synchronous,
local and contain no HTTP. They provide storage mechanics, **not** business
validation, dependency cleanup or publishing algorithms. Feature code must check
references, preserve published revisions and invalidate edited-draft validation
before committing. Do not mutate readonly state or JSON-clone Vue proxies using
structuredClone. Do not add ad hoc feature snapshots alongside workspace.

`createSeed(scenario)` returns a fresh deterministic workspace. Stable node IDs:
relay (local both), hk, sg, jp, reverse, offline. Route IDs: direct, multi,
reverse-route, custom, draft-route, failed-route. Default/Work profiles are default
and work. Subscriptions: sub-active/sub-expiring/sub-expired/sub-pending. Other
references are inspectable in seeds.ts. Reverse uses relay → reverse only, a
loopback SS TCP listener, fixed tcp_tls tunnel and separate mapping. Custom SG
policy has an IP rule and terminal MATCH→REJECT. Failed release models offline
rollback pending. All observation values are demonstrative; no seed is evidence
of protocol verification. Time anchor is 2026-11-10 UTC; expiry is explicit data,
not recalculated using a user's current date.

Demo Controls at the footer select a scenario then Reset Demo. Reset replaces
objects **and saved drafts**, clears memory secrets, resets mounted sandbox state
and persists. An explicit `settings.locale` is retained. Normal is the full seed; empty clears entity arrays; error enables
reproducible simulated query/task failure; stale expires a sample; offline marks
all control/tunnel connections offline; partial provides incomplete usage and a
partial release outcome. Features interpret workspace.scenario for their query
states; F00 does not implement their screens. Error does not hide all entities.
No random results, polling, setInterval, automatic queries or probes.

## Persistence, drafts and tasks

`meshstrata.demo.v1` in localStorage is the only persistent namespace; schemaVersion
is 1. Only non-sensitive demo objects/settings and projected Draft fields belong
here. Loading validates schema, collection IDs and seed field shapes. Corruption,
incompatible schema or storage errors show Reset Demo guidance and keep the old
stored snapshot untouched until reset. Reload can still open an in-memory normal
seed. Do not use this as production storage or a cross-tab synchronization system.

Draft fields: id, feature, objectId?, name, nodeIds, routeIds, profileId?, step?,
updatedAt and optional typed `data: DraftData`. `saveDraft` explicitly projects
these fields and the nested form whitelist in `demo/draft-data.ts`; arbitrary form
payloads are not accepted. `safeJson` also strips sensitive property names recursively as defense in
depth. Never place passwords, proxy auth, install tokens, secrets, private keys,
or YAML containing them into persistent demo objects, frontend routes, messages
or diagnostics. Production config/link downloads follow the explicit B07/B08
contracts; their sensitive payloads never enter this demo persistence layer.
`sessionSecrets: Map<string,string>` is memory-only; features must clear their keys
when the relevant workflow ends. It is intentionally separate from workspace and
cleared on demo reset. It is not real authentication.

`useDraft(id, initial: Draft)` returns `{value, dirty, save, discard}`. Saved drafts
restore on refresh by stable ID. Unsaved changes prompt **Save Draft / Discard /
Stay** on route leave; refresh uses the native unsaved-change warning. Save is
explicit; unsaved changes are not silently persisted. Discard restores the last
saved baseline. Use one editor instance per draft ID; feature routes must key or
recreate it when the ID changes. Before subscription → rules, save the subscription
draft, pass draftId and validated returnTo, then return with profileId via the
helper; rehydrate the same draft and update that selection. P07/P08 implement this handoff using separate subscription and profile draft IDs.

`useQueryState<T>()` exposes data/loading/error/queriedAt and run(async query).
It prevents duplicate concurrent starts and retains the previous successful data
on failure. Feature owners supply cancellation and stable error mapping for
specific queries; the generic failure is DEMO_ERROR. `useFormat()` exposes
locale-aware date()/number(), including unknown/null handling.

`useSimulatedTask()` returns state/run(outcome?, delay?)/cancel(). One bounded timer
(maximum 10 seconds), no loop. Cancellation resolves the pending promise false;
completion true only for simulated success. Automatically cancels on route leave
and unmount. Drawers additionally call cancel when show becomes false. A page
leaving only stops UI simulation; it must not present that as real server rollback.
The settings sandbox exercises draft persistence and deterministic task outcomes.

ControllerInfo is the sole caller of existing `getSystem(signal)` (`api.ts`).
Only its explicitly labeled query button starts `/api/v1/system`; it times out at
5 seconds and aborts on unmount. It preserves the last successful snapshot on
failure. No mount hook requests Controller information; offline Controller leaves
the demo usable. Vite's existing proxy remains optional.

## i18n and styling

Every feature exports matching English and Simplified Chinese objects from
`locales/en.ts` and `locales/zh-CN.ts`. `i18n.ts` eager-loads both with Vite glob
into `features.<directory>.*`. Resource sets and interpolation parameters must
match; English fallback is disabled. Translate labels, feedback, errors and aria
text. Product/protocol names, CLI/rule syntax, IDs, group names and user inputs
remain data. Switching language never rewrites entity names or event history.

`locale.ts` normalizes Chinese variants to `zh-CN` and other languages to `en`.
With no saved preference, the first browser language is used. `settings.locale`
is the only saved preference, in the existing workspace namespace. Settings changes
it immediately; saving an unrelated settings group does not establish a preference.
Reset Demo preserves an explicit language choice. Workspace must not import i18n
or Vite glob; i18n observes workspace settings in one direction.

Naive UI `locale/dateLocale`, `useFormat()` Intl date/number output, HTML `lang`
and document title follow the UI locale. The title observes locale and current
route, including initialization and catch-all. Avoid bare `toLocaleString()`.
Use `useDisplay()` for known observation presentation enums while retaining
unknown machine identifiers for inspection. Do not translate stored observations.

`check-i18n.mjs` checks exact key/parameter parity, message compilation, static
calls, dynamic states/validation and locale resolution under the page check lock.
`check-i18n-browser.cjs` optionally checks a running local preview in isolated
contexts. Browser tests that import app modules must reuse the exact loaded Vite
resource URL when HMR timestamps are present, avoiding a second singleton instance.

Shared CSS variables in style.css define color, space, radius; panel/actions,
form-content and table-scroll classes are reusable. At <=760px the sidebar becomes
a Naive drawer; links close it. Tables should use table-scroll locally. Touch
navigation is >=44px; skip link and focus outlines are present. Do not add external
fonts/CDNs or a new UI framework.

## Run, checks and limits

```sh
npm --prefix controller/web ci
npm --prefix controller/web run dev       # 127.0.0.1:5173, Controller optional
npm --prefix controller/web run typecheck
npm --prefix controller/web run check:foundation
npm --prefix controller/web run build     # output remains controller/internal/webui/dist for Go embed
git diff --check
```

Run installations/builds serially on this low-memory host. Fixed Vue Router 4.6.4
is in package.json/package-lock.json. No Go behavior was changed. Generated build
output remains ignored, preserving the Go embed placeholder.

F00 validation records actual checks in the development log. Pure checks cover
19 named entries, query/returnTo, memory-router back navigation, catch-all,
six seed scenarios/references, storage round-trip, corrupt storage, sensitive draft
projection and reset. Memory history tests do not prove browser hash history,
refresh, drawer focus, mobile rendering or observed network traffic. No browser
was available in F00; these still require interactive acceptance after integration.

P01–P10 now implement the frontend layouts, navigation, forms and bounded offline
simulations. Real authentication, APIs, node operations, runtime measurements and
configuration deployment remain future work. See the integration acceptance record
in documents/frontend-delivery/集成验收.md for checks and current limitations.

## Integration review before P01–P10

The integration session re-ran F00 checks and build and expanded the minimal
contract before dispatch. Existing F00 snapshots remain readable; new fields are
optional. Features must supply documented defaults when these are absent.

- `Draft.data.node/route/subscription/profile` holds the respective non-sensitive
  form data. Use the exact exported `DraftData` shape and `useDraft`; arbitrary
  feature payloads are deliberately dropped. Base Draft fields still hold name,
  selected node/route/profile IDs and current step. Step changes should update
  both the draft and URL. Never put secrets into these fields.
- `Node.protocolDefaults` now uses `ProtocolSettings` with optional autoPort,
  listenAddress, portPool and public protocol parameters. It is the only protocol
  defaults source; do not introduce a second protocols collection.
- Optional node fields cover location overrides, versions, snapshots, DNS routing,
  DNS draft, probe endpoint and removal. `targetDns` remains the applied DNS;
  `dnsDraft` is pending change, and `dnsRouting` supplies applied outbound/bootstrap.
- Optional Settings cover all eight settings sections. Defaults remain the design
  values (96h/5min, port pool 20000–29999, 8443/9443, warning logs, 5MiB × 4,
  20MiB total/7 days). Passwords/API keys/local secrets remain sessionSecrets only.
- `RuleLine.type` supports parsed Mihomo rule names as strings. Feature validation
  decides supported syntax and reports unsupported lines; do not silently accept
  arbitrary types. Rules can carry options; profiles support description/sourceText.
- Subscription grouping/client preferences, downloadVersion (a non-sensitive
  demo URL revision), entry cleanup, release stages/times/node scope and detailed
  usage metric fields are available. P07/P09 consume the same shared Release model.
- `domain/groups.ts` exports `exitGroupName(revision)` using stable terminal and
  policy IDs. P07 generates groups and P08 offers targets using this helper. It
  does not validate members or matching policy revisions; callers must do that.
- Egress props/emits are unchanged. P06 may write target drafts to the shared
  targets collection on explicit save and return a policy to the owner; this does
  not publish it. Existing policies remain unchanged until their owner handles the
  policy save and review, especially for shared revisions.
- Query adds node-new.draftId, routes.exitNodeId/protocol/udp and
  profile-new/profile-edit.subscriptionId. Activity uses `tab`, not `view`.
- Storage validation now accepts interface/node-default targets without host/port
  and subscription/node releases without routeId. Required entry.routeId remains
  required. Typed draft data is projected both on save and restore.
- Fresh seeds offer all four direct-node protocol defaults; reverse remains SS
  TCP. Subscription SS entries have isolated listeners/ports. The generic mixed
  group is correctly named All-Proxies. Reset Demo loads these improved seeds;
  existing user-edited demo storage is never silently replaced.

### Parallel implementation and serialized checks

All ten page chats may edit their assigned directories concurrently, against this
frozen contract. P04/P05/P07 may import P06's existing stable drawers immediately;
they must not wait by polling another chat's files. Do not edit a sibling feature.
Missing shared requirements go in the task's delivery report for integration.

Run `bash /root/meshstrata/controller/web/scripts/check-pages.sh` for foundation checks,
typecheck and build. It acquires `.local/frontend-check.lock` with flock, so only
one check/build process runs at a time. Do not launch other npm builds/installers,
package changes or Vite servers concurrently. A check may observe an in-progress
sibling edit: report the exact external error without changing that sibling; final
integration repeats the checks once all feature edits settle.

The page chats do **not** commit, push, stage, revert or clean the shared checkout.
The integration session exclusively handles Git after review. Each page chat
records its own actual checks and issues in `documents/frontend-delivery/Pxx.md`.
This is the selected parallel handoff rule, overriding the ordinary per-chat
commit timing (not the repository requirement to eventually commit and push).

## P01–P10 integration

All ten feature directories now contain working offline pages. Run
`bash controller/web/scripts/check-pages.sh` for foundation, cross-feature rules/allocation,
activity lifecycle, TypeScript and production build checks.

- `Draft.data.egress` explicitly projects non-sensitive drawer fields. Each route
  draft/path/terminal has a separate drawer draft. Authentication is memory-only
  and cleared on save or close. Saving the drawer form differs from returning a
  policy to the route editor for publication review.
- `localClientPaired` requires both the stored preference and the current
  session's secret. A refresh never leaves client actions falsely paired.
- Fixed protocol ports fail on conflict; automatic allocation respects the
  protocol pool. Published snapshots remain usable after a failed edit. Successful
  route paths leave the pending draft; failed paths remain for retry.
- Node Default clears the policy ID on a route. Custom policies are saved as
  independent drafts to protect existing published revisions. Shared batch policy
  updates are visibly unavailable until a coordinated publication contract exists.
- Rule targets include published route names and valid groups. Attached DomainSets
  generate both RULE-SET entries before MATCH and DNS policy mappings. Configuration
  previews contain credential placeholders and are not deployable configurations.
- Activity retries deliberately update task records only; the page explains this.
  They do not reconstruct previous route revisions or free referenced resources.
  Pending cleanup and offline confirmations remain explicit.

## Network regulation preferences (2026-11-11)

`AccessEnvironment` now uses `strong_regulation` / `weak_regulation`. The UI says
Strong regulation / Weak regulation, independently of geographic location.
New routes inherit the Settings client preference (weak by default); per-draft
overrides and UDP controls are under collapsed Recommendation preferences.
The first-hop protocol suggestion uses this value; selected listeners and published
paths are not rewritten. Measurement samples retain this scope. Node labels are
separate metadata and never inferred from country/IP.

`domain/access-environment.ts` converts legacy geographic values in saved snapshots
and filter links, preserving data and nested editor drafts. Internal field names
remain `environment` for compatibility. `check-foundation.mjs`, `check-flows.mjs`
and the optional `check-regulation-browser.cjs` cover this behavior.


## B00 server data boundary (2026-11-12)

`src/data/contracts.ts` declares separate wire and safe page projections;
`src/data/live.ts` exports an inert, explicitly constructed adapter with injected
fetch, AbortSignal, same-origin session credentials, no-store and redirect rejection.
`src/data/demo.ts` accepts an explicit read source, never imports live transport and
rejects unsupported operations. No page imports these adapters, no global mode
switch is enabled and no automatic business request is added. Existing demo
commands, saved drafts, bilingual resources and explicit `src/api.ts` system query
remain in place.

Wire names are snake_case; projection is explicit: `updated_at` → `updatedAt`,
`control_address` → `controlAddress`, nullable `proxy_address` → optional `address`,
`connection_mode: reverse_tunnel` → `mode: reverse`, and `target_dns_revision` →
`targetDnsRevision`. This summary is not a full demo Node; do not cast server JSON
to Workspace or fill missing live fields from seeds. Task node results retain
independent applied/verification/rollback/cleanup. Measurement null remains null.
`Problem.fields[].path` is a JSON pointer; feature form adapters map it to local
field names without logging arbitrary server parameters. Revisions are positive
safe integers, mutation preconditions and idempotency keys are explicit, and 409
must preserve the unsaved draft.

Only `/api/v1/system` currently exists. Reserved business paths return 404; live
transport preserves stable error codes and current_revision, rejects malformed
responses, and never converts missing APIs into empty success or demo fallback.
B09–B11 implement feature adapters against completed endpoints; the independent
integration session owns global mode selection, authentication gating, common
models and router/i18n changes. Demo remains separately selectable without using
production storage. See [the server contract](../api/CONTRACT.md) and
[stage ownership](../../documents/Meshstrata_剩余开发流程_v1.0.md).

Administrator cookies, download-only bearer token, TLS enrollment body token and
mTLS node control are separate trust domains. Administrator/enrollment/proxy/DNS
credentials and local Mihomo secrets must never enter ordinary URLs, localStorage
or drafts. Dedicated subscription capability links follow the I00 contract below;
B08 must prove ordinary Copy URL import with the pinned Linux Mihomo client. Local
Mihomo pairing secret remains browser memory only and never reaches Controller.

## Subscription Copy URL contract (I00; B08/B11 implement later)

The standard import is the HTTPS resource capability
`/subscriptions/v1/config/{token}`. Its dedicated random download-only token is
allowed in that resource URL; custom Authorization headers are optional. It grants
only one subscription's download and never administrator or proxy authority.
Ordinary list/detail DTOs exclude both token and URL. After refresh, explicit Copy
URL calls administrator + Origin/CSRF protected
`POST /api/v1/subscriptions/{subscription_id}/download-link`, returning
`SubscriptionDownloadLink`. B08/010 stores a recoverable encrypted token reference
through B01 in addition to its verification hash; copying again must not reset it.

Hold the response in memory only through copy/manual fallback, then clear it on
completion/leave. Never include it in frontend routes, drafts, exported diagnostics,
errors, analytics or task evidence. All link/download responses including errors
are no-store/no-referrer, and must never redirect. Downloads check expiry/revocation
every time; reset/delete invalidates old links without changing still-valid proxy
identities. Passwords, cookies, enrollment tokens, DNS/proxy credentials, node keys
and local Mihomo secrets remain forbidden in ordinary URLs. No page layout or live
mode change is part of I00; all these business routes remain unregistered.

## I03-C ordinary secure composition (2026-11-19)

The earlier reserved-only statements describe the B00/I03-B baseline. Explicit
`secure.enable_v2=true` now installs the administrative business APIs listed in
[OpenAPI](../api/openapi.json). Development HTTP and secure V1 configuration keep
their prior routes. The frontend remains demo-only; these wire declarations do
not enable the live adapter or issue background requests.

B09 owns node preparation/observations and egress target/policy feature adapters;
B10 owns route draft/validate/publish/history and rule profile/domain-set adapters;
B11 owns subscription config/preview/renew/revoke/reset, task/cleanup polling and
explicit Copy URL. All use administrator cookies; every write-like POST, PUT,
PATCH or DELETE requires Origin, CSRF and the documented Mutation. Copy URL is
an explicit sensitive read POST with administrator/Origin/CSRF, without Mutation.

New catalog lists and references use `{items,next_cursor}` with opaque scoped
cursors and limits 1–200 (default 50). Route history pages descend by revision.
Keep the returned full Pin; draft `pin` and confirmed `published` have different
digests. A publication returns a task, and confirmation requires actual node
results plus route/subscription reconciliation. A 202 never means Verified.
Source diagnostics include JSON pointer and source line/column. A 409 must keep
the local draft and current_revision, and retries must reuse the original body
and idempotency key. Do not invent empty successful data for an unavailable API.

Ordinary subscription DTOs exclude token/URL and proxy secrets; entries include
only this subscription's public ingress and fixed route Pin. Preferences choose
stable entry IDs. On initial creation `initial_selections` resolves a reviewed
route ID to its newly allocated entry ID. Explicit `rule-profile` adopts a new
profile Pin while retaining route/entry identities; editing the catalog alone
does not move existing subscriptions. Full `/subscriptions/v1/config/{token}`
and independent `/subscriptions/v1/provider/{token}` outputs are different
resources. Provider output contains only proxies. Sensitive responses remain in
memory through the user action and never enter drafts/storage/diagnostics.

Preparation is reviewed desired state. It is not an observation of a host:
capabilities remain unavailable until an authenticated Agent measures the actual
kernel, material references, interfaces and sockets. The Agent's local approved
configuration bounds every request. Active-listener DNS changes and removal of
in-use socket specifications currently return DEPENDENCY_IN_USE; drain and
recreate reviewed identities before changing that configuration. Egress detail
observations explicitly scope success to a fresh TCP canary. Business UDP stays
not_checked. Operations are bounded to 1024 in a subscription detail, preparation
dependencies to 201; neither is an unlimited history API.

R03 observation compatibility: preparation/target validation still returns
202/pending without claiming verified evidence. A 409 `OBSERVATION_BUSY` means
one observation is outstanding for that node; `OBSERVATION_BACKOFF` means the
same failed node/DNS/target binding is waiting for its bounded retry. Preserve
pins/CAS and use a bounded retry, then read the current observation DTO. These
add safe error codes without changing DTO shapes. The opt-in control extension
`meshstrata.control.v2.observation-status` is between Controller and Agent;
frontend clients do not send it. V1 and base V2 remain supported. Frontend mode
remains demo; no live UI phase is enabled by R03.

## I04-P1 shared live foundation (2026-11-26)

This section supersedes earlier B00 four-method transport and I03-C ownership
statements. It does **not** enable business pages. The shipped `main.ts` still
installs `createWorkspaceContext()` and all 19 prototype routes remain demo.
`AppLayout` mounts `DemoLayout` only in demo; live renders `LiveUnavailable` and
the router redirects to its shared route before loading an unimplemented feature.
No LoginPage is converted to real login in P1. No automatic auth/bootstrap/network
query is added. Only explicit `ControllerInfo` can query system in demo.

### Actual imports and composition

- `data/http.ts`: `createHTTP(options?: HTTPOptions): ApiClient`, `Request<T>`,
  `Method`. `request<T>(input: Request<T>): Promise<T>`, `generation`, `signal`,
  `invalidate()`. One injectable fetch boundary; `api.ts:getSystem` uses it too.
  Paths are controlled relative `/api/v1/` resources, queries only cursor/limit/
  node_id, no arbitrary origins, traversal, credentials or fragments. Ordinary
  calls use credentials same-origin, no-store, redirect:error, no-referrer and
  AbortSignal. JSON responses accept 200/202 by default; explicit empty accepts
  only 204 without parsing JSON. Each action chooses its decoder; 202 is not a
  generic Task. Bootstrap initialization is deliberately outside this client.
- `data/errors.ts`: `APIError` holds safe `problem/status/issues/retryAfterMs`,
  a `failure` classification and a code-only JSON projection. Decoder drops
  arbitrary params, unknown fields and non-schema diagnostic paths. Never log
  request/URL/body/raw response/error cause, including sensitive-action failures.
  401 expires one session generation; 403 retains it; 409 keeps CAS/current_revision;
  429 exposes bounded Retry-After, 501 means unavailable. A network-lost write is
  `OUTCOME_UNKNOWN`; no automatic retry. Cancellation/stale generations never
  commit data. Missing APIs never become empty success or demo data.
- `data/session.ts`: `createSession(api)` implements `restore(signal)`,
  `login(username,password,signal)`, `logout(signal)`,
  `changePassword(currentPassword,newPassword,signal)`, `clear()` and a readonly
  `state` ref (`unknown/anonymous/authenticated` with username/expiresAt only).
  `csrfToken/unauthorized` are transport wiring hooks, not feature persistence.
  Login204 then GET session obtains CSRF; each write reads the current token.
  Password success and uncertain network outcome clear local authority; logout
  clears even on failure, and failure still rejects. Restore and concurrent401
  deduplicate; expiry cancels active requests. No credentials or session state
  enter storage. A 401 never means uninitialized; initialization stays local-proof
  protected. B09 uses `safeReturnTo` before navigating after login.
- `data/context.ts`: `createLiveContext({fetcher?,storage?})` is inert. Explicitly
  restore/login, then `refreshCapabilities(signal)` and `services()`.
  `LiveServices={api,read,session,capabilities}` is the common input type for future
  private `createB09(services)`, `createB10(services)`, `createB11(services)`;
  these private factories do not exist yet. `createFoundationExample(services)`
  is a compiled actual consumer. `createDemoContext(drafts?)` has api/read/session
  null; `app/demo-context.ts` alone bridges existing demo storage.
  `app/context.ts:useAppContext()/replaceAppContext(next)` manage injection;
  callers resolve dirty forms **before** replacement. Replacement disposes prior
  context and remounts the layout; no UI mode switch is exposed.
- `data/live.ts:createLiveData(api)` retains listNodes/getNode/renameNode/getTask.
  Central migration: renameNode is now `(id,name,mutation,signal)`, with no manual
  csrf argument; construction accepts the common `ApiClient`, not a second fetch.
  No feature used the former signature. Demo's four-method read adapter remains.

### Installed APIs and disabled journeys

`GET /api/v1/capabilities` is Guard.Read protected, no-store/no-referrer, only
registered by ordinary secure composition. Its version is
`meshstrata.frontend.v1`; instance_id is the actual SQLite instance. `api` has
`auth/nodes/tasks` for secure V1; `preparation/routes/catalog/egress/subscriptions`
only with secure.enable_v2. Development HTTP has no capability handler. A system
200 proves no business capability. These flags describe installed APIs, not
finished pages or host/runtime verification. `requireCapability(services,key)`
rejects unavailable use with 501.

`journeys.node_setup/dual_reality/cleanup_status/bounded_logs` are explicitly
`unavailable`, projected to false `nodeSetup/dualReality/cleanupStatus/boundedLogs`.
No routePublish acceptance flag is inferred: installed routes may be developed,
but release/cleanup signoff retains T03-R06/D07 restrictions. Current A complete
positive history and older B positive history do not sign off D's missing final
history or persistent egress-failure same-intent recovery. P1 does not modify
retirement, runtime execution or network-test scope.

### Read DTOs, pins, actions and lifecycle

`data/read.ts:createSharedRead(api)` exports actual nodes/node/enrollment/
preparation, routes/route/routeHistory, profiles/profile, domainSets/domainSet,
egressTargets/egressPolicies/egressTarget/egressPolicy, subscriptions/subscription,
tasks/task and paginated references(resource,id,query,signal). All other methods
have the `(id?,query?,signal)` signatures in source; lists never report a total.
No private feature adapter or demo Workspace is imported. Call details for fields
not in lists. All `data/decoder.ts` families are runtime projections, not casts.
Pin objects are frozen; route list omits hops, unpublished is null, draft endpoint
port=0 is legitimate; subscription public port absent remains absent.

`newMutation(expectedRevision)` validates 0 for create and positive safe revision
for edit and generates one crypto UUID key. `mutationIntent(api,request)` snapshots
and freezes method/path/body/key/decoder in the current session generation and
returns `execute(signal)`. Lost-response replay calls the same execute; edits
create a separately reviewed intent. It never upgrades a Pin/CAS or creates a new
Task automatically, rejects cross-session replay and excludes non-persistent
observe/validate/preview/download/auth/enrollment/credential actions. The intent
is memory-only and its JSON projection omits body. `immutablePin` and
`task-references.samePin` support exact dependency checks.

`operations.createCursorPages()` keeps returned opaque cursors untouched in an
in-memory back stack; refresh/reset begins at page1. `pollUntil({signal,query,done,
budgetMs,intervalMs?,maxAttempts?,retryObservationAdmission?})` is bounded to120s/
100attempts, cancels waiting and active queries, rejects POLL_EXPIRED, and only
optionally retries409 OBSERVATION_BUSY/BACKOFF/UNAVAILABLE within the same budget.
Observation request_id is not a durable Task. Pass a scope bound to the current
context signal. `useAuthScope()` binds leave/unmount/mode lifetime and is required for auth
transitions (login invalidates the old session signal itself). Normal
`useRequestScope()` cancels on unmount/leave/session/mode;
`useLiveQuery<T>()` explicitly runs a query, preserves a previous success on
failure, discards old responses and exposes only safe errors. Leaving never
sends server Task cancel. Returning may explicitly GET the known Task.

`task-references.ts:createTaskReferences()` remembers an actual task-response
source link in memory; no source type is guessed from subject.id.
`taskLocation(taskID)` uses the existing release-detail parameter. Unproven
sources remain an unlinked public subject. This registry clears on session
invalidation; it is not a fabricated activity/events API.

### Drafts, locale and sensitive responses

`useDraft` gets its DraftStore from AppContext, preserving demo dirty/Save/Discard/
Stay/reset behavior. Live storage is optional and only exists after auth and
capability instance binding. Namespace is
`meshstrata.drafts.v1.live.<instance>.<public username>.<draftID>`; it never reads
demo snapshots. The current live whitelist is intentionally flat: id/feature/name/
nodeIds/routeIds/objectId/profileId/step/updatedAt. Unsupported data fields reject
DRAFT_FIELD_UNSUPPORTED; sensitive keys, capability URLs, PEM and full config YAML
reject SENSITIVE_DRAFT_REJECTED. No silent form save of fields that are discarded.
A store captured before logout/mode/session expiry rejects DRAFT_SCOPE_EXPIRED.
Richer safe form projections require one reviewed shared extension, not feature
localStorage calls. UI locale is the independent `meshstrata.ui.v1` preference
(`preferences.ts:uiLocale/setUILocale`); demo boot adopts legacy preference and
bridges legacy demo locale changes. i18n has no demo-workspace import and language
is never a fake server Settings save. Existing demo drafts remain untouched.

`decoder.downloadLink(trustedPublicOrigin)` validates the explicit POST response
as HTTPS/same configured public origin/exact config capability path; it never
trusts an origin supplied by that response. Public download origin comes from
trusted deployment configuration, not a system inference. B11 holds the URL only
through copy/manual fallback and clears on completion/leave/logout. Full YAML/
provider export is not implemented by P1's JSON/empty transport: any extension
must stay in the sole shared transport and be reviewed serially, with no second
feature fetch. No sensitive link/YAML is part of SharedRead or draft storage.

### Quick setup and next owners

`quick-setup.ts` declares the Q1 public choices/plan/status/PreparedRealityHop/
DualRealityChoices and an actual throwing disabled gate; it makes no setup HTTP
call. Follow [I04-Q1-spec](../../documents/backend-delivery/I04-Q1-spec.md), all
new setup endpoints/CLI/control messages are **not implemented**. Importantly,
route hop.node_config is the selected SocketSpec Pin (same as socket), not a
nodeID/revision or artifact Pin (`routes/review.go` checks exact socket Pin).
Node Default still requires actual node_default target Pin and single-MATCH
policy Pin; default Profile requires real POST and returned Pin. No seeds, empty
egress, implicit third-party DNS or user-rule overwrite. Keep generated tun
options; platform-specific TUN coverage is tested separately.

B09 exclusively owns auth/nodes/node-detail/settings + data/b09; B10 owns routes/
route-editor/egress + data/b10; B11 owns subscriptions/rule-profiles/activity/
overview + data/b11. Shared imports above are frozen; feature owners do not change
shared context/HTTP/DTO/router/i18n/API/Go/SQL/Git. Q1+B10+B11 may proceed together;
B09's setup flow waits for Q1's actual endpoints. At most three business chats.
The first client acceptance is standard HTTPS full subscription loaded and
forwarded by an actual recorded Mihomo version/mode, with no prerequisite GUI
brand/OS or GUI URL-import requirement. This does not promise all older cores or
all OS TUN behavior. Existing v1.19.33 evidence used explicit/TUN-off core mode;
continuous dual REALITY and actual domestic network behavior remain unverified.

Validation: `scripts/check-pages.sh` includes runtime data tests and independent
`check-live-boundary.mjs`; opt-in `MESHSTRATA_I04_ADAPTER=1 go test -p1
./controller/internal/controller` runs the real loopback TLS/SQLite/Node adapter
closure. Exact evidence, candidate hashes and limits: [I04-P1](../../documents/backend-delivery/I04-P1.md).

## I04-Q1-A共享增量（2026-11-27）

P1所有public signatures保留，默认capabilities v1投影不变；全局live仍gate。`data/quick-setup.ts`新增真实`createQuickSetup(services:LiveServices)`：`discover(signal)`显式frontend.v2发现；`status(nodeId,signal)`读当前状态；`planIntent(nodeId,choices,mutation,signal)`和`applyIntent(nodeId,plan,report,mutation,signal)`返回原body/key可重放intent，调用`.execute(signal)`。没有网络发生在factory构建时。新增安全`decodeSetupChoices/Plan/Status/Capabilities`逐字段丢额外秘密，严格类型/enum与ready完整Pin交叉校验，不能cast demo。

核心API已安装（v2的`setup.api_installed=true`），完整安装旅程未完成（`setup.installer='unavailable'`、四journeys仍unavailable、`quickSetupAvailable=false`）。不要以P1的`requireQuickSetup()`放行完整旅程；显式核心消费者调用factory真实API，不用假501屏蔽它。HTTP唯一transport仅兼容新增三个setup action及精确v2发现query，未扩全文导出。

HTTP plan200/get200/apply202；apply不是Task，重放保存原observing结果，当前ready须GET。B09先读当前node_revision；enrollment材料重签等推进revision后旧plan显式stale，需要用户重新认可同choices+新mutation，身份/本地私钥复用，不手改数字。409真实处理，不自动CAS重试；丢响应仅精确原body/key重放。apply后使用已有observe admission与预算poll；离页取消跟踪不取消后台任务。

`SetupStatusWire.prepared`仅ready非null；hop的node_config/socket都是同一完整SocketSpec Pin，dns也是完整Pin，含实际dial_ip；endpoint.port=0仍是池意向。节点revision、计划/期望/观察失效撤销ready投影，旧线路Pin不升级。错误：REVISION_CONFLICT/current_revision、IDEMPOTENCY_CONFLICT、DEPENDENCY_IN_USE、SETUP_PLAN_STALE、SETUP_REPORT_MISMATCH、LOCAL_POLICY_DENIED403、SETUP_UNSUPPORTED501、SETUP_UNAVAILABLE503。B10本批仍只消费固定P1，不依赖此增量。B11仅Copy URL；full YAML统一transport留后续。A的CLI仅受信本地配置/二进制，真实安装与正式Ubuntu/systemd+Alpine/OpenRC服务待Q1-B，B09页面与I04/T04仍需独立接入/验收。

## B16 Activity 中的 Agent 日志

正式 Activity 的 Logs 页先读取管理节点列表。管理员选中节点并提交行数和字节数后，页面才发出一次 `POST /api/v1/nodes/{node_id}/logs/tail`。响应中的 `node_id` 须与请求一致，空记录、范围截断和跳过的坏行分别展示。切换选中节点、修改上限或离开页面会取消当前等待。记录属于本次页面查询，在内存中展示。v1/v2 的 `boundedLogs` 仍保留完整日志旅程的旧语义，单节点日志能力由真实响应判断。[请求和错误契约](../api/CONTRACT.md#b16-节点-agent-日志尾部)
