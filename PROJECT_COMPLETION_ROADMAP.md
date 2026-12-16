# BizzGrowthAI Project Completion Roadmap

**Last updated:** 2026-12-15  
**Project root:** `D:\Projects\BizzGrowthAI`  
**Current phase/step:** Demo workspace restored and live workflows exercised; backend/Assistant synchronization remains blocked
**Next action:** Resume only when the running backend's owning terminal/process context is available. The workspace shell cannot resolve the port 8000 listener and its health request times out; do not start a duplicate service.

This document is the persistent project handoff. Every coding agent must read it before changing the project and update the handoff section after each implementation step. Treat test outcomes described as historical as historical; rerun checks before claiming a fresh pass.

### Authentication experience and startup follow-up — 2026-12-16

- **Registration flow:** New accounts validate required fields and 8–128 character passwords; the backend creates the user and secure session before scheduling the existing owner-scoped demo seed after the response. The seed worker uses an independent SQLAlchemy session, rolls back and logs failures, and closes the session in `finally`, so large demo imports do not hold signup open.
- **Session UX:** The registration-first auth page supports login switching, inline validation, password visibility, duplicate-submit prevention, backend-specific errors, session confirmation, and retryable session/network failures. Protected content remains gated until `/auth/me` confirms the session; unauthenticated users return to the auth screen.
- **Production policy:** The production API fallback remains `https://bizzgrowthai-backend.onrender.com/api`; requests include credentials. Session cookies remain host-only, HttpOnly, Secure in production, `SameSite=None`, and `Path=/`; CORS retains exact trusted origins and credential support. No authentication bypass or mock session was added.
- **Startup behavior:** Database initialization and optional demo/model work remain off the ASGI startup critical path. Non-health API requests report retryable `503` until schema readiness; startup worker sessions are rolled back on failure and closed in `finally`.
- **Responsive layout:** Decorative elements are bounded to the auth page so a 375px viewport has no horizontal page or auth-container overflow.
- **Production verification:** Render `/api/health` returned **200**. Unauthenticated `/api/auth/me` returned **401** with `Access-Control-Allow-Credentials: true` and the exact allowed origin for both the production Vercel URL and the configured preview URL; the login preflight returned **200** with credentials enabled. No account was created and no credentials were supplied, so production registration/login, secure cookie persistence in a browser, and deployment of these current uncommitted changes remain **NOT VERIFIED**.
- **Validation:** From `backend`, `.venv\Scripts\python.exe -m pytest tests\test_auth.py::test_register_login_me_and_logout tests\test_auth.py::test_login_rejects_invalid_credentials_and_duplicate_registration tests\test_auth.py::test_registration_rejects_short_password_without_echoing_it tests\test_auth.py::test_logout_clears_an_invalid_session_cookie tests\test_auth.py::test_cookie_attributes_are_secure_and_auth_responses_do_not_expose_tokens tests\test_auth.py::test_registration_demo_seed_closes_its_session_after_failure -q` — **6 passed**. From `backend`, `.venv\Scripts\python.exe -m pytest tests\test_startup.py -q` — **6 passed**. Frontend auth tests — **9 passed**. `npm run lint`, `npx tsc --noEmit`, and `npm run build` — passed.
- **Full frontend suite:** **56 passed, 15 failed**. All 15 failures are existing `Campaign Images in Campaigns` tests whose `selectCampaign` helper matches multiple buttons named `/FreshBite launch/` (history, activate, and delete controls). The auth changes do not touch that helper or campaign behavior; this unrelated test issue was not changed.

### Live demo workspace verification — 2026-12-15

- **Dataset selection root cause:** The populated `Demo Business Dataset` (dataset/version 13, ready) was inactive while `Imported Dataset` (dataset/version 5) was active. Activated the existing demo version through the app's activation endpoint; the imported dataset and its records were preserved and are now inactive.
- **Live dashboard after activation:** Revenue `$40,509.00`; leads `15,045` initially and `15,046` after creating one synthetic lead; customers `8,420`; conversion `40.01%`; active campaigns `7` initially and `8` after activation of a generated campaign; pending follow-ups `131`. The dashboard charts and DEMO DATA badge loaded.
- **Lead workflow:** Created and edited `Demo QA Lead 20261215`; the updated record remained visible and the lead total increased by exactly one.
- **Follow-up workflow:** Created a reminder linked to the synthetic lead and marked it completed. The dashboard returned to 131 pending follow-ups.
- **Campaign workflow:** Generated and activated `Demo QA Campaign 20261215`. It was saved as a draft before activation; no external publishing occurred.
- **Social Planner:** Generated and saved Instagram and Facebook drafts. Both remained visible after a page refresh; neither was published.
- **Customers/Data:** The Customers screen showed the active dataset's 8,420 customers and segment counts. Updated customer-scope labels to refer to the active dataset rather than "non-demo" records. The Data screen showed `Demo Business Dataset · Active`; a read-only detail check confirmed the prior imported dataset still exists and is inactive.
- **Assistant blocker:** The live business-data Assistant still returned the obsolete response, “Only imported, non-demo records are searchable,” after the demo dataset was activated. The workspace source already includes the demo-context fix, and focused regression tests pass. The live `/api/datasets` list also omits `is_demo`, unlike the current route source, confirming the backend serving the browser is stale.
- **Backend synchronization blocker:** The app API responds from the authenticated browser, but the workspace shell's health request to port 8000 times out and its reported listener PID cannot be resolved to a local process. No process was stopped and no duplicate backend was started. Live Assistant/data-query behavior remains unverified against the latest source.
- **Focused checks:** Three demo analytics/Assistant/Groq-context tests passed; one empty-customer recommendation test passed; two focused frontend customer-label tests passed. One Starlette/httpx deprecation warning remains.
- **Scope/safety:** No import was run, no dataset or business records were deleted, the existing imported dataset was preserved, and all generated social content remained drafts.

### Security remediation progress — 2026-12-15

- **Audit evidence:** No separate final security-audit report was present in the workspace. The roadmap records unauthenticated business APIs and incomplete per-user ownership as unresolved release limitations.
- **Phase 1, Task 1 — API authentication gate:** Shared authentication dependencies protect business, data, analytics, AI, image, ML, and seed-status routes. Health and account registration/login/session endpoints remain public by design.
- **Phase 1, Task 2 — ownership isolation:** Added nullable `owner_id` foreign keys and indexes to 17 business, dataset, import, image, and ML tables. New records inherit the authenticated owner. ORM SELECT/UPDATE/DELETE operations are scoped to that user. Queries for rows with `owner_id IS NULL` remain inaccessible to authenticated users.
- **Legacy-data blocker:** Existing rows have no verified user/account mapping. The migration preserves them with `owner_id=NULL`; automatically assigning them to the first/new user would risk disclosure. A trusted ownership mapping or explicit legacy-claim policy is required before any backfill.
- **Regression coverage:** Tests verify missing/invalid-session rejection; cross-user read/update/delete isolation for leads and core resources; campaign/social image-parent access; dataset, import, and ML isolation; and legacy-row preservation.
- **Migration coverage:** An existing-schema simulation verifies owner columns/indexes are added without changing a legacy row or assigning guessed ownership.
- **Phase 1, Task 4 — session/cookie security:** Session lookup accepts the HttpOnly cookie only; auth JSON no longer returns the raw session token. Cookies are host-only, HttpOnly, SameSite=Lax, path `/`, and expire after the same 24-hour lifetime as server sessions. The `Secure` flag defaults on outside development/test, explicit invalid values fail configuration, and auth responses are non-cacheable. Deployment assumptions and the development-only HTTP override are documented.
- **Backend validation:** `python -m pytest tests/test_auth.py tests/test_api.py tests/test_analytics.py tests/test_analytics_api.py tests/test_customer_recommendations.py tests/test_phase11_tasks.py -q` — **67 passed**.
- **Phase 1, Task 3 — frontend authentication initialization:** Removed the hardcoded authenticated state. The app now verifies `/auth/me`, gates protected screens/API loads until verification succeeds, displays the authenticated user's identity, confirms login with `/auth/me`, handles expired sessions, and reports initialization errors with retry. Shared API, binary image, and import requests transmit cookies. The development API default uses `localhost` so the frontend/backend default origins are same-site.
- **Phase 1, Task 4 — frontend session/API integration:** Initial session verification performs state updates only after the asynchronous `/auth/me` response; retries and expired sessions preserve the loading/unauthenticated/error UX. Shared and binary/import API requests use credentials.
- **Frontend validation:** `npm run test -- src/app/page.test.tsx` — **59 passed**; `npm run lint` — passed; `npx tsc --noEmit` — passed.
- **Phase 1, Task 5 — sensitive provider/ML operations:** Added regression coverage showing anonymous Groq generation (campaign, assistant, follow-up, customer recommendations), Cloudflare image generation, and ML training requests are rejected before provider/workflow functions execute. Request models already bound and validate generation inputs; existing provider and input-validation behavior remains in place.
- **Task 5 validation:** Focused backend security/API suite — **68 passed**; anonymous provider-call spy was never invoked.
- **Phase 2, Task 6 — seed/public endpoint protection:** Removed the HTTP seed mutation route because no administrator role exists; startup seeding remains internal. Seed status now requires authentication and ORM ownership scoping restricts counts to the signed-in user's records. Health and auth lifecycle endpoints remain intentionally public.
- **Task 6 validation:** `python -m pytest tests/test_auth.py tests/test_api.py -q` — **16 passed**, including anonymous rejection, disabled seed mutation, and two-owner/unassigned count isolation.
- **Phase 2, Task 7 — core business ownership:** Regression coverage now verifies cross-user list/read/update/delete denial for Leads, Customers, Products, Campaigns, Follow-ups, Social Posts, Conversations, and Settings. Image child lookups are also denied when their parent belongs to another user.
- **Task 7 validation:** `python -m pytest tests/test_auth.py::test_cross_user_crud_isolation_for_business_resource_families -q` — **1 passed** across the resource families.
- **Phase 2, Task 8 — dataset/import/EDA/ML isolation:** Dataset, import batch, source row, audit, and workflow records use owner scoping. ML model state is now separated by authenticated owner and dataset version instead of sharing the process-wide model with protected requests. Active/explicit dataset versions are resolved within owner scope; training and scoring queries are constrained to the selected version, and foreign-owner version requests return not-found.
- **Task 8 validation:** `python -m pytest tests/test_auth.py tests/test_api.py tests/test_analytics.py tests/test_analytics_api.py tests/test_customer_recommendations.py tests/test_phase11_tasks.py tests/test_lead_scoring.py -q` — **73 passed**, including owner-specific ML readiness, cross-owner dataset training denial, and distinct owner/version model states.
- **Phase 2, Task 9 — follow-ups/campaigns/images:** Cross-user CRUD tests cover follow-ups and campaigns; campaign content regeneration, image generation, preview/download, regeneration, deletion, and Social Planner image actions are denied for another user's parent resource. Provider spies confirm foreign-owner generation does not invoke Groq/Cloudflare functions.
- **Task 9 validation:** `python -m pytest tests/test_auth.py::test_campaign_and_social_images_are_private_for_preview_and_mutation -q` — **1 passed** for all campaign/social image and campaign regeneration access attempts.
- **Phase 2, Task 10 — social posts:** Social-post list/read/update/delete is owner-scoped. Cross-user attempts to generate, preview, select, or delete attached images are denied; Cloudflare image generation is not invoked for another user's post.
- **Task 10 validation:** `python -m pytest tests/test_auth.py::test_cross_user_crud_isolation_for_business_resource_families tests/test_auth.py::test_campaign_and_social_images_are_private_for_preview_and_mutation -q` — **2 passed**.
- **Phase 2, Task 11 — AI assistant/Groq:** Assistant thread listing, history, regeneration, and continuation requests are scoped to the owner. A foreign-owner thread ID returns 404 before Groq is invoked. Anonymous Groq generation is also covered by Task 5; Groq remains the configured text provider.
- **Task 11 validation:** `python -m pytest tests/test_auth.py::test_assistant_thread_history_and_generation_are_owner_scoped -q` — **1 passed**; provider spy was not invoked.
- **Phase 2, Task 12 — analytics isolation:** All dashboard/domain aggregates run against authenticated ORM-scoped data; customer recommendation context is generated only from the caller's records. An unassigned legacy record and another owner's business records do not affect counts or provider context.
- **Task 12 validation:** `python -m pytest tests/test_auth.py::test_analytics_and_recommendation_context_only_use_the_authenticated_owner -q` — **1 passed**.
- **Phase 2, Task 13 — dataset integrity/duplicate isolation:** Duplicate checks already use owner-scoped ORM queries; regression confirms another user's matching lead is not reported as a duplicate. Import idempotency keys are hashed with the owner identity in the existing unique column while API retry semantics remain unchanged and legacy same-owner raw keys remain accepted. Import previews no longer displace the active dataset; confirmation switches to the completed dataset, and activation/restore select the correct ready version.
- **Task 13 validation:** `python -m pytest tests/test_auth.py tests/test_phase11_tasks.py -q` — **38 passed**, including cross-user duplicate/idempotency and preview/confirm/archive/restore active-state checks.
- **Phase 2, Task 14 — import/file security:** Import request bodies are size-limited during streaming. XLSX parsing rejects multiple sheets rather than silently dropping data; it also rejects entity declarations, encrypted/unsupported compression, duplicate ZIP entries, unsafe paths, formulas, macros, external links, and oversized packages. Original upload bytes are not retained, and import metadata/source rows remain owner-scoped.
- **Task 14 validation:** `python -m pytest tests/test_phase11_tasks.py tests/test_auth.py::test_import_duplicate_detection_and_idempotency_are_owner_scoped tests/test_auth.py::test_dataset_import_and_ml_records_are_scoped_to_the_owner -q` — **25 passed**, including the 10 MB streaming limit, XLSX protections, owner-private imports, and dataset access.
- **Phase 2, Task 15 — security/migration regression matrix:** Coverage includes anonymous/invalid sessions, cross-user reads/updates/deletes, owner assignment, cookie lifecycle and deployment policy, provider call prevention, assistant history, analytics context, imported dataset/ML isolation, idempotency, and schema migration preservation of legacy user/business rows.
- **Task 15 validation:** `python -m pytest tests/test_auth.py tests/test_phase11_tasks.py tests/test_import_metadata.py -q` — **45 passed**.
- **Phase 2, Task 16 — frontend session/API integration:** Audited all frontend fetch paths: shared API requests, binary image requests, import preview/confirmation, login, and `/auth/me` include cookies. Protected screens and data loading remain gated on backend session verification; 401 responses clear the authenticated UI. Login is confirmed by rechecking `/auth/me`.
- **Task 16 validation:** `npm run test -- src/app/page.test.tsx` — **59 passed**; `npm run lint` — passed; `npx tsc --noEmit` — passed.
- **Phase 3 — final verification:** `backend\.venv\Scripts\python.exe -m pytest -q` — **302 passed**, with 2 Starlette/FastAPI deprecation warnings. Full frontend `npm run test` — **59 passed**. `npm run lint` — passed. `npx tsc --noEmit` — passed. `npm run build` — passed; Next emitted the existing parent-lockfile warning and Node 24 worker-thread risk warning. The full backend run includes `test_owner_migration_preserves_legacy_rows_without_guessing_ownership`.
- **Final status:** All enumerated Critical and High tasks (Phase 1 Tasks 1–5 and Phase 2 Tasks 6–16) are implemented and verified. Critical/High regression, migration, ownership, authentication, and provider-prevention checks passed. Legacy ownership backfill remains blocked for lack of a trusted ownership mapping; no rows were assigned speculatively. Medium/Low findings were not started. No live Groq call or real-browser security verification is claimed.

## 1. Project overview

BizzGrowthAI is a Next.js/React business-growth application backed by a FastAPI service, SQLAlchemy database, Groq text-generation integration, and Cloudflare Workers AI image generation. It currently combines persisted business resources and AI workflows with demo-seeded content and several demo-only UI sections. The long-term requirement is that all production-facing business information and AI recommendations be grounded in the user's validated uploaded dataset.

Additional development budget is ₹0. No paid subscriptions, APIs, service upgrades, or paid fallbacks may be introduced. Keep Groq as the text provider and Cloudflare Workers AI as the image provider. Do not add Ollama. Social media functionality is internal planning only; posts must not be published or sent automatically.

## 2. Source-audited architecture

### Frontend

- Next.js App Router application under `frontend/src/app/`; application sections are composed in the large client-side `frontend/src/app/page.tsx`, with global responsive styling in `frontend/src/app/globals.css`.
- Navigation is state-driven, with desktop sidebar and mobile bottom navigation. Current sections include Today, Leads, Follow-ups, Customers, Campaigns, Social Planner, Assistant, and Data.
- The frontend calls the backend using a shared `apiRequest` helper and `NEXT_PUBLIC_API_BASE_URL` (defaults to `http://localhost:8000/api`); session-bearing requests include credentials.
- UI tests use Vitest, React Testing Library, and JSDOM (`frontend/vitest.config.mts`). ESLint uses Next core-web-vitals and TypeScript rules.
- The dashboard (`TodayScreen`) contains hardcoded summary figures, chart values, source percentages, and priority names. The Customers screen also has hardcoded customers, segments, values, sentiment, and recommendations. These are demo data, not business analytics.
- The Data screen's CSV picker only displays a “Demo CSV selected for review” toast. There is no upload/parse/preview/import workflow in the inspected frontend.
- The frontend initializes by checking the backend session, gates protected UI and data loads, sends credentials on API requests, and handles expired sessions. Login is confirmed against the backend.

### Backend

- FastAPI app is assembled in `backend/app/main.py`; routers are mounted under the configured `/api` prefix. The lifespan initializes tables, seeds demo records, trains a process-local lead model, and may score open leads.
- SQLAlchemy models are in `backend/app/models/entities.py`, exported through `backend/app/models/__init__.py`. Database setup is in `backend/app/database/connection.py`.
- `Base.metadata.create_all()` creates missing tables. `init_db()` also applies several hand-written `ALTER TABLE` additions and an index. No Alembic migration system was found in the inspected project.
- Generic CRUD for customers, products, campaigns, conversations, and settings is registered by `backend/app/api/routes/resources.py`. Leads, Follow-ups, Campaigns, Social Posts, Assistant, health, and seed status have dedicated route modules.
- Existing model records include Lead, Customer, Product, Campaign, CampaignImage, SocialPost, SocialPostImage, FollowUp, Conversation, and BusinessSetting. FollowUp has optional foreign keys to Lead and Customer; campaign/social image metadata has foreign keys to its parent. There is no business-dataset, import-batch, transaction/order, source-file, version, or user/tenant model.
- The default database URL is SQLite. The repository exposes local development commands but no Docker, Compose, Vercel, Render, Fly, Railway, Procfile, or Alembic config was found in the inspected tree. Production persistence and deployment must be decided, not assumed.

### AI and image services

- Text calls use the shared Groq service in `backend/app/services/groq.py`; configuration is in `backend/app/core/config.py`. Existing text functions support follow-up drafts, content-assistant generation, and campaign generation. Marketing-generation validation rejects a number of unsupported price, discount, stock, and policy claims, but it is not a guarantee of factual correctness.
- Image generation is shared through `backend/app/services/image_generation.py`; `CLOUDFLARE_IMAGE_MODEL` defaults to `@cf/black-forest-labs/flux-1-schnell`. Free allowance/rate-limit failures are surfaced; there is no paid fallback.
- Campaign images are stored beneath the separately configurable `CAMPAIGN_IMAGE_STORAGE_DIR`; Social Planner posters use `SOCIAL_POST_IMAGE_STORAGE_DIR`. Both store image bytes on local disk and metadata/storage keys in the database. Production requires persistent writable storage or an explicitly approved free/self-hosted durable alternative.
- Social Planner generation creates unselected candidates. Selection changes the selected flag but deliberately preserves other variants; users can delete old candidates individually. Deletion uses staged/tombstone file handling and attempts restoration if metadata deletion fails.

### Authentication and ownership

- Protected business, analytics, AI, image, and ML routers require a valid session. Health and account login/registration/session routes remain public by design; the HTTP seed mutation route has been removed and authenticated seed status is owner-scoped.
- Authenticated user identity scopes ORM reads, updates, deletes, and new record ownership across 17 models. Legacy records without verified ownership remain inaccessible rather than being assigned speculatively.
- The browser uses a host-only HttpOnly session cookie; raw session tokens are not returned in JSON. The `Secure` attribute defaults on outside development/test and may be explicitly disabled only for local HTTP development.

## 3. Current status and evidence classification

Status from code inspection is distinct from historical test results. No broad test suite or live provider call was executed as part of the source audit that created this roadmap.

| Area | Source-audited status | Verification record |
|---|---|---|
| Phases 1–4 foundation/Lead Intelligence | Previously reported complete; persisted CRUD, lead scoring routes, and a Scikit-learn pipeline are present. Startup currently seeds demo leads and uses a process-local model. | Historical progress only; no fresh full-suite result is asserted here. |
| Phase 5 Follow-up Assistant | Implemented routes, persisted FollowUp model, overdue synchronization, Groq status/draft generation, and tests are present. Legacy `/ollama/status` compatibility remains. | Previously reported complete; verify during relevant regression runs. |
| Phase 6 AI Content Marketing Assistant | Assistant routes/UI and Groq marketing generation are present; tests exist. | Previously reported complete; no new live Groq call claimed. |
| Phase 7 Campaign Generator | Campaign CRUD/generation, saved drafts, campaign image APIs/storage, and tests are present. | Previously reported complete; campaign-image regression checks are mandatory in Phase 8.7. |
| Phase 8.1–8.6 | SocialPost schemas/model, CRUD/filter APIs, Planner UI, Groq caption flow, date ordering/filters, and Cloudflare poster generation/storage APIs/UI are present. Images are optional; publishing is not implemented. | Prior handoff reported these checks: social image backend 8 passed, campaign image regressions 34 passed, social CRUD 19 passed, Social Planner frontend 32 passed, ESLint and TypeScript passed. These are historical—not freshly executed by this audit. |
| Phase 8.6 manual provider check | User reports manually generating an image successfully in the running app. | User-reported historical check; not independently reproduced in this audit. |
| Phase 8.6 replacement semantics | Selecting a different poster changes the selected candidate but keeps the former candidate/file. | Implemented non-destructive variant-gallery behavior; individual deletion is available. If product intent requires automatic old-file removal, obtain approval before changing semantics. |
| Phase 8.7 | Not started. | Exact next step. |
| Phases 9–12 | Not implemented. | Roadmap below. |
| Final UI readability phase | Not started. | Must follow Phases 8–12 and precede authentication. |
| Authentication and ownership | Implemented for protected API routers and frontend session initialization; seed mutation is unavailable over HTTP and seed status is authenticated and owner-scoped. | Focused backend and frontend security checks are recorded above; full-suite verification remains pending. |
| Final acceptance | Not started. | Run after authentication and security work. |

### Known issues and limitations

1. Today and Customers screens expose hardcoded/demo values as if they were current business metrics.
2. The Data upload area is a nonfunctional demo placeholder; it does not upload, validate, parse, preview, or import records.
3. Startup seeding inserts demo records into the same relational tables used by normal APIs. Demo data must be clearly separated or disabled for production.
4. No sales/transaction/order model exists, so revenue, sales, product performance, and purchase behavior cannot currently be calculated from actual records.
5. Customer records have a `lifetime_value` field but no source transaction/activity history to substantiate it.
6. There is no central dataset, active dataset/version selection, import lineage, duplicate policy, or cross-module data-access layer.
7. Lead scoring uses a process-local trained pipeline and global records; model persistence and per-dataset/user isolation are absent.
8. Legacy records have no trusted account mapping and remain unassigned/inaccessible. Seed status is authenticated and owner-scoped; the HTTP seed mutation route is removed. Remaining High authorization checks are pending.
9. Local image paths may be ephemeral in production. No deployment/persistent-volume configuration was found.
10. Existing schema evolution is `create_all()` plus manual SQLite-style alterations; migration strategy and deployment compatibility need a decision.
11. The UI uses native `date` and `datetime-local` inputs. A dark-theme filter now targets only their WebKit calendar picker indicators; a desktop Chromium visual check confirmed the indicator is visible while the input colors remain theme-controlled. Cross-browser/platform verification remains pending.
12. AI claim checks are rule-based and cannot guarantee factuality. Dataset grounding, evidence/source citations, missing-data behavior, and confidence wording need explicit design.

## 4. Historical test record

The following are historical results supplied in the project handoff. Do not call them freshly executed:

- Social-post image backend tests: 8 passed.
- Campaign image regression tests: 34 passed.
- Social-post CRUD tests: 19 passed.
- Social Planner frontend tests: 32 passed.
- ESLint: passed.
- TypeScript: passed.
- Cloudflare generation was mocked by automated tests; the user separately reported a successful manual generation in the running app.

## 5. Technology, configuration, commands, and test conventions

### Configuration constraints

- Backend env template: `backend/.env.example`. Real keys belong only in ignored `backend/.env` or process environment; never copy secrets into docs or source.
- Text: `GROQ_API_KEY`, `GROQ_MODEL`, `GROQ_TIMEOUT_SECONDS`.
- Images: `CLOUDFLARE_ACCOUNT_ID`, `CLOUDFLARE_API_TOKEN`, `CLOUDFLARE_IMAGE_MODEL`, `CLOUDFLARE_IMAGE_TIMEOUT_SECONDS`.
- Database/API: `DATABASE_URL`, `API_PREFIX`, `CORS_ORIGINS`.
- Storage: `CAMPAIGN_IMAGE_STORAGE_DIR`, `SOCIAL_POST_IMAGE_STORAGE_DIR`.
- Do not print secret values while diagnosing configuration.

### Local development commands (PowerShell)

Backend setup/start:

```powershell
Set-Location D:\Projects\BizzGrowthAI\backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
Copy-Item .env.example .env
python -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

Backend tests:

```powershell
Set-Location D:\Projects\BizzGrowthAI\backend
python -m pytest -q
```

Frontend:

```powershell
Set-Location D:\Projects\BizzGrowthAI\frontend
npm install
npm run dev
npm test
npm run lint
npx tsc --noEmit
npm run build
```

Use the smallest relevant test selectors for individual steps; run complete suites at Phase 8.7 and final acceptance. Do not install dependencies unless an approved feature needs one and the existing stack cannot meet it. Backend tests use pytest/FastAPI `TestClient` and SQLite; frontend tests use Vitest/Testing Library/JSDOM. Mock external Groq/Cloudflare calls in automated tests; report separately whether real-provider manual verification was performed.

### Important paths

- Frontend app/screens/styles/tests: `frontend/src/app/page.tsx`, `frontend/src/app/globals.css`, `frontend/src/app/page.test.tsx`, `frontend/src/app/layout.tsx`.
- Frontend package/config: `frontend/package.json`, `frontend/tsconfig.json`, `frontend/eslint.config.mjs`, `frontend/vitest.config.mts`.
- Backend app/router registration: `backend/app/main.py`.
- Backend models/schemas: `backend/app/models/entities.py`, `backend/app/models/__init__.py`, `backend/app/schemas/entities.py`.
- DB and seeds: `backend/app/database/connection.py`, `backend/app/database/seed.py`.
- API routes: `backend/app/api/routes/`; shared resource CRUD: `backend/app/api/routes/resources.py`.
- AI services: `backend/app/services/groq.py`, `backend/app/services/image_generation.py`, `backend/app/services/campaign_image_storage.py`, `backend/app/services/social_post_image_storage.py`, `backend/app/services/lead_scoring.py`.
- Backend tests: `backend/tests/`.
- Backend setup/API notes: `backend/README.md`.

## 6. Decisions made and decisions requiring approval

### Decisions already made

- Groq remains the sole text-generation provider; Cloudflare Workers AI remains the image-generation provider.
- Flux model default remains `@cf/black-forest-labs/flux-1-schnell`.
- Budget is ₹0; no paid services or fallback providers.
- Social Planner is an internal planner. It does not publish or schedule posts to external social networks.
- Dataset-grounded answers must distinguish observed/calculated facts from predictions and report missing inputs instead of inventing facts.
- The earlier product roadmap deferred authentication until later; this was superseded by the user's Critical/High security remediation requirement. Session cookies are the selected implementation.
- Historical social poster variants are intentionally retained when selection changes; the user may delete variants individually.

### Decisions still pending

1. Canonical import schemas and required columns for leads, customers, products, orders/transactions, and activity.
2. Which real source fields and calculation definitions determine revenue, net sales, refunds, conversion, customer value, and date/timezone boundaries.
3. Whether uploads append, merge/update, replace, or create a new dataset version by default; duplicate identity keys and conflict resolution.
4. Supported file limits, retention, validation policy, and whether Excel support justifies an additional open-source dependency.
5. Dataset version retention/rollback, active-dataset switching permissions, and behavior on partial/failed imports.
6. Whether business data is held in normalized domain tables, versioned dataset tables, or both, and how source-row lineage is exposed.
7. Database migration tool and supported production database.
8. Deployment target, persistent database/storage requirements, backups, restore procedures, and free-tier limits.
9. Credential recovery policy and account lifecycle. Session cookies and a 24-hour server-side session lifetime are implemented; production must use HTTPS and an appropriate same-site frontend/API deployment.
10. Whether poster replacement should preserve prior variants or automatically delete the previously selected file. Do not change current behavior without approval.

## 7. Remaining implementation roadmap

### Phase 8.7 — Final Social Planner verification (IN PROGRESS)

Do not begin Phase 9 until this phase has a saved completed handoff.

**Current status:** Focused automated checks, source inspection, and desktop/mobile responsive checks passed. The live Cloudflare check is **NOT VERIFIED**; the user chose not to consume image generations because remaining free allowance could not be confirmed. Phase 8.7 is therefore not complete.

1. Read this roadmap and inspect current Planner/API/image code. Confirm the current worktree behavior; do not treat historical test results as fresh.
2. Run focused SocialPost CRUD and image API/storage suites. Verify create/read/update/delete, persistence, invalid IDs, filters/date validation, and text-only posts.
3. Verify Groq caption generation is still only a draft action: existing caption is preserved until chosen, and saving/publishing does not occur during generation.
4. Verify poster generation uses the existing Cloudflare integration and configured Flux model; inspect request/error behavior without exposing credentials.
5. Verify multiple variants, preview content type, selecting one candidate, non-destructive replacement semantics, deleting a candidate, and metadata/file consistency.
6. Verify post deletion removes all related image metadata/files and that failed DB deletion restores staged image files.
7. Verify date ordering, undated group, platform/status/start/end filters, clear/reset, empty/error/loading states, and draft/planned distinction.
8. Run existing campaign image API/storage regressions to prove campaign image generation/storage still work.
9. Run Social Planner frontend tests, frontend ESLint, TypeScript, and relevant backend tests. Run broader suites only if focused results indicate need.
10. Manually open the running app and test actual Cloudflare poster generation, preview, selection, and deletion using the existing configured account/quota. This incurs no new subscription; do not upgrade or use paid fallback. If credentials or allowance are unavailable, record as not verified rather than claiming success.
11. Record actual commands/results and whether real Cloudflare was tested. Resolve failures caused by Phase 8 before proceeding; report any existing behavior mismatch rather than silently expanding scope.

### Phase 9 — Business Analytics Dashboard

All metrics must be sourced from persisted, validated records. Do not replace current demo numbers with new hardcoded numbers.

1. Audit available business records and write a metric dictionary: name, formula, source tables/fields, currency, timezone, date semantics, exclusions, null/insufficient-data behavior, and traceability.
2. Decide whether sales/order/transaction entities are needed. Current schema has no transactions, so revenue/sales/product-sales metrics must be shown as unavailable until actual source data exists.
3. Define bounded read-only analytics service queries; avoid loading unbounded tables into memory. Add date range, timezone boundaries, inclusive/exclusive rules, empty-state responses, and consistent filters.
4. Add analytics API response schemas and endpoints for supported real metrics (lead totals/stages/source/conversion where evidence exists; customer/product metrics only where source-backed).
5. Add revenue/sales endpoints only after selecting an actual transaction source and formula. Return an explicit unavailable/insufficient-data state if it is absent; never derive fabricated revenue from demo settings.
6. Add tests for formulas, filters, boundary dates/timezones, no data, malformed ranges, demo exclusion/labeling, and reconciliation to source records.
7. Replace Today dashboard hardcoded summary/chart/priority fixtures with API-backed results. Clearly label predictions, demo data, and unavailable metrics. Preserve loading/error/empty states and responsive layout.
8. Add frontend tests for displayed API values, filter changes, loading/errors, empty states, and no hardcoded business-value fallback.
9. Perform manual UI/API reconciliation against known fixture records. Document remaining gaps that depend on Phase 11/12.

**Dependency:** Phase 8.7. Revenue/sales completeness also depends on decisions and data ingestion in Phases 11–12.

### Phase 10 — Customer Intelligence

1. Define source-backed customer facts and terms: segment rules, activity window, repeat purchase, retention/churn proxy, lifetime value, and missing evidence.
2. Audit existing Customer fields. A stored `lifetime_value`/sentiment value alone is not proof of purchase behavior; no order/activity history exists today.
3. Define and approve calculations using actual customer, transaction, and activity data. Return unavailable when required evidence is absent.
4. Build bounded backend analytics services/APIs for segments, behavior, purchasing patterns, high-value customers, retention, and trends.
5. Add AI recommendations through the existing Groq service only after constructing bounded factual context from source records. Include supporting metrics/record references, state uncertainty, distinguish predictions, and never invent a customer or fact.
6. Build a Customer Intelligence screen/dashboard with real API data, filters, mobile responsiveness, and explicit empty/missing-data states.
7. Add backend tests for calculations, boundary cases, data isolation assumptions, prompt-context grounding, unsupported claim rejection, and provider failures.
8. Add frontend tests and manually reconcile insights against known source records.

**Dependency:** Phase 9 metric conventions; full behavior/purchase analytics depends on Phase 11 transaction/activity imports and Phase 12 unified data access.

#### Phase 10 — Task 1 source-backed customer terminology

**Status:** COMPLETE as definitions/documentation only. No API, service, database model, UI, Groq prompt, or test implementation was performed.

**Scope and evidence boundary**

- Existing Customer evidence consists of `id`, `name`, `email`, `phone`, `segment`, `lifetime_value`, `sentiment`, `is_demo`, `created_at`, and `updated_at`.
- Existing FollowUp evidence may associate a `customer_id` and may support a customer-contact/reminder fact, but it does not prove a purchase or a customer behavior outcome.
- There is no order, transaction, payment, refund, invoice, purchase, product-sale, activity, event, visit, subscription, or campaign-attribution history.
- The roadmap Phase 9 conventions apply: UTC-naive storage versus explicit reporting timezone, inclusive/exclusive date boundaries, demo exclusion by default, insufficient-data before zero, and record-level traceability.

**1. Observed facts, predictions, and unavailable information**

- **Observed customer fact:** A value directly persisted and traceable to a Customer or explicitly linked source record.
  - Supported examples: customer `id`, identity/contact fields, persisted `segment`, persisted `sentiment`, `is_demo`, `created_at`, `updated_at`, and a recorded follow-up with its due/status/source fields.
  - Rules: observed values must retain `customer.id` and source fields; legacy or user-entered values are not evidence of external customer behavior.
- **Stored label, not behavior evidence:** `segment`, `lifetime_value`, and `sentiment` are stored values only.
  - `segment` is an observed stored label, but its current rule/provenance is not verified.
  - `sentiment` is an observed stored label, but it is not a verified business sentiment source or purchase metric.
  - `lifetime_value` is an observed stored number, but it is not verified realized lifetime revenue or purchase history.
- **Prediction:** A model, inferred, or calculated recommendation not directly observed in source data.
  - Example: lead conversion probability belongs to Lead records and must not be relabeled as customer behavior.
  - Customer future-value, churn-risk, retention likelihood, and high-value likelihood are unavailable until approved models/inputs and source transactions exist.
- **Unavailable:** A customer metric or behavior claim for which required source evidence, formula, date semantics, or source lineage does not exist.
  - Use `unavailable` or `insufficient_data`, never 0 unless ordinary count semantics are explicitly supported.
- **Missing evidence:** Null, absent source history, unapproved formula, unknown timezone/currency, or no real non-demo records must be reported rather than filled by assumptions.

**2. Customer segments**

- **Supported existing definition:** A persisted `customers.segment` label.
- **Formula:** Count persisted customers grouped by `customers.segment`, excluding `is_demo=True` by default.
- **Source:** `customers.id`, `customers.segment`, `customers.is_demo`, `customers.created_at`.
- **Date handling:** Optional `created_at` range only, with the approved timezone and `[start_date, end_date + 1 day)` boundary. This measures segment records created or current segments observed by date only if historical segment history exists.
- **Unavailable definition:** Segment rules such as Champions, Loyal, At Risk, and New are not currently source-verifiable. The existing frontend values and names are demo-hardcoded and must not be described as real business segmentation.
- **Insufficient behavior:** No real customer rows => `insufficient_data`; real rows with no matching segment/filter => `empty`; unknown/missing legacy labels may be a separate data-quality bucket only if legacy fields permit it.
- **Traceability:** Customer `id`, stored `segment`, `is_demo`, and `created_at`. No segment rule/version is currently stored.
- **Future evidence required:** Approved segment rule, rule version, evaluation window, source metric fields, and historical segment snapshots or recalculation provenance.

**3. Customer activity and activity windows**

- **Existing supported fact:** Customer profile presence and timestamps are record facts; follow-up due/status records are linked activity signals only if they concern the customer.
- **Unsupported fact:** No created purchase, payment, visit, support, campaign response, login, service-use, return, or recurring-activity event is persisted.
- **Activity window:** A future approved interval measured from source event timestamps, not inferred from `customers.updated_at` or lead/follow-up timestamps unless that source is explicitly included.
- **Recommended convention:** State the timezone, start/end boundaries, inclusivity, event types included, and excluded events. Customer activity should use `[window_start, window_end)` and source event time, never wall-clock `updated_at` as activity.
- **Insufficient behavior:** Activity metrics are unavailable when no approved event/activity table or source exists. Do not return 0 for a customer with no activity evidence unless a validated no-event definition is explicitly approved.
- **Traceability:** Customer `id`, event/record `id`, event type, source timestamp, timezone, and source provenance.

**4. Repeat purchases**

- **Status:** Unavailable.
- **Required evidence:** Verified purchase/transaction header and line history with customer linkage, completed/successful status, event date, and approved return/refund/reversal rules.
- **No existing substitute:** `lifetime_value`, `segment`, `sentiment`, `created_at`, or follow-ups do not prove repeated purchases.
- **Future definition:** Repeat-purchase count and rate require an approved formula, customer cohort/window, purchase status, and duplicate/return handling; exact formulas remain pending future transaction/activity model approval.
- **Insufficient behavior:** Return `unavailable` or `insufficient_data`; never infer repeat purchase from a lifetime-value number or two follow-ups.

**5. Retention and churn**

- **Status:** Unavailable.
- **Retention observed fact:** Only a source-backed sequence of eligible customer purchase/activity events could establish continued activity or return during an approved period.
- **Churn proxy:** A defined inactivity proxy may be calculated only after an approved activity window and source event type; it is a proxy, not an observed fact.
- **Required evidence:** Customer purchase/activity event history, customer-specific analysis window, cohort start, return or continued-event definition, grace period, timezone, and source currency if revenue is involved.
- **No existing substitute:** No follow-up, sentiment, segment, or `lifetime_value` field is an approved retention or churn definition.
- **Insufficient behavior:** State unavailable and explain missing source/history/window before presenting a prediction or risk label.

**6. Customer lifetime value**

- **Existing stored value:** `customers.lifetime_value` is an observed stored field value only.
- **Current permitted use:** Display/aggregate only as “stored lifetime value,” explicitly labeled as source-unverified for purchase/revenue and currency unavailable unless real source evidence exists.
- **Not permitted:** Do not describe it as revenue, realized purchase value, CLV, net sales, or profitability.
- **Future verified CLV:** Requires approved transaction/order source, customer linkage, event date, currency, gross/net formula, refund/reversal treatment, observation window, and optional predictive horizon.
- **Date handling:** The field has no effective-date or transaction lineage, so it cannot be safely date-bounded or ascribed to a period.
- **Insufficient behavior:** Demo/non-source-backed value => insufficient or stored-value-only; no transaction evidence => unavailable for customer revenue/CLV.
- **Traceability:** Customer `id`, stored `lifetime_value`, `is_demo`, and current `updated_at`; `updated_at` must not be presented as transaction date or CLV calculation date.

**7. Insufficient data and exclusions**

- **Demo exclusion:** `is_demo=False` is the default for every real-business customer metric. Demo customer records are excluded unless a UI or test explicitly requests demo-labeled inspection.
- **Training exclusion:** There is no Customer training-sample field. Training exclusions apply only to Lead training records and must never be assumed to classify Customer records.
- **Ordinary count:** Count of persisted non-demo customers may be reported as 0 when no records exist. No non-demo/customer source row => `insufficient_data`.
- **Behavior/purchase metrics:** No source-backed activity or transaction history => `unavailable` or `insufficient_data`, never 0 unless an approved no-event rule exists.
- **Lifetime/sentiment metrics:** Stored values may be shown only with “stored label/value” wording; they must not be treated as verified customer behavior.
- **Timezone/date:** Existing Customer `created_at` and `updated_at` are application/UTC-naive timestamps unless a reporting timezone is approved. Only source event timestamps may establish an activity window.
- **Traceability:** Return customer `id`, source table/field names, demo flag, date fields, and metric state; predicted results must include model/provenance status and uncertainty.

**Cross-cutting unresolved evidence gaps**

- Transaction/order, payment/refund, purchase line, and customer linkage models.
- Customer activity/event model and approved activity-event taxonomy.
- Customer currency and verified lifetime-value provenance.
- Approved segment rules and historical segment-rule versions.
- Approved repeat-purchase, retention, churn, activity-window, cohort, and CLV formulas.
- An activity-effective date or purchase event timestamp separate from `created_at`/`updated_at`.
- Customer source/dataset ownership and cross-module isolation required before real customer intelligence; this is governed by later Phase 12 work.

**Task 1 completion**

- The Phase 10 terminology boundary is complete for planning and future implementation.
- No code, API, service, UI, Groq prompt, database schema, or test file was changed.

**Task 1 handoff**

- **Files changed:** `PROJECT_COMPLETION_ROADMAP.md` only.
- **Files inspected:** `PROJECT_COMPLETION_ROADMAP.md`; `backend/app/models/entities.py`; `backend/app/schemas/entities.py`; the roadmap’s Phase 9 metric definitions; existing customer analytics references in `backend/app/services/analytics.py` and `backend/app/api/routes/analytics.py`.
- **Definitions established:** observed customer fact, stored label versus behavior evidence, prediction, unavailable/missing evidence, persisted segment label, customer activity window, repeat purchase, retention/churn proxy, stored lifetime value, real-CLV evidence requirements, demo/training exclusions, timezone/date, and traceability.

#### Phase 10 — Task 2 existing Customer field and source audit

**Status:** COMPLETE as read-only audit only. No production code, database model, API, service, UI, Groq prompt, test, or seed behavior was changed.

**Live database audit**

- Read-only SQLite audit found 1 Customer record and no non-demo Customer records.
- The only persisted Customer is demo data:
  - `id=1`
  - `name="Demo Customer"`
  - `email="demo.customer@example.com"`
  - `segment="Engaged"`
  - `lifetime_value=48500`
  - `sentiment="Positive"`
  - `is_demo=1`
  - `created_at="2026-12-13 06:32:53.840578"`
  - `updated_at="2026-12-13 06:32:53.840578"`

**Model and schema findings**

1. **`id`**
   - Database source: persisted integer primary key.
   - Type: persisted, read-only response identifier.
   - Classification: observed identity fact.
   - Safe use: customer record traceability and source joins.
   - Limitation: it does not establish a real customer or prove external behavior.

2. **`name`**
   - Database source: required persisted string from customer create/update.
   - Type: persisted user-entered/profile data.
   - Classification: observed stored identity text, not purchase behavior.
   - Safe use: display and record reconciliation if source/ownership rules allow.
   - Limitation: may be demo or self-reported and may not be unique.

3. **`email`**
   - Database source: required persisted `EmailStr` value.
   - Type: persisted, validated at API input; schema validates format but does not prove identity or ownership.
   - Classification: observed stored contact fact.
   - Safe use: record identification/lineage and duplicate reconciliation only.
   - Limitation: no verification, consent, account linkage, or purchase linkage exists.

4. **`phone`**
   - Database source: optional persisted string.
   - Type: persisted user-entered/profile data.
   - Classification: observed stored contact fact.
   - Safe use: record display/contact context.
   - Limitation: no verification or activity evidence; schema has no phone-format or activity semantics.

5. **`segment`**
   - Database source: persisted string with default `"New"` in model and schema.
   - Type: persisted stored label.
   - Classification: observed stored label; segmentation rule/provenance is unverified.
   - Safe use: count/group by the stored label and display it only as a stored segment.
   - Limitation: there is no approved segment formula, rule version, evaluation window, historical snapshot, or source metric provenance.
   - Additional source data required: approved segment rules and source metrics, rule version, calculation/evaluation timestamp, and historical segment/activity/purchase data if trends are requested.

6. **`lifetime_value`**
   - Database source: persisted non-negative Float with default `0`.
   - Type: persisted stored number, often entered or seeded directly.
   - Classification: observed stored field only; unsupported claim for realized revenue/purchase/CLV.
   - Safe use: display or aggregate only as “stored lifetime value,” with currency unavailable and no revenue claim.
   - Limitations:
     - No currency source or effective date.
     - No purchase/transaction provenance.
     - No observation window or formula.
     - `updated_at` does not establish when a purchase occurred.
     - Demo seed value `48500` must never be presented as real revenue or customer value.
   - Additional source data required: source-backed transactions/orders, customer linkage, event dates, currency, gross/net formula, returns/refunds/reversal rules, observation window, and approved verified-CLV calculation.

7. **`sentiment`**
   - Database source: persisted Literal field (`Positive`, `Neutral`, `Negative`) with default `"Neutral"`.
   - Type: persisted stored label.
   - Classification: observed stored label only; unsupported purchase/activity evidence.
   - Safe use: display the stored label and count it only if source provenance is explicitly documented.
   - Limitation: no sentiment source, survey/feedback record, text, score, evaluator, event date, or provenance is stored.
   - Additional source data required: sentiment source type, source record/text/event, evaluator or model, confidence/model provenance, effective date, and approved update policy.

8. **`is_demo`**
   - Database source: persisted Boolean default `False`.
   - Type: persisted demo classification.
   - Classification: observed stored metadata.
   - Safe use: exclude demo records by default from real-business customer metrics.
   - Limitation: `is_demo=False` does not prove transaction-backed or externally verified reality; it only means the record was not seeded as demo.
   - Additional source data required: active dataset/version, source lineage, ownership, validation status, and approved real/demo separation.

9. **`created_at`**
   - Database source: persisted naive application timestamp with default `utcnow()`.
   - Type: persisted record metadata.
   - Classification: observed Customer-record creation fact.
   - Safe use: bounded record-age/count/date filtering when explicitly labeled; reconciliation to source record.
   - Limitation: not a first-purchase, first-activity, signup, or transaction date unless the system separately defines that source.
   - Additional source data required: source/event timestamp, timezone, event-effective date, and an approved customer cohort/activity definition.

10. **`updated_at`**
   - Database source: persisted naive application timestamp with `onupdate=utcnow`.
   - Type: persisted record mutation timestamp.
   - Classification: observed metadata about the last stored Customer update.
   - Safe use: record-change/audit display.
   - Limitation: must not represent purchase, lifetime-value recalculation, sentiment event, activity, or retention date.
   - Additional source data required: metric calculation timestamps and source-event timestamps stored separately.

**API route findings**

- Customer CRUD is registered through generic `/customers` CRUD in `backend/app/api/routes/resources.py`.
- Create accepts `name`, `email`, `phone`, `segment`, `lifetime_value`, `sentiment`, and `is_demo`.
- Update can change all exposed customer fields through the generic PATCH route.
- List supports `demo`, `search`, `limit`, and `offset`.
- No customer purchase, activity, transaction, retention, churn, or high-value calculation endpoint exists.
- No customer ownership, dataset, or authorization scoping exists.
- API validation constrains value to non-negative and sentiment to three literals, but it does not verify purchase provenance.
- Generic CRUD does not distinguish demo values from real source-backed values beyond the `is_demo` flag.

**Customer analytics service findings**

- `customer_analytics()` in `backend/app/services/analytics.py` can:
  - count non-demo customers,
  - filter/group by stored `segment`,
  - sum stored `lifetime_value`,
  - return a stored-lifetime-value caveat and unavailable currency.
- Demo customers are excluded by default.
- Segment grouping is based only on stored text and has no approved segment formula.
- Lifetime-value aggregation is labeled as stored value and explicitly excludes it from revenue/sales evidence.
- No repeat-purchase, retention, churn, high-value, activity, trend, or sentiment-behavior calculation exists.

**Frontend Customer screen findings**

- The screen is hardcoded in `frontend/src/app/page.tsx`; it does not call a persisted Customer API.
- Displayed names: Aarav Mehta, Nisha Kapoor, Kabir Iyer, and Meera Joshi are fixtures.
- Displayed segments: Champions, Loyal, At risk, and New are hardcoded demo labels.
- Displayed lifetime values: ₹82,400, ₹64,200, ₹31,800, and ₹12,500 are hardcoded demo numbers.
- Segment ring percentages 34/27/22/17 are hardcoded.
- Retention claim “12 customers are at risk of churn” is unsupported.
- Upsell claim “Loyal customers show 23% higher value” is unsupported.
- Sentiment values are hardcoded fixture labels.
- These UI values must not be used as real customer evidence or source for analytics.

**Demo, training, and test findings**

- `backend/app/database/seed.py` creates one demo Customer with `segment="Engaged"`, `lifetime_value=48500`, `sentiment="Positive"`, and `is_demo=True`.
- The live read-only database contains exactly that one demo Customer and no non-demo Customer.
- There is no Customer training-sample flag. `is_training_sample` applies only to Lead records.
- `backend/tests/test_api.py` tests generic Customer CRUD and demo/update behavior, not verified customer intelligence.
- `backend/tests/test_analytics.py` uses temporary demo/non-demo Customers only to verify segment distribution, stored lifetime-value labeling, date/filter behavior, and empty states.
- `backend/tests/test_analytics_api.py` tests Customer API filtering/insufficient-data behavior using isolated fixture rows.
- No existing test proves purchase behavior, repeat purchase, retention, churn, real lifetime revenue, or verified sentiment.

**Safe supported calculations**

- Persisted non-demo Customer count.
- Stored segment distribution.
- Stored lifetime-value aggregate labeled as non-source-backed stored value.
- Stored sentiment distribution only if an approved source/provenance is added; currently no source evidence is stored.
- Record-age/count filtering by `created_at` without calling it acquisition, purchase, or activity.

**Cannot safely support today**

- Repeat purchase or purchase frequency.
- Retention or churn.
- Real lifetime revenue or CLV.
- High-value customer ranking by realized sales.
- Behavior trends, activity windows, or recent/active customer counts.
- Upsell, cross-sell, purchase, or sentiment-outcome recommendations.
- Attribution of customers to campaigns or transactions.
- Customer-level predictions, including future value or churn risk.

**Additional source data required**

- Transaction/order header and line models.
- Payment/refund/reversal records.
- Customer-to-transaction linkage.
- Purchase/activity event timestamps and event type.
- Approved activity window, cohort, repeat-purchase, retention, churn, and CLV formulas.
- Segment rule and rule-version metadata.
- Sentiment source/text/evaluator/time/provenance.
- Currency and effective-date definitions.
- Dataset/ownership/source-lineage context before real customer intelligence.

**Task 2 completion**

- The existing Customer field/UI evidence boundary is complete.
- Only `PROJECT_COMPLETION_ROADMAP.md` was changed.
- No tests or production code were run or modified; the live database inspection was read-only.
- **Existing evidence supported:** Customer identity/profile fields, persisted segment/sentiment/lifetime-value labels, timestamps, demo flag, and explicitly linked follow-up records.
- **Evidence gaps:** transactions/purchases/payments/refunds/activity events, repeat-purchase formula, retention/churn formulas, customer activity taxonomy/window, segment rule provenance, currency/CLV provenance, and dataset ownership/isolation.
- **Validation performed:** source inspection and documentation cross-check against the existing model, schema, Phase 9 conventions, and Phase 10 roadmap. No tests were added or run because Task 1 is definitions-only.
- **Next task:** Phase 10 Task 3 — define and approve customer metric calculation and availability rules. Task 3 is complete in this handoff; Task 4 was not started.

#### Phase 10 — Task 3 customer metric calculation and availability rules

**Status:** COMPLETE as definitions/documentation only. No API, service, database model, UI, Groq prompt, test, or seed behavior was changed.

**Common availability and date conventions**

- Use `available` only when required source fields and an approved formula exist.
- Use `insufficient_data` when real records exist but evidence is incomplete or below a separately approved minimum.
- Use `unavailable` when the required source table, field, formula, or lineage does not exist.
- Demo records are excluded with `is_demo=False` for real-customer metrics.
- Customer training exclusion: no Customer training-sample field exists; do not apply Lead `is_training_sample` to Customer records.
- Date filters use the approved reporting timezone and UTC-naive storage conversion.
- Existing Customer `created_at` and `updated_at` are record timestamps, not activity or transaction timestamps.
- Activity/purchase metrics use source event timestamps and `[event_window_start, event_window_end)` unless a later approved formula explicitly defines otherwise.
- Every result retains traceability to Customer `id` and source fields/record IDs.

**1. Customer segmentation**

- **Formula supportable now:** `COUNT(customers.id) GROUP BY customers.segment`.
- **Required source:** `customers.id`, `customers.segment`, `customers.is_demo`, `customers.created_at`.
- **Date boundary:** Optional `created_at` range using the Phase 9 timezone and exclusive next-day boundary. It measures persisted segment records, not historical segment changes.
- **Minimum evidence:** At least one non-demo Customer record for real-segment reporting; otherwise `insufficient_data`. With real records, a filter with no matching rows is `empty`.
- **Availability:** `available` only for stored segment distribution/count.
- **Not available:** Rule-based Champions/Loyal/At Risk/New classifications, segment trends, and historical segment changes.
- **Unblocking evidence:** Approved segment formula, rule version, evaluation window, source metric fields, recalculation timestamp, and historical segment snapshot/provenance.
- **Demo/training:** Exclude `is_demo=True`; no Customer training-sample field exists.

**2. Customer activity**

- **Formula supportable now:** No behavior/activity formula is supportable.
- **Allowed stored fact:** Count/list Customer records or explicitly linked FollowUp records only as profile/reminder facts.
- **Required future source:** An activity/event table with `customer_id`, event type, event timestamp, source, status, and provenance.
- **Date boundary:** Source event timestamp with approved `[activity_window_start, activity_window_end)`, reporting timezone, included event types, and excluded event types.
- **Minimum evidence:** A source-backed event/activity record for each customer included in the metric, plus an approved activity taxonomy and window.
- **Availability:** `unavailable` for active/inactive customer behavior, activity counts, activity trends, and recent activity.
- **Unblocking evidence:** Event/activity model, customer linkage, source timestamps, event-type rules, and approved no-event definition.
- **Demo/training:** Exclude demo Customers and demo/invalid activity source records by default.

**3. Repeat purchases**

- **Formula:** No formula is currently approved or supportable.
- **Required future source:** Transaction/order records and line items with customer linkage, transaction status, purchase event timestamp, quantity, gross/net amounts, and return/refund/reversal linkage.
- **Minimum evidence:** At least two source-backed eligible completed purchase events for repeat-purchase count/rate; the customer cohort and observation window must be approved.
- **Date boundary:** Transaction event time, explicitly grouped into the approved cohort/window using `[window_start, window_end)`.
- **Availability:** `unavailable`.
- **Unblocking evidence:** Approved repeat-purchase formula, duplicate/return/refund rules, purchase-status rules, currency, timezone, observation window, and source provenance.
- **Demo/training:** Exclude demo transactions/customers and any unvalidated/imported source rows.

**4. Retention**

- **Formula:** No formula is currently approved or supportable.
- **Required future source:** Source-backed customer purchase/activity events with cohort start, eligible return/continued-event definition, customer linkage, event timestamps, and status.
- **Minimum evidence:** Customer cohort with sufficient before/after window coverage and approved eligible-source events.
- **Date boundary:** Cohort start plus approved observation periods, all based on source event timestamps and an explicit reporting timezone.
- **Availability:** `unavailable`.
- **Unblocking evidence:** Approved cohort definition, retention period, qualifying repeat/return event, grace period, exclusions, and data-completeness threshold.
- **Demo/training:** Exclude demo customers/source events; do not use stored follow-ups, sentiment, segment, or lifetime value as retention evidence.

**5. Churn**

- **Formula:** No formula or churn threshold is currently approved.
- **Required future source:** Source-backed customer purchase/activity event history, eligibility/cohort start, approved inactivity window, and event type.
- **Minimum evidence:** Enough post-cohort source history to evaluate the full inactivity window and enough customer coverage for the requested population.
- **Date boundary:** Cohort/effective event time and inactivity-window end using source timestamps and approved timezone.
- **Availability:** `unavailable` for observed or predicted churn.
- **Permitted temporary state:** A clearly labeled inactivity proxy may be considered only after a future approved source/event/window formula; it must never be called churn or customer loss without that approval.
- **Unblocking evidence:** Cohort, inactivity period/grace period, qualifying event types, refund/cancellation rules, source completeness, and metric ownership approval.
- **Demo/training:** Exclude demo customers/source events.

**6. Customer lifetime value**

- **Stored field status:** `customers.lifetime_value` may be displayed or aggregated only as a stored value.
- **Formula for stored value:** `SUM(customers.lifetime_value)` or `AVG(customers.lifetime_value)` within a selected stored-customer scope.
- **Required source for stored value:** `customers.id`, `customers.lifetime_value`, `customers.is_demo`, `customers.created_at`.
- **Stored-value availability:** `available` as stored metadata only; label currency as unavailable and state that it is not realized revenue or verified lifetime value.
- **Verified CLV formula:** No verified formula is approved.
- **Required future source for verified CLV:** Source-backed transactions/orders, customer linkage, transaction event date/currency, gross/net calculation, refunds/reversals, observation window, and optional predictive horizon.
- **Minimum evidence:** Source-backed transaction history and an approved gross/net/observation formula for every included customer.
- **Date boundary:** Transaction event timestamps in the approved timezone and `[observation_start, observation_end)`.
- **Availability:** `unavailable` for realized lifetime revenue, predictive CLV, and high-value ranking.
- **Unblocking evidence:** Approved CLV formula, transaction source, refund/reversal treatment, currency, observation window, and data-completeness rules.
- **Demo/training:** Exclude `is_demo=True`; there is no Customer training-sample flag.

**7. Customer engagement and sentiment**

- **Customer engagement formula:** No formula is approved.
- **Required future source:** Source-linked activity/event records or explicitly approved engagement events with timestamps, customer linkage, type, and valid source.
- **Minimum evidence:** Approved event taxonomy and source coverage; no engagement score may be inferred from profile presence or follow-up status.
- **Engagement availability:** `unavailable`.
- **Sentiment label availability:** Persisted `customers.sentiment` may be counted only as a stored label.
- **Sentiment label formula:** `COUNT(customers.id) GROUP BY customers.sentiment`, excluding demo records.
- **Measured sentiment formula:** No formula is approved.
- **Required measured-sentiment source:** Survey/feedback text or score, source record ID, event timestamp, evaluator/model provenance, confidence, effective date, and approved aggregation rules.
- **Measured-sentiment availability:** `unavailable`.
- **Date boundary:** Use source feedback/activity event timestamps, not Customer `created_at` or `updated_at`.
- **Minimum evidence:** Source-backed feedback/sentiment record and approved scale/aggregation.
- **Unblocking evidence:** Sentiment source, extraction/evaluation method, confidence policy, effective date, data quality, and activity/transaction linkage if behavior analysis is requested.
- **Demo/training:** Exclude demo Customer records; no Customer training-sample field exists.

**Cross-metric minimum evidence summary**

- Customer stored identity/segment/count metrics can use existing Customer fields.
- Stored lifetime-value and sentiment-label distributions are metadata views only, not behavior or revenue evidence.
- Repeat purchase, retention, churn, real CLV, activity, engagement, and measured sentiment are `unavailable`.
- Follow-up records support only reminder/contact facts and must not be counted as purchase or behavior activity.
- No thresholds or invented formulas are introduced in this Task 3 documentation.

**Task 3 completion**

- The approved Task 3 rules distinguish supportable stored-data views from unavailable behavior/revenue metrics.
- No calculation implementation, threshold, or synthetic source was introduced.
- Task 4 was not started.

**Task 3 handoff**

- **Files changed:** `PROJECT_COMPLETION_ROADMAP.md` only.
- **Definitions established:** stored segment distribution, customer activity/eligibility boundary, repeat-purchase unavailable state, retention unavailable state, churn unavailable state, stored lifetime-value view versus verified CLV, stored sentiment labels versus measured sentiment, and engagement unavailable state.
- **Available now:** non-demo Customer count, stored segment distribution/count, and explicitly labeled stored lifetime-value/sentiment metadata only within existing evidence conventions.
- **Blocked/unavailable:** repeat purchase, activity behavior, retention, churn, verified lifetime revenue/CLV, engagement behavior, and measured sentiment.
- **Evidence that unblocks metrics:** transaction/order/payment/refund models, customer/activity event models, source timestamps, customer linkage, approved formulas/windows, currency, segment rule provenance, sentiment source/provenance, and dataset/source isolation.
- **Validation performed:** cross-check against completed Tasks 1–2, the Customer model/schema, FollowUp linkage, existing analytics conventions, and the Phase 10 roadmap. No code or tests were changed.

#### Phase 10 — Task 4 bounded Customer Intelligence analytics and API

**Status:** COMPLETE for metrics approved as currently supportable.

**Implemented service behavior**

- Extended the existing `customer_analytics()` service rather than duplicating customer queries.
- Added bounded stored-sentiment distribution grouping with `GROUP BY`, ordering, and the existing 1–500 limit.
- Added `customer_intelligence_analytics()` to reuse the existing customer scope, segment distribution, stored lifetime-value, and stored-sentiment results.
- Demo Customers are excluded by default; `include_demo=true` can be used only for explicitly labeled demo inspection.
- Customer training exclusion: no Customer training-sample field exists; Lead training exclusions are not applied to Customer records.
- Date filtering continues to use the existing Phase 9 UTC-naive range conversion and `[start_date, end_date + 1 day)` boundary.
- No activity or purchase data is inferred from `created_at`, `updated_at`, or FollowUp records.

**Availability behavior**

- `customer_count`: existing ready/empty/insufficient-data scope behavior.
- `stored_segment_distribution`: available as persisted stored labels only; no segment-rule semantics are invented.
- `stored_lifetime_value`: stored-value metadata only, with unavailable currency and an explicit revenue/CLV caveat.
- `stored_sentiment_distribution`: available as persisted sentiment labels only; no measured-sentiment provenance is claimed.
- `repeat_purchase`: unavailable.
- `customer_activity`: unavailable.
- `retention`: unavailable.
- `churn`: unavailable.
- `verified_lifetime_value`: unavailable.
- `customer_engagement`: unavailable.
- `measured_sentiment`: unavailable.

**Endpoint and schema behavior**

- Added `GET /api/analytics/customers/intelligence`.
- Existing `GET /api/analytics/customers` now includes `stored_sentiment_distribution`.
- Reused the existing Pydantic `AnalyticsQuery` validation for date, timezone, demo, segment, and limit parameters.
- Invalid reversed ranges and timezone/limit values retain the existing HTTP 422 convention.
- Response metadata includes timezone, date inclusivity, source field lists, caveats, and unavailable reasons.
- All Customer Intelligence endpoints are GET-only.

**Files changed**

- `backend/app/services/analytics.py`
- `backend/app/schemas/analytics.py`
- `backend/app/api/routes/analytics.py`
- `backend/tests/test_analytics.py`
- `backend/tests/test_analytics_api.py`
- `PROJECT_COMPLETION_ROADMAP.md`

**Files not changed**

- No frontend file.
- No Groq prompt/service.
- No database model, migration, seed, or real database record.
- No transaction/activity model or synthetic source data.

**Test coverage**

- Demo/non-demo Customer filtering.
- Stored segment distribution.
- Stored lifetime-value labeling and unavailable currency.
- Stored sentiment-label distribution.
- Empty/insufficient Customer scopes.
- Invalid date, timezone, and limit behavior.
- Explicit unavailable repeat-purchase, activity, retention, churn, verified-LTV, engagement, and measured-sentiment states.
- Read-only behavior for the Customer Intelligence endpoint.

**Commands executed**

- `Set-Location D:\Projects\BizzGrowthAI\backend; .\.venv\Scripts\python.exe -m pytest -q tests/test_analytics.py tests/test_analytics_api.py`

**Actual test result**

- **20 passed, 1 existing Starlette/FastAPI TestClient deprecation warning** in 4.88 seconds.

**No-cost confirmation**

- No external AI/API provider call was made.
- No paid service or billing/quota setting was used.
- No synthetic business data was persisted; tests used isolated temporary SQLite databases.

**Remaining blockers**

- Repeat purchase, activity, retention, churn, engagement, measured sentiment, and verified CLV require future transaction/activity/sentiment models or approved source data.
- Groq recommendations remain deferred to Task 5 and are not implemented.
- Customer Intelligence frontend UI remains deferred to Task 6.
- Task 4 does not mark purchase or behavior Customer Intelligence complete.

#### Phase 10 — Task 5 bounded Groq Customer recommendations

**Status:** COMPLETE using mocks; no live Groq call was made.

**Implementation**

- Added `generate_customer_recommendations()` to `backend/app/services/groq.py`, reusing `_generate_chat_completion()` and existing Groq authentication, timeout, connection, HTTP, and response error classes.
- The recommendation prompt receives a bounded, serialized Customer Intelligence snapshot rather than individual Customer records.
- The snapshot includes timezone, date inclusivity, stored Customer scope/distributions, stored lifetime-value caveats, sentiment-label caveats, unavailable metric reasons, and source metadata.
- Demo Customers are forced out of recommendation context with `include_demo=False`.
- Empty or insufficient Customer scopes return `status="insufficient_data"` and perform no Groq request.
- Generated text is constrained to the existing conversation output limit and checked for unsupported purchase, repeat-purchase, retention, churn, verified-lifetime-value, and measured-sentiment claims.
- The response distinguishes generated recommendations from insufficient evidence and lists explicit limitations.

**Endpoint**

- Added `POST /api/analytics/customers/recommendations`.
- Request: optional `prompt` from 1–500 characters.
- Insufficient-data response: HTTP 200, `status="insufficient_data"`, no recommendation/model, explicit limitations.
- Generated response: HTTP 200, `status="generated"`, recommendation text, model, and limitations.
- Groq failures retain existing mappings:
  - unavailable/429/rate or connection: HTTP 503
  - timeout: HTTP 504
  - authentication/response/invalid/empty: HTTP 502

**Source and limitation behavior**

- Stored segment labels are described only as stored metadata.
- Stored lifetime_value is described only as stored metadata, not revenue or CLV.
- Stored sentiment labels are described only as stored metadata, not measured sentiment.
- Repeat purchase, activity, retention, churn, engagement, measured sentiment, and verified lifetime value remain unavailable.
- Recommendations must communicate uncertainty and do not present unavailable behavior as established fact.

**Files changed**

- `backend/app/services/groq.py`
- `backend/app/schemas/analytics.py`
- `backend/app/api/routes/analytics.py`
- `backend/tests/test_customer_recommendations.py`
- `PROJECT_COMPLETION_ROADMAP.md`

**Files not changed**

- No frontend file.
- No Groq account, key, billing, quota, or provider configuration.
- No Ollama or second provider.
- No database model, migration, seed, or real database record.
- No live provider call.

**Mocking strategy**

- Route tests monkeypatch `generate_customer_recommendations()` for valid context and provider-failure mapping.
- Empty/demo scopes verify the route exits before invoking the Groq function.
- Direct service tests monkeypatch `_generate_chat_completion()` to return mock `GeneratedText` and verify unsupported-purchase/churn output is rejected.
- All tests use isolated temporary SQLite databases.

**Commands executed**

- `Set-Location D:\Projects\BizzGrowthAI\backend; .\.venv\Scripts\python.exe -m pytest -q tests/test_customer_recommendations.py tests/test_analytics.py tests/test_analytics_api.py`
- `Set-Location D:\Projects\BizzGrowthAI\backend; .\.venv\Scripts\python.exe -m pytest -q tests/test_groq_routing.py tests/test_customer_recommendations.py tests/test_analytics.py tests/test_analytics_api.py`

**Actual test results**

- Recommendation and analytics suite: **28 passed, 1 existing Starlette/FastAPI TestClient deprecation warning**.
- Groq routing, recommendation, and analytics suite: **44 passed, 1 existing Starlette/FastAPI TestClient deprecation warning**.

**No-cost confirmation**

- No live Groq call was made.
- No external AI provider call was made.
- No paid service or billing/quota setting was used.
- No synthetic business data was persisted; test data was isolated.

**Remaining limitations**

- Recommendations do not infer purchase, activity, retention, churn, preference, or measured sentiment.
- Future transaction/activity/sentiment sources are required for behavior-based recommendations.
- Task 6 frontend Customer Intelligence UI is not implemented.
- Task 5 does not constitute a verified customer behavior or purchasing analysis.

#### Phase 10 — Task 6 Customer Intelligence frontend

**Status:** COMPLETE for the existing backend Customer Intelligence API and recommendation response.

**Implementation**

- Replaced the hardcoded Customer screen fixture array, demo segment rings, churn claim, upsell claim, and sample lifetime/sentiment table.
- Added frontend types for `CustomerIntelligence` and `CustomerRecommendation`.
- Exported `CustomersScreen` for isolated frontend testing.
- Connected `/api/analytics/customers/intelligence?include_demo=false&limit=500` to the Customer screen.
- Connected `POST /api/analytics/customers/recommendations` to a recommendation action.
- Displays eligible non-demo Customer count.
- Displays stored segment labels and distribution counts only.
- Labels lifetime value as unverified stored metadata with unavailable currency.
- Labels sentiment as stored labels, not measured sentiment.
- Displays unavailable repeat-purchase, activity, retention, churn, verified-LTV, engagement, and measured-sentiment reasons.
- Handles loading, API error, insufficient/empty data, recommendation loading/error, insufficient recommendations, and generated recommendations.
- Added a 15-second timeout to intelligence and recommendation requests.
- No individual Customer table is fabricated; no individual names/emails are displayed from the aggregate endpoint.

**Files changed**

- `frontend/src/app/page.tsx`
- `frontend/src/app/page.test.tsx`
- `frontend/src/app/globals.css`
- `PROJECT_COMPLETION_ROADMAP.md`

**Files not changed**

- No backend API/service or schema changed in Task 6.
- No Groq provider call was made.
- No database model, seed, or real record changed.
- No synthetic customer data was persisted.

**Frontend tests**

- Customer Intelligence API loading.
- Stored segment and count rendering.
- Stored lifetime-value/sentiment labels.
- Unavailable metric rendering.
- Demo exclusion query.
- No hardcoded customer names or lifetime values.
- Empty/insufficient customer data.
- API error state.
- Generated and insufficient recommendation responses.

**Commands executed**

- `Set-Location D:\Projects\BizzGrowthAI\frontend; npm test -- src/app/page.test.tsx`
- `Set-Location D:\Projects\BizzGrowthAI\frontend; npm run lint`
- `Set-Location D:\Projects\BizzGrowthAI\frontend; npx tsc --noEmit`

**Actual test results**

- Frontend Vitest: **46 passed** in 15.22 seconds.
- ESLint: **passed**.
- TypeScript: **passed**.

**Contract mismatch**

- No backend contract mismatch was found. Existing `CustomerIntelligenceResponse` and `CustomerRecommendationResponse` fields were sufficient for the UI.

**No-cost confirmation**

- No live Groq request was made.
- No external AI/provider call was made.
- No paid service or billing/quota setting was used.
- Recommendation tests mock all provider-facing behavior.

**Remaining work**

- Task 7 backend tests remain.
- Task 8 frontend reconciliation tests remain.
- Real purchase/activity/retention/churn/verified-LTV/measured-sentiment metrics remain blocked by future source models.
- Task 6 does not mark business customer behavior verified.

#### Phase 10 — Task 7 backend Customer Intelligence regression tests

**Status:** COMPLETE for backend test coverage. No production behavior was changed.

**Coverage added**

- Customer count and stored-segment distribution with real and demo rows.
- Demo Customer exclusion and demo lifetime-value/sentiment exclusion.
- Stored lifetime value labeled as metadata, with currency unavailable and no CLV/revenue claim.
- Stored sentiment distribution labeled as metadata, not measured sentiment.
- Empty Customer dataset and insufficient/empty scope behavior.
- Repeat-purchase, activity, retention, churn, engagement, verified-LTV, and measured-sentiment unavailable states.
- Date boundary, timezone, invalid range/timezone/limit, and bounded distribution coverage inherited and strengthened.
- Customer Intelligence context contains aggregate/source metadata but not Customer names, email addresses, phone numbers, or individual records.
- Recommendation context stays within the 12,000-character service guard.
- Empty/demo Customer scopes avoid Groq invocation.
- Groq provider failures and mocked responses remain covered.
- Unsupported purchase/churn claims are rejected by the mocked Groq service validation.
- Read-only endpoints reject mutation methods.

**Files changed**

- `backend/tests/test_analytics.py`
- `backend/tests/test_customer_recommendations.py`
- `PROJECT_COMPLETION_ROADMAP.md`

**Production files changed**

- None. The Task 7 scope was tests and roadmap only.

**Commands executed**

- `Set-Location D:\Projects\BizzGrowthAI\backend; .\.venv\Scripts\python.exe -m pytest -q tests/test_analytics.py tests/test_analytics_api.py tests/test_customer_recommendations.py tests/test_groq_routing.py`

**Actual test result**

- **48 passed, 1 existing Starlette/FastAPI TestClient deprecation warning** in 10.43 seconds.

**Defect probe reported separately**

- A temporary blank-prompt test found that whitespace-only recommendation prompts pass Pydantic's `min_length` check before no-Customer guards or Groq validation.
- Per the strict Task 7 scope, no production schema change was made and no test was retained for this pre-existing defect.
- This should be handled only by a later explicitly scoped validation fix.

**No-cost confirmation**

- All Groq calls were mocked or prevented by insufficient/demo guards.
- No live provider/API request was made.
- No synthetic or real database data was persisted outside temporary test databases.
- No paid service or billing/quota setting was used.

**Remaining limitations**

- Real purchase/activity/retention/churn/verified-LTV/engagement/measured-sentiment behavior is still unavailable and has only unavailable-state coverage.
- Cross-record isolation is covered by aggregate context tests; multi-user ownership isolation depends on the roadmap's later authentication/data isolation phases.
- Task 8 frontend reconciliation regression tests are complete; manual browser verification remains pending.

#### Phase 10 — Task 8 frontend reconciliation regression tests

**Status:** COMPLETE for mocked frontend reconciliation coverage. Manual browser/API verification remains pending.

**Coverage added**

- API-backed stored segment distribution and customer count.
- Stored lifetime-value and stored sentiment metadata labels.
- Unavailable repeat-purchase, activity, retention, churn, verified-LTV, engagement, and measured-sentiment states.
- Empty/insufficient Customer scope and disabled recommendation action.
- Loading and API error states.
- Recommendation generated and insufficient-data responses.
- Recommendation HTTP failure and timeout/fallback states.
- Demo exclusion query assertion.
- No hardcoded customer names, lifetime values, purchase, churn, revenue, or verified-recommendation claims.
- Unsupported fixture prevention for Aarav Mehta, Nisha Kapoor, Kabir Iyer, Meera Joshi, `₹82,400`, and hardcoded churn/upsell claims.

**Files changed**

- `frontend/src/app/page.test.tsx`
- `PROJECT_COMPLETION_ROADMAP.md`

**Production files changed**

- None.

**Command executed**

- `Set-Location D:\Projects\BizzGrowthAI\frontend; npm test -- src/app/page.test.tsx -t "Customer Intelligence"`

**Actual test result**

- Customer Intelligence describe block: **10 passed, 40 skipped** in 2.97 seconds.
- No lint or TypeScript verification was run, as required by the strict Task 8 scope.
- No full frontend suite was run.

**Mock and no-cost confirmation**

- All API responses were mocked.
- No live Groq or external provider call was made.
- No paid service or billing/quota setting was used.
- No synthetic business data was persisted.

**Pending verification**

- Manual browser/API reconciliation against running local UI/API data.
- Cross-screen responsive/manual review remains outside Task 8.
- Full frontend suite, ESLint, and TypeScript checks remain pending and were not run in this task.
- Production backend/frontend behavior was not changed.

### Phase 11 — Data Management and ML Workflows

The existing Data screen is only a CSV file picker/toast and lead-model controls. Audit it before building; do not treat it as an importer.

1. Approve supported formats, max file size/row count, encoding, formula/macro policy, retention, and allowed data categories. Decide whether Excel parsing needs a dependency.
2. Define upload security: extension plus content validation, safe filenames, temporary storage, CSV/Excel parser protections, timeouts/limits, cleanup, and non-executable storage.
3. Add upload API and file/import-batch metadata; do not store arbitrary file paths or bytes in DB without a documented reason. Ensure production storage durability is planned.
4. Implement schema/column detection, mapping to approved domain schemas, data types, required fields, normalization, row-level errors, and data-quality diagnostics.
5. Add a preview API/UI before import. Preview must show source file, sample rows, inferred mapping, missing values, duplicate candidates, and expected creates/updates without mutating production records.
6. Implement explicit cleaning/transformation and duplicate policies only after approval. Keep original values and traceability; never silently drop/alter rows.
7. Implement transactional import with idempotency, partial-failure policy, rollback, import report, source-row lineage, and user confirmation.
8. Add dataset/file list, replace/update handling, failed import recovery, safe deletion, and clear audit history.
9. Define EDA endpoints using bounded results: distributions, missingness, duplicate counts, correlations only when valid, and safe visual summaries.
10. Define ML workflow metadata, feature/label selection, train/validation split, leakage checks, baseline models, evaluation, reproducibility, and model artifact lifecycle. Existing LeadScoringModel is process-local and currently trains on global database records; redesign it for dataset/version context before multi-user use.
11. Integrate the UI with real upload/preview/import/EDA/training APIs. Remove the toast-only fake import.
12. Test parser security, invalid/malicious files, size limits, data types, mapping, duplicates, transactions/rollback, idempotency, provenance, EDA, model evaluation, and empty datasets.
13. Manually verify upload → preview → confirmed import → import report → dataset/record refresh.

#### Phase 11 — Task 1 import policy

**Status:** Proposed policy drafted for evaluation. Upload and parser implementation is not started.

**Approved defaults for planning**

1. **Supported formats**
   - CSV and XLSX only.
   - CSV: one header row and one rectangular table per file.
   - XLSX: current import implementation accepts only single-worksheet workbooks and rejects encrypted, password-protected, or non-readable workbooks.
   - Unsupported extensions, misleading MIME types, embedded executables, macros, and archive/binary mismatches are rejected.

2. **File and row limits**
   - Maximum file size: 10 MB per file.
   - Maximum: 10,000 data rows per sheet.
   - Header-only CSV/XLSX sheets are allowed for preview but produce no imported records.
   - Multiple worksheets are currently rejected until the API supports explicit worksheet selection; no sheet is silently ignored or merged.
   - Oversized files, extra-sheet limits not yet approved, or truncated data are rejected or marked unprocessable rather than partially imported.

3. **Encoding and malformed data**
   - CSV decoding: UTF-8; UTF-8 BOM is supported.
   - Invalid UTF-8, missing/duplicate headers, unescaped quoted fields, mixed encoding, and NUL/control characters are rejected or row-reported according to the parser policy.
   - CSV dialect detection must remain conservative: comma-separated, quoted fields and CRLF/LF accepted. Never silently reinterpret a malformed delimiter as valid data.
   - XLSX text/cell values must be parsed as values, not formulas.
   - Malformed rows are not silently dropped; preview must show row number, source value, and validation error.

4. **Excel formula and macro policy**
   - Never execute formulas or macros.
   - Macro-enabled `.xlsm` and binary `.xlsb` files are not supported.
   - `.xlsx` formula cells may be previewed only from their cached value. Formula results must not be recalculated.
   - External workbook links, DDE, OLE objects, ActiveX, embedded scripts, and formula-driven file references are rejected or flagged and never executed.
   - Imported formulas are not stored as executable formulas.

5. **Temporary files**
   - Upload files are written to a dedicated temporary directory outside source/business tables.
   - Temporary storage must use generated random filenames, size/content validation, no executable permissions, and automatic cleanup.
   - A short preview-session retention is recommended; exact retention requires approval.
   - Temporary files must be deleted after preview failure, preview expiry, confirmed import completion/failure, or cleanup job.
   - Temporary files are not import provenance and must not be retained as arbitrary database paths.

6. **Allowed business-data categories and required fields**
   - `Leads`: `name`, `email`, `source`, optional `phone`, `status`, `engagement_score`, and `is_demo=False` for validated imported records. Existing statuses are `new`, `contacted`, `interested`, `converted`, `lost`; engagement score is 0–100.
   - `Customers`: `name`, `email`, optional `phone`, optional `segment`, optional `lifetime_value >= 0`, optional `sentiment` (`Positive`, `Neutral`, `Negative`), and `is_demo=False`.
   - `Products`: `name`, `category`, `price > 0`, optional `description`, optional `in_stock=true`, and `is_demo=False`.
   - Transactions, orders, sales, refunds, invoices, and activity records are not approved for Phase 11 Task 1. They remain blocked until canonical schemas are decided.
   - Follow-ups and campaign/social records are deferred; importing them would add behavior/publishing data without the required canonical source and ownership decisions.

7. **Duplicate detection and import policy**
   - Existing records must never be silently overwritten.
   - Default policy: append/new-create only, after preview.
   - Duplicate candidates are not automatically changed or deleted.
   - Exact duplicate identity keys remain pending approval:
     - Leads/Customers: approved normalization of email plus a documented fallback identity.
     - Products: approved SKU/product identity key; the existing model currently has no SKU, so name/category must not be assumed unique.
   - Pending clarification: whether duplicates are skipped, rejected for the whole import, reported for explicit per-row choice, or flagged for later merge. No behavior is approved yet.
   - Replace/import-from-scratch semantics remain pending; they require an approved dataset version and explicit confirmation.

8. **Excel parsing dependency**
   - The zero-cost first choice is an open-source maintained Python XLSX reader such as `openpyxl`, but this is not yet a dependency installation or version decision.
   - CSV requires only the Python standard library.
   - The XLSX parser must read workbook values without formulas/macros/external links and must enforce zip/XML size and worksheet limits.
   - Add no paid parser, provider, or fallback.
   - Whether Excel support is retained if dependency/bundle constraints appear remains pending project approval.

**Pending owner decisions**

1. Temporary preview retention duration and cleanup schedule.
2. Maximum worksheet count and total workbook size/row policy across worksheets.
3. Duplicate handling: skip, reject, report-for-user-choice, or merge.
4. Canonical identity keys for Leads, Customers, and Products.
5. Whether import is append-only or includes a future approved replace mode.
6. Whether partial row imports are allowed or every valid preview row must pass before confirmation.
7. Canonical timezone/date parsing rules for any future date fields.
8. Whether transactions/activity schemas belong in Phase 11 or later after pending source/ownership decisions.
9. Whether `openpyxl` is approved for the manifest and pinned minimum/version ceiling.
10. Data retention, file deletion policy, and whether preview files may be retained for retry/audit.

**Phase 11 Task 1 handoff**

- **Files changed:** `PROJECT_COMPLETION_ROADMAP.md` only.
- **Implementation status:** policy/documentation only.
- **Approved for planning:** CSV/XLSX, 10 MB/file, 10,000 rows/sheet, UTF-8 BOM support, no formula/macro execution, preview plus confirmation, and no silent overwrite.
- **Unresolved:** temporary retention duration, worksheet count, duplicate keys/actions, append/replace final behavior, partial imports, date schemas, transaction categories, and XLSX dependency approval.
- **Next task:** Phase 11 Task 2 — define upload security and temporary-storage protections. Task 2 is complete in this handoff; do not implement it.

#### Phase 11 — Task 2 secure upload and temporary-storage design

**Status:** Complete as architecture/documentation only. No endpoint, model, parser, UI, test, dependency, or production setting was changed.

**1. Temporary storage location and lifecycle**

- Add a dedicated import staging root under the backend application storage area, separate from source/business tables and image storage.
- Proposed default location: `backend/storage/import-previews/` or a separately configured writable directory.
- The exact environment name and deployment volume remain a Task 2 implementation decision.
- Use a fixed application-level root resolved and checked once at startup. Reject configuration if the resolved path escapes the approved storage parent or is not writable.
- Create one server-generated preview-session directory beneath the staging root. Store original bytes and bounded normalized preview metadata separately.
- Recommended preview lifetime: 30 minutes. A cleanup job or startup sweep must remove expired sessions and orphaned temporary files.
- Delete staged files:
  - immediately after preview/parse failure;
  - after successful confirmed import;
  - after failed confirmed import;
  - on explicit discard/delete;
  - after preview-session expiration;
  - on orphan cleanup.
- Keep temporary files outside the database and never store arbitrary user paths or original filenames in database/file-key fields.

**2. Server-generated filenames**

- Never concatenate or trust the uploaded filename, supplied path, original basename, MIME value, worksheet name, or URL segment.
- Generate a random 128-bit or stronger opaque filename for each stored upload, for example `<random-hex>.csv` or `<random-hex>.xlsx` selected only after signature validation.
- Reject any original filename containing path separators or traversal components; never use it as a storage key.
- Store the original name only as bounded display metadata after stripping control characters and limiting length; never use it for filesystem resolution.
- Preview and import routes accept opaque session/file identifiers, then look up a server-side temporary metadata record or resolve a validated generated path beneath the staging root.
- Reject IDs that contain separators, non-hex/non-UUID characters, or attempted traversal.

**3. Extension, MIME type, and signature validation**

- All three signals must be consistent:
  - allowlisted extension from the server: `.csv` or `.xlsx`;
  - allowlisted declared MIME only as an advisory hint;
  - file-signature/content validation against the actual format.
- CSV:
  - Advisory MIME: `text/csv`, `application/csv`, or `application/vnd.ms-excel` from a browser may be accepted only as a hint.
  - Require UTF-8 decoding with optional BOM.
  - Reject invalid UTF-8 and NUL/control characters.
  - Use a fixed comma dialect; do not guess semicolon/tab/or arbitrary delimiter formats.
- XLSX:
  - Advisory MIME: `application/vnd.openxmlformats-officedocument.spreadsheetml.sheet`.
  - Require ZIP signature `50 4B 03 04`, `50 4B 05 06`, or `50 4B 07 08` and valid XLSX OOXML structure.
  - Reject `.xlsm`, `.xlsb`, `.xls`, encrypted/password-protected workbooks, executable/archive mismatches, and all macro-enabled packages.
- File-signature mismatch, extension mismatch, declared MIME mismatch, or parser failure returns a generic invalid-file response.
- MIME values supplied by the client are never trusted for storage, extraction, or execution decisions.

**4. CSV/XLSX parser protections and malformed-file behavior**

- Enforce a read limit of 10 MB before decoding or extraction.
- Enforce 10,000 data rows per selected worksheet/sheet.
- CSV parser:
  - single header row;
  - missing/duplicate headers reject the preview;
  - conservative comma dialect;
  - quoted fields bounded in length;
  - row number and bounded validation detail in preview;
  - no silent row dropping;
  - malformed quoting or inconsistent field counts reject or row-report, never auto-repair silently.
- XLSX parser:
  - open in read-only/value-only mode;
  - disable formula recalculation and external-link/macros;
  - read cached values only; do not execute formulas or evaluate DDE/links;
  - validate package structure and worksheet names before row iteration.
- Oversized, truncated, unreadable, malformed, password-protected, macro-enabled, or invalidly structured files are preview failures.
- Errors must be generic at the API boundary: invalid format, size exceeded, row limit exceeded, malformed file, or preview expired.
- Do not return parser stack traces, file paths, workbook internals, temporary names, or system errors.

**5. Row, worksheet, ZIP, and cell limits**

- Approved limit: 10,000 data rows per sheet.
- Recommended limit: 10 worksheet previews per XLSX workbook.
- Recommended total workbook limit: 100,000 data rows across selected worksheets.
- A maximum of 1,000 columns or an explicit lower safe column bound should be applied; the exact bound remains an implementation decision.
- Per-cell text length should be bounded and normalized before display, matching each approved domain-field maximum.
- XLSX ZIP protections:
  - reject encrypted or unsupported ZIP entries;
  - enforce decompressed-package bytes and uncompressed entry count;
  - reject excessive compression ratios and nested archives;
  - reject duplicate ZIP entry names and unsafe internal path names;
  - enforce member count and member-size limits;
  - reject external relationships/links and unexpected executable package parts.
- Use recommended limits until owner approval:
  - 10 worksheets;
  - 100,000 total data rows;
  - 1,000 columns;
  - 1 MB per cell or lower domain-derived limit;
  - 100 MB maximum decompressed OOXML package.

**6. Non-executable storage and cleanup**

- Create staging directories outside any static/public/web-served directory.
- Store uploads with no execute permission and no executable extension.
- Do not add a static-file mount or direct filesystem URL for staging files.
- Read and write only through the server's resolved staging root.
- Open files with exclusive creation or random-session writes; reject symlinks and replace-existing keys.
- Run cleanup under a bounded batch and delete only resolved preview-session directories.
- Cleanup must handle partial files, tombstone names, and expired metadata safely.
- Cleanup should not call broad recursive deletion of workspace/repository roots or arbitrary paths.

**7. Unauthorized file access while authentication is deferred**

- Authentication and ownership enforcement remain deferred to the final development phase.
- Until authentication exists, no public static staging URL or predictable sequential file ID may expose uploads.
- Future/implementation-time access may use a high-entropy, server-generated preview/import token tied to a short-lived preview session.
- Preview, import-confirm, and discard actions must require the same opaque session token and reject mismatched or expired sessions.
- The design does not claim full user authorization; it reduces unauthenticated discovery only and must be replaced by authenticated ownership checks in Phase 14.
- Do not expose preview/import state by filename or sequential ID.
- CORS, request-size limits, and method restrictions must not be described as authentication.

**8. Safe API error responses**

- Use stable, sanitized statuses/details:
  - 400 for malformed request syntax;
  - 413 for size/row/package limits;
  - 422 for invalid format/encoding/headers/cells;
  - 410 for expired preview session;
  - 404 for unknown opaque session, without distinguishing another user's session;
  - 500 for bounded internal service failure.
- Never include absolute temp paths, original system paths, parser exceptions, ZIP member names, SQL statements, or environment values.
- Log security diagnostics separately with correlation IDs, not uploaded bytes or sensitive source data.
- Reject control characters and browser-active content in preview/error text.

**Pending owner decisions**

1. Exact preview retention TTL.
2. Maximum worksheets and total workbook row count, after recommending 10 worksheets and 100,000 rows.
3. Per-cell and decompressed-package limits.
4. Whether preview sessions are scoped to browser/client token only until authentication.
5. Temporary staging root environment/configuration name.
6. Cleanup schedule and orphan cleanup policy.
7. Whether XLSX formula cached values are accepted or formula cells are blocked entirely.
8. Whether encrypted, password-protected, external-link, and unusual OOXML parts are rejected or previewed with a warning.
9. Duplicate/import confirmation behavior remains from Task 1 pending.

**Phase 11 Task 2 handoff**

- **Files changed:** `PROJECT_COMPLETION_ROADMAP.md` only.
- **Implementation status:** secure-upload architecture documented only.
- **Preserved Task 1 approvals:** CSV/XLSX; 10 MB; 10,000 rows/sheet; UTF-8/BOM; no formula/macro execution; preview/confirmation; no silent overwrite.
- **Recommendations:** 30-minute preview sessions, 10 worksheets, 100,000 total rows, random opaque IDs, non-executable staging, and read-only OOXML processing.
- **Unresolved:** final TTL, worksheet/total limits, per-cell/package limits, session scoping, and deployment storage configuration.
- **Next task:** Phase 11 Task 3 — add upload API and import-batch/file metadata design. The metadata foundation is complete in this handoff; upload APIs and domain imports are deferred.

#### Phase 11 — Task 3 import metadata database foundation

**Status:** COMPLETE for metadata models and SQLite schema creation. Upload APIs, preview, parsing, validation, and domain imports are not implemented.

**Models added**

- `BusinessDataset`
  - Logical dataset identity and description.
  - `is_active` supports a future active-dataset decision.
- `DatasetVersion`
  - Stable version number per dataset.
  - Status: `draft`, `importing`, `ready`, `failed`, or `archived`.
  - `is_active` marks the selected version.
  - Unique `(dataset_id, version_number)` constraint.
- `ImportBatch`
  - Links to a `DatasetVersion`.
  - Stable unique `idempotency_key` prevents duplicate batch execution.
  - Status and JSON summary/error metadata plus start/completion timestamps.
- `UploadedFile`
  - Links to an import batch.
  - Stores original display name, server-generated `storage_key`, SHA-256, MIME/type/format, byte size, selected worksheet, and status.
  - Does not store uploaded file bytes.
  - Unique batch/SHA-256/sheet metadata prevents same-file/same-sheet duplicate registration within a batch.
- `SourceRow`
  - Links to dataset version, import batch, and uploaded file.
  - Stores source row number, worksheet name, raw/normalized JSON, target table/name and target record ID, status, and validation error JSON.
  - Provides traceability from an imported domain record back to dataset, batch, file, sheet, and source row.

**Isolation and provenance decisions**

- Dataset isolation is represented by `DatasetVersion.dataset_id` and every `SourceRow` explicitly linked to a `dataset_version_id`.
- Multiple uploaded files belong to one logical import batch and dataset version.
- Source-row target identity is intentionally polymorphic through `target_table` and `target_record_id`; this avoids premature foreign keys to unsupported/domain-specific models.
- No existing Lead, Customer, Product, FollowUp, or other business record is altered or assigned a dataset column in Task 3.
- Future Task 4+ must link successfully imported domain rows through `SourceRow.target_table` and `target_record_id`, while leaving preview/rejected rows unlinked.

**Idempotency**

- `ImportBatch.idempotency_key` is globally unique.
- Reusing the same key must not create a second batch.
- Uploaded-file SHA-256 and size metadata support future duplicate-file detection.
- Stable batch/file metadata is not a substitute for future transactional duplicate-row policies.

**SQLite/schema evolution**

- `Base.metadata.create_all(bind=engine)` creates the new metadata tables on startup.
- Existing business tables and records are preserved.
- New status indexes are created with SQLite `CREATE INDEX IF NOT EXISTS` in `init_db()`.
- This task does not introduce Alembic or another migration dependency.
- Existing/new databases are not assumed migration-safe merely by `create_all`; future column/table changes require reviewed explicit migrations.
- The implementation is metadata-only and does not backfill or change existing records.

**Files changed**

- `backend/app/models/entities.py`
- `backend/app/models/__init__.py`
- `backend/app/database/connection.py`
- `backend/tests/test_import_metadata.py`
- `PROJECT_COMPLETION_ROADMAP.md`

**Files not changed**

- No API route or schema.
- No upload parser or temporary-file implementation.
- No preview, domain import, EDA, or ML implementation.
- No frontend file.
- No existing business model field or seed behavior.
- No dependency manifest or dependency installation.

**Tests executed**

- `Set-Location D:\Projects\BizzGrowthAI\backend; .\.venv\Scripts\python.exe -m pytest -q tests/test_import_metadata.py`
- Result: **6 passed**.

**Pending verification**

- Run existing startup/schema tests on a clean and representative legacy SQLite database.
- Verify constraint/index creation after partial or interrupted initialization.
- Add duplicate batch/file row constraints as domain import behavior is implemented.
- Decide whether source-row normalized JSON and raw JSON must be retained or redacted for PII.
- No upload API or real import execution is implemented or verified.

#### Phase 11 — Task 4 schema detection, mapping, validation, and diagnostics

**Status:** IMPLEMENTED as read-only preview-processing logic. No upload parser/API, database mutation, or domain import is included.

**Implementation**

- Added `backend/app/services/import_processing.py`.
- Detects an approved category from headers or accepts an explicit category.
- Maps source headers to existing Lead, Customer, and Product fields using bounded alias dictionaries.
- Reports mapped columns, unmapped columns, missing required columns, and row-level errors/warnings.
- Preserves raw source values in preview results.
- Normalizes only approved fields:
  - Leads: name, email, source, phone, status, engagement score.
  - Customers: name, email, phone, segment, lifetime value, sentiment.
  - Products: name, category, description, price, in_stock.
- Imported records are normalized with `is_demo=False`; no demo or synthetic source is introduced.
- Validates email format, text lengths, Lead statuses, engagement range, Customer lifetime value, Product price, sentiment, and stock booleans.
- Detects duplicate candidates within the source file.
- Detects existing Lead/Customer email matches and existing Product name/category matches through read-only database queries.
- Duplicate candidates do not mutate, create, update, overwrite, or delete records.
- Reports valid, invalid, and duplicate row counts.

**Data provenance behavior**

- Raw source values remain in preview `raw`.
- Normalized values are separate and returned only for fully valid rows.
- Errors, warnings, source row number, duplicate kind, and target ID remain attached to preview results.
- No source file, batch, dataset, or uploaded-file metadata is written by this service.
- Task 3 metadata models remain the future persistence/linkage point.

**Unresolved decisions**

- Final duplicate identity and merge/skip/reject behavior.
- Product duplicate keys may require an approved SKU or stronger identity than name/category.
- Partial-row import versus all-valid confirmation.
- PII retention/redaction for raw and normalized JSON.
- Formula/Excel parsing and worksheet behavior remain outside this Task 4 implementation.

**Verification status**

- No tests, lint, TypeScript, or verification commands were run.
- Verification remains pending for alias mapping, malformed rows, duplicates, existing-record reads, empty headers, and no-mutation behavior.
- Task 5 preview APIs/UI implementation was not started.

**Files changed**

- `backend/app/services/import_processing.py`
- `PROJECT_COMPLETION_ROADMAP.md`

#### Phase 11 — Tasks 5–7 preview, cleaning, and transactional import

**Task 5 status:** IMPLEMENTED for CSV/XLSX preview and the existing Data screen. Verification is pending.

**Task 6 status:** IMPLEMENTED with deterministic, conservative preview transformations. Verification is pending.

**Task 7 status:** IMPLEMENTED for explicit confirmation and transactional imports. Verification is pending.

**Preview API**

- `POST /api/imports/preview`
- Accepts raw CSV/XLSX bytes, `filename`, optional `category`, dataset name, and `X-Idempotency-Key`.
- Enforces the 10 MB file limit.
- Uses stdlib CSV parsing and a dependency-free XLSX package parser.
- Reuses `validate_and_normalize_rows()` from `import_processing.py`.
- Creates no Lead, Customer, or Product business record.
- Creates metadata for `BusinessDataset`, `DatasetVersion`, `ImportBatch`, `UploadedFile`, and `SourceRow`.
- No uploaded file bytes are stored in the database.
- Existing preview batches are reusable through the stable idempotency key.

**Preview UI**

- Existing Data screen now accepts `.csv` and `.xlsx`.
- Category selection supports Leads, Customers, and Products.
- Shows source filename/format/category, mapped/unmapped/missing columns, valid/invalid/duplicate counts, sample row errors, transformations, normalized values, and expected effects.
- Preview data must be confirmed explicitly before import.
- Confirm is disabled for invalid rows, duplicate candidates, missing valid rows, loading, or error states.

**Cleaning and transformation rules**

- Headers are lowercased and normalized for hyphens/spaces/slashes.
- Text fields are trimmed and bounded by existing model lengths.
- Emails are trimmed and normalized to Pydantic/email-validator normalized form.
- Lead status is lowercased and normalized to underscore form.
- Lead engagement score defaults to 50 only when omitted/blank.
- Customer lifetime value defaults to 0 only when omitted/blank.
- Customer segment defaults to `New` only when omitted/blank.
- Customer sentiment defaults to `Neutral` only when omitted/blank.
- Product stock defaults to `true` only when omitted/blank.
- Unsupported/ambiguous values remain invalid.
- Duplicate candidates are never discarded or overwritten during preview.
- Original raw values remain in `SourceRow.raw_json`; normalized values remain in `SourceRow.normalized_json`.

**Conservative duplicate/import policy**

- Existing email/name/category matches are marked as duplicates and require no execution.
- Duplicate rows within the preview file are marked separately.
- Confirm rejects any preview containing invalid or duplicate rows.
- Partial row imports are disabled.
- Confirm never overwrites existing records.
- Replace behavior is not implemented.
- This policy remains pending approval if partial import or explicit duplicate decisions are later required.

**Transactional import**

- `POST /api/imports/{batch_id}/confirm`.
- Rechecks batch and idempotency key.
- Completed batches return the existing import report and cannot execute twice.
- Failed/cancelled batches cannot be confirmed.
- Import runs in one database transaction.
- Valid Lead, Customer, or Product rows are inserted with `is_demo=False`.
- Imported rows receive `dataset_version_id` and `source_row_id`.
- Source rows receive `target_table`, `target_record_id`, and `imported` status.
- Dataset version is activated and marked ready on success.
- On SQLAlchemy/integrity failure, transaction rollback prevents partial business records.
- Failure metadata marks the batch failed and source rows failed/rejected without creating misleading ready versions.
- Import reports include imported, rejected, duplicate, and failed counts.

**XLSX implementation boundary**

- Implemented dependency-free XLSX package parsing for single-worksheet workbooks; multi-worksheet files are rejected pending explicit sheet selection.
- Formula values are not recalculated.
- Workbook ZIP/XML size, worksheet count, data row, column, and cell limits are enforced.
- XLSX password protection, macros, external links, unsafe package paths, and malformed OOXML are rejected where detected.

**Files changed**

- `backend/app/services/import_files.py`
- `backend/app/services/import_processing.py`
- `backend/app/api/routes/imports.py`
- `backend/app/schemas/imports.py`
- `backend/app/main.py`
- `backend/app/core/config.py`
- `backend/app/models/entities.py`
- `backend/app/database/connection.py`
- `frontend/src/app/page.tsx`
- `frontend/src/app/globals.css`
- `PROJECT_COMPLETION_ROADMAP.md`

**Verification status**

- No tests, lint, TypeScript, or verification commands were run.
- Pending verification: parser edge cases, ZIP limits, preview transaction behavior, idempotency, rollback, legacy SQLite migrations, UI states, and no-mutation preview behavior.
- Tasks 8+ were not started.

**Dependency:** Decisions 1–7 above. Phase 12 depends on this ingestion and provenance work.

#### Phase 11 — Tasks 8–10 dataset management, EDA, and ML metadata

**Task 8 status:** IMPLEMENTED for dataset listing/details/history, ready-version activation, soft archive/restore, safe updates, and audit records.

- Added `DatasetAuditRecord` for append-only action history.
- Dataset deletion is intentionally not a hard-delete operation.
- Archiving preserves imported records and source provenance.
- Replacement is represented through version activation; no imported records or unrelated datasets are deleted.

**Task 9 status:** IMPLEMENTED for bounded, dataset-version-scoped EDA.

- EDA uses only Lead, Customer, and Product records linked to `dataset_version_id` and `source_row_id`.
- Responses include row counts, column types, missing values in the sample, distributions, duplicate email counts, and numeric summaries.
- Revenue, refund, repeat-purchase, retention, churn, and correlation remain unavailable.
- Query limit is bounded to 500 rows per domain table.

**Task 10 status:** IMPLEMENTED for dataset-aware lead ML metadata and explicit selected-version training.

- Added `MLWorkflow` metadata for training dataset/version, target column, feature columns, model type, metadata, evaluation, artifact status/key, and status.
- Lead training can accept `dataset_version_id`.
- Explicit imported dataset training uses only non-demo, non-training-sample, source-linked Lead records from that version.
- No fallback to demo/training records is used for an explicitly selected imported version.
- Legacy training without `dataset_version_id` preserves the existing historical/demo fallback behavior.
- Lead scoring uses source and engagement score; no new accuracy or result is fabricated.
- Artifact lifecycle is metadata-only in this phase.

**Files changed**

- `backend/app/models/entities.py`
- `backend/app/models/__init__.py`
- `backend/app/database/connection.py`
- `backend/app/api/routes/datasets.py`
- `backend/app/api/routes/eda.py`
- `backend/app/api/routes/ml_workflows.py`
- `backend/app/api/routes/leads.py`
- `backend/app/services/lead_scoring.py`
- `backend/app/main.py`
- `PROJECT_COMPLETION_ROADMAP.md`

**No verification run**

- No tests, lint, TypeScript, or other verification commands were run.
- No Task 11 UI integration or EDA/ML frontend implementation was performed.
- No Groq, paid API, external AI, or synthetic business data was used.

#### Phase 11 — Tasks 11–12 Data UI integration and regression coverage

**Task 11 status:** IMPLEMENTED as source/UI integration, execution verification pending.

- The Data screen integrates datasets, import preview/confirmation, dataset versions, EDA, and ML workflows.
- The CSV import toast placeholder was replaced with file selection and preview/confirmation UI.
- Dataset and active-version selection, loading/error/empty states, and refresh after successful import were added.
- The UI uses existing backend APIs and does not display hardcoded business metrics.
- No live Groq call or external AI call is made.

**Task 12 status:** IMPLEMENTED as test coverage authored, not executed.

- Added backend coverage for upload limits, malformed CSV, preview no-mutation, duplicate confirmation, idempotency, provenance, dataset isolation, EDA source-linking, unavailable metrics, and ML dataset-version requirements.
- Added frontend coverage for dataset loading, active versions, EDA/workflow display, preview/confirm behavior, loading/invalid/empty states, and no hardcoded business values.
- No test, lint, TypeScript, or build command has been run for Tasks 11–12.

**Task 13 status:** IN PROGRESS — implementation review follows this handoff section.

**Files changed**

- `frontend/src/app/page.tsx`
- `frontend/src/app/globals.css`
- `frontend/src/app/page.test.tsx`
- `backend/tests/test_phase11_tasks.py`
- `PROJECT_COMPLETION_ROADMAP.md`

#### Phase 11 — Task 13 GitHub-based implementation review

**Review scope**

- Read-only worktree and repository inspection.
- No commit, push, reset, discard, overwrite, or branch operation.
- No test, lint, build, audit, or execution-based verification command.
- The project root is not a Git repository; the nested `frontend` directory is the only visible Git worktree.
- No GitHub remote was configured in the inspected nested frontend worktree.
- Accessible frontend Git history contains one local commit: `a991576` (`Initial commit from Create Next App`).
- No GitHub commit/PR/status evidence was available for backend or Phase 11 changes.

**Task 11 implementation correspondence**

- Dataset selection and active-version UI: implemented.
- CSV/XLSX file selection and preview: implemented.
- Preview counts, mapped/unmapped/missing columns, row errors, transformations, and expected effects: implemented.
- Explicit confirmation and import report display: implemented.
- Loading/error/empty/invalid states: implemented.
- EDA and workflow display: implemented.
- Refresh after successful import: implemented.
- Existing navigation and design patterns: preserved.

**Task 12 implementation correspondence**

- Backend test file authored: `backend/tests/test_phase11_tasks.py`.
- Existing metadata test remains at `backend/tests/test_import_metadata.py`.
- Tests cover 10 MB limits, malformed CSV, no-mutation preview, duplicate confirmation, idempotency, provenance, dataset isolation, EDA source-linking, unavailable metrics, and ML ready-version requirements.
- Test execution, lint, TypeScript, and build remain pending.

**Implementation findings**

- Dataset, ImportBatch, UploadedFile, SourceRow, DatasetAuditRecord, and MLWorkflow models are present.
- Dataset/file, EDA, ML, import preview/confirm, and Data UI surfaces are present.
- Existing Lead, Customer, and Product models have optional dataset/source lineage fields.
- Existing demo seeding and legacy lead-scoring fallback remain preserved.
- Explicit dataset-version lead training uses source-linked, non-demo, non-training-sample Lead records.
- No Ollama or paid provider was introduced.

**Accidental-change review**

- Existing frontend worktree changes include `next.config.ts`, package manifests, application CSS/layout/page files, test files, and Vitest setup.
- These entries were already present or part of earlier project work.
- Task 11–12 additionally changed `frontend/src/app/page.tsx`, `frontend/src/app/globals.css`, `frontend/src/app/page.test.tsx`, plus backend and roadmap files.
- The project root and backend directory are not Git repositories, so no root/backend commit or diff status is available.
- No commit was created.

**Roadmap accuracy**

- Roadmap records Tasks 11–12 implementation and verification pending.
- Task 13 review is complete.
- Task 12 test code exists but has not been executed.
- Task 11 UI exists but has not received execution/manual verification.
- Phase 12 is not started.

**Remaining risks**

- Parser/ZIP/rollback/idempotency/legacy-SQLite behavior remains unverified.
- Partial import and replace behavior remain unresolved.
- Dataset delete is archive/restore, not hard deletion.
- One-active-version consistency may need stronger enforcement.
- ML artifact storage is metadata-only.
- Authentication/ownership isolation remains deferred.
- Raw source JSON/PII retention needs approval.
- Execution-based backend/frontend verification remains pending.

#### Phase 11 — Data screen and theme runtime hotfix

**Status:** IMPLEMENTED; focused runtime verification complete.

- Replaced the raw inline `<script>` in the root layout with Next.js `Script` using the `beforeInteractive` strategy. The initializer retains the `bizzgrowth-theme` localStorage key and system color-scheme fallback; `suppressHydrationWarning` remains on the root `<html>`.
- Removed dataset UI from `Brand`, where dataset state was not in scope, and placed that UI inside `DataScreen`, which owns the dataset state. No duplicate or global dataset state was introduced.
- Source inspection confirmed `Brand` no longer references dataset state, the dataset UI is within `DataScreen`, and no raw `<script>` element remains in the frontend TSX inspected.
- No other immediately related misplaced dataset-state references or raw inline script elements were identified in that inspection.

**Files modified**

- `frontend/src/app/layout.tsx`
- `frontend/src/app/page.tsx`
- `PROJECT_COMPLETION_ROADMAP.md`

**Verification status**

- Reused the existing Next.js dev server already listening on port 3000 (PID 11360); did not start a duplicate server. `GET http://127.0.0.1:3000/` returned HTTP 200.
- Reloaded the app and exercised navigation to Data. The application rendered without a runtime crash; `Brand`, the Data heading, import card, and Datasets section were present. The empty-datasets state rendered.
- Verified `data-theme` follows system preference with no saved preference: `light` when emulated system preference was light and `dark` when it was dark; `bizzgrowth-theme` remained unset during these checks.
- Captured browser console errors and page errors during reloads and Data navigation: none observed. The earlier stale console event referring to a raw script was not reproduced after reload.
- No tests, builds, lint, or TypeScript checks were run. Hydration/visual-flash behavior beyond the observed browser render, explicit saved-theme override, and backend-backed dataset loading remain unverified.
- No live external API calls, paid services, billing changes, or Git operations were performed for this verification.

#### Phase 11 — Verification & remediation Priority 1 (backend runtime fixes)

**Status:** COMPLETE. Backend `pytest` suite passes after Priority 1 fixes.

- Wrapped CSV row iteration in `parse_csv()` (`backend/app/services/import_files.py`) with `try ... except csv.Error` raising `ImportFileError("CSV is malformed.")` so malformed quoted body rows return HTTP 422 instead of an unhandled `_csv.Error`.
- Updated `_column_types()` (`backend/app/api/routes/eda.py`) to access `column.columns[0].type` directly on SQLAlchemy `ColumnProperty` entries yielded by `inspect(model).column_attrs` instead of `column.property.columns[0].type`.
- Added missing `db.flush()` after `db.add(source_row)` in `create_ready_version()` (`backend/tests/test_phase11_tasks.py`) so `lead.source_row_id` receives the persisted `source_row.id` before commit.

**Files changed**

- `backend/app/services/import_files.py`
- `backend/app/api/routes/eda.py`
- `backend/tests/test_phase11_tasks.py`
- `PROJECT_COMPLETION_ROADMAP.md`

**Command executed**

- `Set-Location D:\Projects\BizzGrowthAI\backend; .\.venv\Scripts\python.exe -m pytest -q` (run outside sandbox because Windows `asyncio`/`TestClient` `socket.socketpair()` blocks inside the sandbox; all Groq/Cloudflare calls remain mocked)

**Actual test result**

- **271 passed, 2 existing Starlette/FastAPI deprecation warnings** in 54.55 seconds.
- Fresh focused verification on 2026-12-15:
  - `Set-Location D:\Projects\BizzGrowthAI\backend; python -m pytest -q tests/test_phase11_tasks.py::test_preview_rejects_malformed_csv tests/test_phase11_tasks.py::test_eda_uses_imported_source_linked_records_only`
  - **2 passed** in 30.44 seconds.

**Remaining pending priorities**

- Priority 2: Frontend ESLint errors/warnings in `DataScreen`.
- Priority 3: Frontend Vitest `DataScreen` failures.
- Priority 4: Frontend Next.js 16 Turbopack build `EACCES` investigation (before any config changes).
- Priority 5: Remaining Phase 11 gaps (dataset isolation, ML workflow integration, XLSX security, empty imports, refresh consistency) and manual E2E verification.

#### Phase 11 — Verification & remediation Priority 2 (DataScreen ESLint fixes)

**Status:** COMPLETE.

- Converted `loadDatasets()` and `loadDatasetDetails(datasetId)` in `frontend/src/app/page.tsx` into `useCallback` functions.
- Removed the stale `selectedDatasetId` dependency from `loadDatasets()` by updating the selected dataset through functional state:
  - Existing selections remain unchanged.
  - The first returned dataset is selected only when no selection exists.
- Deferred DataScreen initial and selected-dataset loading through `setTimeout(..., 0)` inside `useEffect`.
- Added both loader callbacks and `selectedDatasetId` to the relevant effect dependencies.
- Preserved existing API calls, refresh behavior, activation handling, import confirmation refreshes, loading states, and error states.

**Files changed**

- `frontend/src/app/page.tsx`
- `PROJECT_COMPLETION_ROADMAP.md`

**Command executed**

- `Set-Location D:\Projects\BizzGrowthAI\frontend; npm run lint`

**Actual test result**

- **ESLint passed with 0 errors and 0 warnings** on 2026-12-15.

**Remaining pending priorities**

- Priority 3: Frontend Vitest `DataScreen` failures.
- Priority 4: Frontend Next.js 16 Turbopack build `EACCES` investigation (before any config changes).
- Priority 5: Remaining Phase 11 gaps (dataset isolation, ML workflow integration, XLSX security, empty imports, refresh consistency) and manual E2E verification.

#### Phase 11 — Verification & remediation Priority 3 (DataScreen Vitest fixes)

**Status:** COMPLETE.

- Updated the dataset loading assertion in `frontend/src/app/page.test.tsx` to query the exact active option name `Imported Dataset · Active`.
- Added `aria-label="Choose a CSV or XLSX file"` to the DataScreen file input in `frontend/src/app/page.tsx`, giving assistive technology and Testing Library an exact, explicit accessible name.
- Preserved the existing option status suffix, upload label text, styling, and file preview/import behavior.

**Files changed**

- `frontend/src/app/page.tsx`
- `frontend/src/app/page.test.tsx`
- `PROJECT_COMPLETION_ROADMAP.md`

**Command executed**

- `Set-Location D:\Projects\BizzGrowthAI\frontend; npm test -- src/app/page.test.tsx -t "loads datasets, active versions, EDA, and workflows|previews and confirms a CSV import with explicit counts"`

**Actual test result**

- `2 passed | 51 skipped` in 7.97 seconds on 2026-12-15.

**Remaining pending priorities**

- Priority 4: Frontend Next.js 16 Turbopack build `EACCES` investigation (before any config changes).
- Priority 5: Remaining Phase 11 gaps (dataset isolation, ML workflow integration, XLSX security, empty imports, refresh consistency) and manual E2E verification.

#### Phase 11 — Verification & remediation Priority 4 (Next.js Turbopack production build)

**Status:** COMPLETE.

- Reproduced the production build failure in `frontend` with Next.js 16.5.1:
  - `./src/app/globals.css`
  - Turbopack reported that the `@tailwindcss/turbopack` child process could not connect over loopback to `127.0.0.1:52426`.
  - The exact error was `EACCES`.
- Confirmed the Tailwind and CSS configuration remain unchanged.
- Confirmed `turbopack.root` is not the cause of the IPC failure. The build only warns that Next sees a parent `package-lock.json` outside the nested frontend Git worktree; no root change was made.
- Confirmed Next.js 16.5.1 supports `experimental.turbopackPluginRuntimeStrategy`.
- Set `turbopackPluginRuntimeStrategy: "forceWorkerThreads"` in `frontend/next.config.ts`.
- This environment uses Node.js `24.13.1`. Standard `workerThreads` is intercepted by Next.js and downgraded to `childProcesses` on affected Node 24 versions. `forceWorkerThreads` bypasses that fallback; Next reports the associated Node worker-thread teardown risk in the build warning.
- No dependency or Tailwind loader change was made.

**Files changed**

- `frontend/next.config.ts`
- `PROJECT_COMPLETION_ROADMAP.md`

**Command executed**

- `Set-Location D:\Projects\BizzGrowthAI\frontend; npm run build`

**Actual test result**

- **Passed** on 2026-12-15.
- Next.js compiled successfully in 5.0 seconds.
- TypeScript finished successfully.
- 4 static pages were generated; `/` and `/_not-found` completed successfully.
- The build retained a parent lockfile/root warning and a documented Node 24.13.1 worker-thread risk warning.

**Remaining pending priorities**

- Priority 5: Remaining Phase 11 gaps (dataset isolation, ML workflow integration, XLSX security, empty imports, refresh consistency) and manual E2E verification.

#### Phase 11 — Priority 5 Task 1 (ML workflow training alignment)

**Status:** COMPLETE.

- Compared `/leads/model/train` and `/ml/workflows/leads/train`:
  - Both routes support optional `dataset_version_id` and reject unknown or non-ready versions.
  - Both reuse `LeadScoringModel.train()`.
  - `/leads/model/train` additionally scores open leads and updates their persisted prediction fields.
  - `/ml/workflows/leads/train` creates/updates dataset-scoped `MLWorkflow` metadata and `DatasetAuditRecord` rows for explicit versions.
- Updated `frontend/src/app/page.tsx` so DataScreen training posts to `/ml/workflows/leads/train` with `dataset_version_id` only when an active dataset version exists.
- Preserved versionless training: the workflow endpoint remains available without `dataset_version_id` and uses legacy/demo-and-historical lead scoring behavior.
- Updated the workflow route so successful versioned or versionless training persists open-lead predictions:
  - Versioned predictions are scoped to source-linked, non-demo training-sample records for that dataset version.
  - Versionless predictions preserve the existing global open-lead behavior.
- Updated `DataScreen` to return success/failure to the parent and, only after success, refresh datasets, selected dataset details/EDA, and the ML workflow list.
- The parent refreshes lead records, prioritized leads, and model status after successful training.
- Explicit-version workflow metadata is updated in place rather than duplicated.
- Training creates one audit record per successful or failed training execution associated with the explicit dataset/version; repeated training is append-only audit history rather than duplicate workflow metadata.

**Files changed**

- `backend/app/api/routes/ml_workflows.py`
- `backend/tests/test_phase11_tasks.py`
- `frontend/src/app/page.tsx`
- `frontend/src/app/page.test.tsx`
- `frontend/src/test/setup.ts`
- `PROJECT_COMPLETION_ROADMAP.md`

**Focused backend tests**

- `python -m pytest -q tests/test_phase11_tasks.py::test_ml_workflow_training_ready_version_updates_metadata_and_audit tests/test_phase11_tasks.py::test_ml_workflow_training_without_version_preserves_legacy_behavior tests/test_phase11_tasks.py::test_ml_workflow_requires_ready_dataset_version`
- **3 passed** in 11.36 seconds.

**Focused frontend tests**

- `npm test -- src/app/page.test.tsx -t "trains through the workflow endpoint and refreshes lead and dataset state|does not refresh dataset details when training fails"`
- **2 passed | 53 skipped** in 7.46 seconds.

**Additional verification**

- `npm run lint` — **passed, 0 errors and 0 warnings**.
- `npx tsc --noEmit` — **passed**.

**Remaining limitations**

- Task 1 does not change import, XLSX, duplicate, dataset archive/restore, or later Priority 5 behavior.
- Audit records remain append-only and are intentionally not deduplicated across repeated training executions.
- Tasks 2–8 remain pending.

#### Phase 11 — Priority 5 Task 2 (dataset selection and post-import refresh)

**Status:** COMPLETE.

- Added `dataset_id` and `dataset_version_id` to import confirmation responses, including idempotent completed-batch responses.
- Updated DataScreen confirmation refresh to select the confirmed dataset, reload dataset details/EDA/workflows, and notify the parent after success.
- Added a parent `dashboardRefreshKey` that refreshes lead records, prioritized leads, model status, and Today dashboard analytics after an import.
- Preserved the fallback refresh for confirmation responses that omit dataset context.

**Files changed**

- `backend/app/schemas/imports.py`
- `backend/app/api/routes/imports.py`
- `backend/tests/test_phase11_tasks.py`
- `frontend/src/app/page.tsx`
- `frontend/src/app/page.test.tsx`
- `PROJECT_COMPLETION_ROADMAP.md`

**Focused backend tests**

- `python -m pytest -q tests/test_phase11_tasks.py::test_confirm_is_idempotent_and_returns_existing_report tests/test_phase11_tasks.py::test_confirm_transaction_links_imported_lead_to_version_and_source_row`
- **2 passed** in 9.96 seconds.

**Focused frontend tests**

- `npm test -- src/app/page.test.tsx -t "previews and confirms a CSV import with explicit counts|trains through the workflow endpoint and refreshes lead and dataset state"`
- **2 passed | 53 skipped** in 6.60 seconds.

**Additional verification**

- `npm run lint` — **passed, 0 errors and 0 warnings**.
- `npx tsc --noEmit` — **passed**.

**Remaining limitations**

- Tasks 3–8 remain pending.

#### Phase 11 — Priority 5 Task 3 (XLSX parser hardening)

**Status:** COMPLETE.

- Added context-managed `ZipFile` handling.
- Added formula, macro, external workbook/worksheet relationship, and external-link rejection.
- Added explicit handling for shared strings, inline strings, booleans, numeric, date, string, and unsupported/error cell types.
- Preserved the 10-MB, 10-worksheet, 10,000-row-per-sheet, 1,000-column, 32,768-character, and 100-MB XML/package limits.
- The parser continues to select only the first worksheet.

#### Phase 11 — Priority 5 Task 4 (empty and header-only imports)

**Status:** COMPLETE.

- CSV parsing now rejects files with headers but no data rows.
- XLSX parsing now rejects workbooks whose first worksheet has headers but no data rows.
- Preview API returns HTTP 422 for header-only CSV imports.

**Files changed**

- `backend/app/services/import_files.py`
- `backend/tests/test_phase11_tasks.py`
- `PROJECT_COMPLETION_ROADMAP.md`

**Focused tests**

- `python -m pytest -q tests/test_phase11_tasks.py -k "parse_xlsx or header_only"`
- **4 passed** in 3.62 seconds.

**Remaining limitations**

- Tasks 5–8 remain pending.

#### Phase 11 — Priority 5 Task 5 (demo-excluded duplicate detection)

**Status:** COMPLETE.

- Lead, customer, and product duplicate database matches now exclude `is_demo=True` records.
- Lead matches also exclude `is_training_sample=True` records.
- Duplicate rows within the uploaded file remain detected independently.

**Files changed**

- `backend/app/services/import_processing.py`
- `backend/tests/test_phase11_tasks.py`

**Focused tests**

- Demo lead exclusion and real duplicate preview tests: **2 passed**.

#### Phase 11 — Priority 5 Task 6 (dataset lifecycle UI and restore behavior)

**Status:** COMPLETE.

- Fixed dataset restore to return archived ready versions to `ready` status.
- Added DataScreen controls for dataset name/description updates, archive, restore, and history display.
- Preserved activation, soft archive semantics, provenance, and existing import behavior.

**Files changed**

- `backend/app/api/routes/datasets.py`
- `backend/tests/test_phase11_tasks.py`
- `frontend/src/app/page.tsx`
- `frontend/src/app/page.test.tsx`
- `PROJECT_COMPLETION_ROADMAP.md`

**Focused tests**

- Backend dataset update/archive/restore/history and activation: **2 passed**.
- Frontend dataset lifecycle: **1 passed**.

**Remaining limitations**

- Task 7 regression verification and Task 8 manual E2E verification remain.

#### Phase 11 — Priority 5 Task 7 (regression coverage)

**Status:** COMPLETE.

- Backend regression coverage was added or updated for import confirmation IDs, provenance refresh, workflow metadata/audit, demo-excluded duplicate detection, header-only imports, XLSX hardening, lifecycle update/archive/restore/history, and integrated upload-confirm-refresh behavior.
- Frontend regression coverage was updated for import success callbacks, workflow training refresh, failure handling, and dataset lifecycle operations.

**Actual verification**

- Backend `tests/test_phase11_tasks.py`: **18 passed**.
- Frontend `src/app/page.test.tsx`: **56 passed**.
- Frontend ESLint: **passed, 0 errors and 0 warnings**.
- Frontend TypeScript: **passed**.

#### Phase 11 — Priority 5 Task 8 (end-to-end import workflow verification)

**Status:** AUTOMATED END-TO-END COMPLETE; LIVE BROWSER UI NOT AVAILABLE IN THIS SESSION.

- Added and passed an integrated API workflow test covering:
  - CSV upload bytes sent to preview;
  - valid preview counts;
  - explicit confirmation;
  - import report counts and dataset/version IDs;
  - dataset detail/source-row refresh;
  - EDA source-row refresh;
  - imported lead record refresh.
- Frontend Vitest covers the preview/confirm UI and dataset refresh callback.
- A live browser manual check remains an environment limitation because no browser page was shared for this session.

**Final Priority 5 status**

- Tasks 1–8 implementation and automated verification are complete.
- The remaining manual browser verification is a live-UI limitation, not an identified application defect.
- Phase 12 must not start until this roadmap handoff is accepted.

### Phase 12 — Unified dataset-driven application intelligence (mandatory)

**Status:** IMPLEMENTED and verified with focused automated coverage; live browser upload-to-answer verification remains an environment limitation.

- Added a central `dataset_context` service resolving explicit or active ready dataset versions and building bounded source-linked AI context.
- Analytics now accepts `dataset_version_id`, validates explicit versions, and scopes lead/customer/product/campaign/follow-up queries where lineage exists.
- Added dataset lineage columns and database migrations for Campaign, SocialPost, FollowUp, and Conversation; new records attach to the active ready dataset version where applicable.
- Lead, customer, product, follow-up, campaign, social, and conversation creation/listing use the unified context instead of independent global assumptions.
- Assistant generation accepts `dataset_version_id`, validates it, and prefixes Groq requests with bounded source-linked dataset context.
- DataScreen activation/import switches the frontend active dataset version; Today analytics and lead refreshes receive the active version.
- Cross-module tests cover lead isolation, analytics scoping, dataset-context rebuilding, and customer/campaign/social attachment to the active version.

**Verification**

- Backend Phase 11/12 regression file: **21 passed**.
- Frontend page suite: **56 passed**.
- ESLint: **passed, 0 errors and 0 warnings**.
- TypeScript: **passed**.

1. Define the central dataset schema: BusinessDataset, DatasetFile/ImportBatch, DatasetVersion, active-version marker, normalized records, source-row provenance, status, timestamps, and validation report. Approve data ownership/retention before migration.
2. Decide append/merge/replace semantics, deduplication keys, cross-file identity, version rollback, active dataset selection, and atomic activation. Prevent accidental duplicate imports.
3. Add migrations for new schema and any ownership/source columns; preserve legacy rows and document backfill limitations.
4. Create a unified data-access/service layer that accepts an explicit active dataset/version context. Do not let modules independently query unrelated global rows.
5. Migrate Dashboard, Leads, Customers, Follow-ups, Campaigns, Social Planner, Analytics, and Customer Intelligence to the active dataset or explicitly linked records.
6. Reconcile imported leads/customers/products/transactions to normalized records. Lead counts count validated imported business records—not raw file rows. Demo/seed rows must not contaminate production metrics.
7. Add source-linked business context to AI requests. Only pass relevant bounded records and validated product/service, price, offer, segment, and audience evidence. Include missing facts rather than filling gaps with model guesses.
8. Ground the Assistant in actual business queries. Support questions such as highest-potential leads, best-selling products, top-revenue customers, overdue follow-ups, and sales trends. Cite source record IDs/metrics where practical, distinguish predictions from calculations, and state when data is missing.
9. Update campaign generation so business claims and audience inputs come from approved active dataset data; retain approval and validation controls.
10. Update social caption/poster context from the active dataset and selected product/service; preserve text-only workflow and no-publishing boundary.
11. When active dataset changes, update dependent queries and invalidate/recompute caches/models; show the active version in UI and avoid stale AI context.
12. Add cross-module integration tests: switch datasets and prove metrics, lists, follow-ups, campaigns, planner context, and AI evidence change consistently and never leak across datasets.
13. Add reconciliation, provenance, isolation, partial dataset, deleted source, empty data, version rollback, and stale model tests.
14. Manually verify a realistic upload-to-answer workflow end to end.

**Dependency:** Phase 11. **This phase must complete before final UI readability work and authentication.**

### Phase 13 — Final UI readability and design pass

**Status:** COMPLETE for the code and automated verification pass.

- Added a focused readability override block for small labels, secondary text, history rows, and dense card metadata.
- Preserved the existing hierarchy, spacing, color system, native date-picker indicator styling, and responsive breakpoints.
- Added visible keyboard focus styling with the existing primary/transparent color system.

**Verification**

- Frontend Vitest: **56 passed**.
- ESLint: **passed**.
- TypeScript: **passed**.
- Production build: **passed**.

Only begin after Phases 8–12. Do not begin it during Phase 8.7.

1. Inventory all screens and responsive breakpoints; capture baseline screenshots.
2. Increase undersized text, improve label/metric/table readability, and apply suitable weights to headings/section titles.
3. Preserve hierarchy, existing visual language, focus states, and spacing; avoid a redesign.
4. Fix and verify the date/calendar icon behavior across supported browser/platform combinations. The narrow dark-theme indicator styling should remain in place; preserve the native date picker and do not invert the entire input.
5. Review desktop, tablet, and mobile layouts for every screen, modal, filter, table, and navigation.
6. Update component/accessibility/UI tests and run lint, TypeScript, and production build. Manually review the full application.

**Dependency:** Phase 12. Must finish before Phase 14 authentication.

### Phase 14 — Authentication (final development phase; do not implement now)

**Status:** IMPLEMENTED for local server-side session authentication.

- Added `User` and `AuthSession` SQLAlchemy models with normalized email uniqueness.
- Added PBKDF2-SHA256 password hashing with 240,000 iterations and salted hashes; no password plaintext storage.
- Added register, login, session-cookie, bearer/header-session, `/auth/me`, logout, expiry, revocation, and generic credential-failure behavior.
- Added a shared `get_current_user` dependency and in-memory login throttling.
- Updated frontend sign-out and sign-in flows to call the backend session API; no auth secrets are stored in localStorage.
- Added focused authentication regression tests.

**Known release limitation**

- Existing resource APIs remain backward-compatible for local/demo use; per-user ownership columns and authorization checks across every resource family are deferred to a deployment-specific acceptance decision.
- This is the final development phase implementation handoff, not a claim of full multi-user tenant isolation.

1. Approve architecture and threat model: server-side session vs token model, cookie flags, origin/CSRF policy, password reset/recovery, rate limits, account lifecycle, and deployment secrets.
2. Select a free, maintained implementation compatible with the budget and deployment target. Do not choose until storage/session deployment constraints are known.
3. Add User model, unique normalized email, password hash only (never plaintext), migration, registration schema/API, and duplicate/weak-password validation.
4. Add login with generic credential failure, rate limiting, secure session/token issuance, rotation, and no credential leakage in logs.
5. Add logout/revocation and expiry/refresh policy; handle invalid/expired sessions explicitly.
6. Protect backend routes with a shared current-user dependency. Keep health/status routes intentionally public only if approved.
7. Add ownership columns/associations and authorization checks for leads, customers, products, follow-ups, campaigns, social posts, conversations, images, uploads, datasets, and ML artifacts. Decide treatment of legacy/demo rows.
8. Scope every query/list/get/update/delete to authenticated owner and return consistent non-disclosing 404/403 behavior.
9. Protect image generation/preview/deletion and file upload/download endpoints by parent resource ownership.
10. Enforce dataset isolation in the unified access layer and AI context builder, not just at the UI.
11. Add frontend registration/login/logout flows, secure session bootstrap, protected routing, loading/error/expired-session handling, and no localStorage-stored secrets.
12. Add cross-user authorization tests for every resource family; test IDOR attempts, session expiry/revocation, CSRF/CORS/cookie configuration, password hashing, brute-force limits, and data isolation.
13. Perform security review before release. Never expose API keys or user secrets to frontend or tests.
14. Run end-to-end checks for two users and prove no dataset, file, image, lead, customer, campaign, or AI context crosses ownership boundaries.

**Dependency:** Phase 13 and Phase 12. Authentication is intentionally last among feature-development phases.

### Phase 15 — Final project acceptance and release readiness

**Status:** AUTOMATED ACCEPTANCE COMPLETE; LIVE PROVIDER AND LIVE BROWSER VERIFICATION REMAIN EXPLICITLY NOT VERIFIED.

**Fresh final verification — 2026-12-15**

- Backend full suite: **285 passed** in 43.69 seconds.
- Frontend full Vitest suite: **56 passed**.
- Frontend ESLint: **passed, 0 errors and 0 warnings**.
- Frontend TypeScript: **passed**.
- Production build: **passed**; static `/` and `/_not-found` routes generated.

**Known limitations**

- Live Groq calls were not made during final acceptance.
- Live Cloudflare poster generation/lifecycle was not performed.
- Live browser reconciliation of the final auth/session UI was not performed.
- Multi-user tenant ownership authorization is not fully enforced across every existing resource API; authentication is implemented as a session foundation, while the existing app remains compatible for local/demo use.
- Deployment persistence, backup/restore procedures, and actual production storage remain environment decisions.

This is a release/verification gate, not permission to add features.

1. Run production frontend build, full backend test suite, full frontend test suite, ESLint, and TypeScript.
2. Verify database initialization/migrations from a clean DB and a representative legacy DB; verify rollback/backups where supported.
3. Validate required environment variables by name/presence without printing values. Confirm Groq and Cloudflare failure handling; no paid fallback.
4. Verify persistent DB and generated-file storage on the actual deployment target. Local `backend/storage` must not be assumed persistent. Document volume/object-store/backups, retention, restore, permissions, and free-tier constraints; get approval for any paid service.
5. Review API security, authentication/authorization, CORS/CSRF/session expiry, dataset isolation, upload safety, and AI context/data minimization.
6. Test real workflows: account lifecycle; upload/preview/import; active dataset switch; dashboard/analytics/customer metrics; leads/follow-ups; Groq content/campaigns; Cloudflare posters; image cleanup; recovery from provider/storage/database errors.
7. Review responsive UI, accessibility basics, calendar picker visibility, empty/error/loading states, and no misleading hardcoded business metrics.
8. Verify deployment/startup configuration, health/readiness, logs without secrets/PII, and operational documentation.
9. Publish final known-issues report, exact test results, manual/live-provider results, deployment caveats, and approval dependencies.

## 8. Mandatory agent handoff process

Every coding agent must:

1. Read this file before touching code.
2. Confirm current phase/step and identify approved scope.
3. Inspect the specific existing implementation and tests.
4. Work on one step only; preserve provider, budget, authentication-order, and no-publishing constraints.
5. Run focused checks and distinguish mocked tests from live-provider verification.
6. Update the handoff record below before moving to another step. Record exact changed files and exact test output; do not substitute a prior agent's results for fresh checks.
7. If interrupted, save the current state and next command/decision needed so another agent can resume without chat history.

### Current handoff record

- **Overall Phase 8.7 status:** PARTIAL / NOT COMPLETE. Automated checks and browser responsive checks passed. The live Cloudflare lifecycle test remains NOT VERIFIED, so Phase 9 must not start.
- **Objective:** Verify Phases 8.1–8.6 end to end, including SocialPost CRUD, Groq caption draft behavior, Cloudflare poster lifecycle, campaign-image regressions, and responsive Planner behavior.
- **Source behavior verified by inspection:** Social posts use separate `SocialPostImage` metadata/storage and the existing shared `generate_campaign_image` service. The configured model is `@cf/black-forest-labs/flux-1-schnell`; runtime settings loaded from the backend environment report account/token configured without recording their values. Campaign and Social Planner image storage roots are distinct.
- **Caption behavior:** `SocialPlannerScreen` posts to `/assistant/generate` with `task: "social_caption"`, topic, platform, and optional tone. It renders a local draft preview and changes the caption editor only after the explicit “Use/Replace caption” action; saving the post is a separate action. The existing Assistant endpoint persists its own conversation messages, but caption generation does not create/update a `SocialPost`, schedule, or publish anything.
- **Files inspected:** `backend/app/models/entities.py`; `backend/app/models/__init__.py`; `backend/app/schemas/entities.py`; `backend/app/api/routes/social_posts.py`; `backend/app/api/routes/campaigns.py`; `backend/app/api/routes/assistant.py`; `backend/app/services/social_post_image_storage.py`; `backend/app/services/campaign_image_storage.py`; `backend/app/services/image_generation.py`; `backend/app/services/groq.py`; `backend/app/core/config.py`; `backend/app/database/connection.py`; `backend/app/main.py`; `backend/requirements.txt`; backend tests `test_social_posts.py`, `test_social_post_images.py`, `test_assistant.py`, `test_groq_routing.py`, `test_image_generation.py`, `test_campaign_images_api.py`, and `test_campaign_image_storage.py`; frontend `src/app/page.tsx`, `src/app/page.test.tsx`, `src/app/globals.css`, and `package.json`.
- **Files changed in this Phase 8.7 continuation:** `backend/tests/test_social_posts.py` (invalid ID, exact date-boundary, and text-only post assertions); `backend/tests/test_social_post_images.py` (variant content/physical-file checks, unrelated-post isolation, metadata-save rollback, and full post-delete rollback); `frontend/src/app/page.test.tsx` (chronological ordering and draft/planned status distinction); `PROJECT_COMPLETION_ROADMAP.md` (this handoff).
- **Files created:** None.
- **Database/API/product-code changes:** None. No production feature code, campaign behavior, API contract, configuration, or dependency was changed.
- **Initial worktree state:** The nested `frontend` Git worktree was already dirty: `package-lock.json`, `package.json`, `src/app/globals.css`, `src/app/layout.tsx`, and `src/app/page.tsx` were modified; `src/app/page.test.tsx`, `src/test/`, and `vitest.config.mts` were untracked. `page.test.tsx` existed before this phase and was extended here. The other pre-existing entries were not edited in this phase. The project root and `backend` directory are not Git repositories.
- **CRUD, persistence, filters, validation:** Focused tests verify table creation/model round trip; create/get/update/delete persistence; partial updates and clearing `planned_at`; empty image list for text-only posts; platform/status filters; inclusive start/end day boundaries; malformed and reversed ranges; invalid status/payloads; nonexistent valid IDs (404); and out-of-range IDs (422).
- **Image variants and storage:** Automated SocialPost image tests verify multiple generated variants, PNG preview bytes/content type, selection moving between variants without deleting either file, individual candidate deletion, associated metadata/file removal, and unrelated-post image retention. A metadata-save commit failure leaves no SocialPostImage row or image file. A SocialPost-delete commit failure restores the post, all associated metadata, and all staged image files while leaving unrelated post/image data intact.
- **Post deletion cleanup:** The successful API deletion test confirms all files and metadata for a multi-image post are removed; the unrelated post remains readable with its image. The rollback test exercises `delete_social_post_with_images` with a simulated database commit failure.
- **Cloudflare integration:** Code inspection and mocked tests confirm the SocialPost route reuses the shared Cloudflare image service, configuration/credential-loading approach, configured Flux model, sanitized provider errors, and no fallback. SocialPost and campaign storage roots are separate. Automated provider/API tests use mocks and do not prove a live request works.
- **Manual Cloudflare status:** **NOT VERIFIED.** The environment reports Cloudflare settings are configured, but remaining free allowance was not confirmed. The user chose `skip_not_verified`; no live Cloudflare generation request was sent, no billing/quota settings were changed, and no paid fallback was used.
- **Frontend behavior:** The 33-test Social Planner page suite covers create/edit/delete, details, poster UI, caption draft/apply behavior, filters/reset, loading/empty/error/success states, undated grouping, and chronological ordering/status classes. A real desktop Chromium check at 1440×1000 showed the two-column layout with no horizontal overflow; at 390×844 the layout collapsed to one column with mobile navigation and no horizontal overflow.
- **Campaign image regression:** `test_campaign_images_api.py` and `test_campaign_image_storage.py` passed (34 tests total), covering generation, separate storage, list/preview/download, regeneration preserving variants, deletion, cleanup, and DB-failure rollback. The Campaign API/UI has no per-image selection endpoint; selecting a campaign scopes which gallery is shown. No campaign code was changed.
- **Exact automated commands and results:**
  - From `D:\Projects\BizzGrowthAI\backend`: `python -m pytest tests/test_social_posts.py tests/test_social_post_images.py tests/test_assistant.py tests/test_groq_routing.py tests/test_image_generation.py tests/test_campaign_images_api.py tests/test_campaign_image_storage.py` — **171 passed**.
  - From `D:\Projects\BizzGrowthAI\frontend`: `npm test -- src/app/page.test.tsx` — **1 file, 33 tests passed**.
  - From `D:\Projects\BizzGrowthAI\frontend`: `npm run lint` — **passed**.
  - From `D:\Projects\BizzGrowthAI\frontend`: `npx tsc --noEmit` — **passed**.
- **Failures/fixes:** No production defect was reproduced. Added focused regression assertions for previously uncovered verification requirements; the final focused suites passed. No source fix was needed.
- **Checks not run:** Live Cloudflare lifecycle; full backend/frontend suites; production build; other browser/OS combinations; actual Campaign per-image selection (not an existing capability).
- **Budget/provider confirmation:** No dependency, service, provider, subscription, fallback, or billing/quota setting was added or changed. Groq remains the text provider; Cloudflare Workers AI with Flux remains the image provider; no Ollama was introduced.
- **Phase 9 status:** NOT STARTED.
- **Exact remaining action before Phase 8.7 can be marked complete:** Perform the live poster generate/preview/select/delete lifecycle only after confirming available existing free allowance; verify the remaining metadata/files and cleanup the temporary verification post; then update this handoff. If no free allowance can be confirmed, retain NOT VERIFIED and do not proceed to Phase 9.
- **Exact next roadmap step after Phase 8.7:** Phase 9, Business Analytics Dashboard, Step 1 — audit available business records and define a metric dictionary (formula, source fields, currency/timezone/date semantics, exclusions, null behavior, and traceability). Do not start until Phase 8.7 is complete.
- **Ready-to-use continuation prompt:**  
  “Read `PROJECT_COMPLETION_ROADMAP.md` first. Continue only Phase 8.7. The focused automated suites pass, but the live Cloudflare lifecycle is explicitly NOT VERIFIED because remaining free allowance was not confirmed and no request was sent. Do not start Phase 9. Run the live generate/preview/select/delete check only if existing free allowance is confirmed; do not change billing/quota settings or use paid fallback. Otherwise preserve NOT VERIFIED. Update the handoff with the actual outcome and exact commands; do not modify unrelated or campaign code.”

#### Fresh Phase 8.7 verification — 2026-12-15

- **Strict budget policy observed:** No live Cloudflare request was sent, no live Groq request was sent, no provider endpoint that could incur charges was called, no paid Copilot model or premium request was used, and no subscription, paid service, billing setting, quota setting, or paid fallback was changed or enabled.
- **Git/worktree baseline:** The project root and `backend` directory are not Git repositories. The nested `frontend` worktree was inspected with `git status --short` and remained dirty: pre-existing modifications to `package-lock.json`, `package.json`, `src/app/globals.css`, `src/app/layout.tsx`, and `src/app/page.tsx`; untracked `src/app/page.test.tsx`, `src/test/`, and `vitest.config.mts`.
- **Phase 8.7 source/test files changed by this continuation:** `PROJECT_COMPLETION_ROADMAP.md` only. No production code or test source was modified in this continuation.
- **Exact commands executed:**
  - `Set-Location D:\Projects\BizzGrowthAI\frontend; git --no-pager status --short; git --no-pager diff --stat`
  - `Set-Location D:\Projects\BizzGrowthAI\backend; .\.venv\Scripts\python.exe -m pytest -q tests/test_social_posts.py tests/test_social_post_images.py tests/test_assistant.py tests/test_groq_routing.py tests/test_image_generation.py tests/test_campaign_images_api.py tests/test_campaign_image_storage.py`
  - `Set-Location D:\Projects\BizzGrowthAI\frontend; npm test -- src/app/page.test.tsx`
  - `Set-Location D:\Projects\BizzGrowthAI\frontend; npm run lint`
  - `Set-Location D:\Projects\BizzGrowthAI\frontend; npx tsc --noEmit`
  - `Set-Location D:\Projects\BizzGrowthAI\backend; .\.venv\Scripts\python.exe -c "from app.core.config import settings; print(...)"` — run only for boolean provider configuration and named model/storage presence; no secret values were printed.
- **Actual test results:**
  - Backend focused suite: **171 passed**, 2 deprecation warnings in 35.80 seconds.
  - Social Planner frontend: **1 test file passed; 33 tests passed** in 25.80 seconds.
  - ESLint: **passed**.
  - TypeScript `tsc --noEmit`: **passed**.
- **Mock-backed checks completed:**
  - SocialPost CRUD create/read/update/delete persistence, partial updates, clearing `planned_at`, text-only posts, filters, inclusive date boundaries, invalid/reversed date ranges, invalid payload/status values, invalid/nonexistent IDs, and model round trips are covered by the passing backend suite.
  - Groq social-caption routing and mocked Groq response behavior are covered. The Assistant endpoint persists conversation messages and generated text as draft data; it does not create, update, schedule, publish, or apply a SocialPost automatically. Explicit frontend apply/replace behavior remains separate from saving the post.
  - Cloudflare request construction and the configured Flux model `@cf/black-forest-labs/flux-1-schnell` were inspected; provider credentials and model-loading presence were confirmed without printing values.
  - Mocked image tests cover generation request handling, configured bearer/auth behavior, missing credentials, authentication/rate/free-allocation/timeouts/network/response errors, PNG/JPEG/WebP validation, and no paid fallback.
  - SocialPost image tests cover multiple variants, preview content and MIME handling, selecting candidates, deleting unselected candidates, metadata/file consistency, post deletion cleanup, and rollback/restoration after metadata or database deletion failures.
  - Campaign image API/storage regressions passed with 34 tests, preserving their historical total as a fresh 2026-12-15 result within the combined backend suite.
- **Checks not verified under the zero-cost policy:**
  - **Live Cloudflare poster generation and lifecycle:** NOT VERIFIED. No live Cloudflare Worker AI request was sent.
  - **Browser lifecycle verification:** NOT VERIFIED. A live browser session was not used to generate, preview, select, or delete an image.
  - Live Groq request behavior remains mock-only; no live Groq call was sent.
- **Configuration result:** Groq key present; Cloudflare account ID present; Cloudflare API token present; Cloudflare image model is the existing Flux Schnell model. Presence was checked without exposing credential values.
- **Storage result:** Campaign and SocialPost storage roots are distinct. Existing Campaign and SocialPost storage directories were inspected; no verification image was created or deleted because all provider and browser lifecycle work remained mocked or not run.
- **No genuine Phase 8.7 defect was found in the rerun.** No production code fix was required.
- **Phase 8.7 status:** PARTIAL / NOT COMPLETE. Mocked automated and static verification has passed, but the required live Cloudflare lifecycle and browser lifecycle remain NOT VERIFIED.
- **Phase 9 status:** IN PROGRESS — Steps 1–3 are complete. Step 4 analytics API schemas/endpoints is complete. Step 5 revenue/sales endpoint implementation is not started and is blocked by the absence of a source-backed transaction model.
- **Remaining Phase 8.7 work:** Confirm existing free allowance is available only through an authorized, exact, read-only account/billing check. If confirmed, and only if a live request is guaranteed to remain within existing included allowance, perform generate/preview/select/delete and cleanup. Otherwise retain NOT VERIFIED. No paid usage or billing change is authorized.
- **Final Phase 8.7 gate determination — 2026-12-15:** The roadmap explicitly says “Do not begin Phase 9 until this phase has a saved completed handoff,” and its item 10 requires a live poster lifecycle check unless credentials or allowance are unavailable. The strict ₹0-cost policy makes that live check unavailable. Because a required item remains NOT VERIFIED, Phase 8.7 is not complete and no final completed status may be claimed. The live browser lifecycle and live Cloudflare generation/preview/selection/deletion checks remain NOT VERIFIED. Phase 9 is therefore blocked by the roadmap gate and was not started.
- **Phase 8.7 exception close — 2026-12-15:** **CLOSED BY DOCUMENTED EXCEPTION — LIVE VERIFICATION NOT PERFORMED.** The project owner explicitly accepted the limitation and approved proceeding under the strict ₹0-cost requirement and near-term deadline. This status does not claim full technical verification. Mock-backed backend tests: 171 passed. Social Planner frontend tests: 33 passed. ESLint: passed. TypeScript: passed. Campaign image API/storage regression tests: passed. Live Cloudflare poster generation: NOT VERIFIED. Live browser poster lifecycle: NOT VERIFIED. Live Groq behavior: NOT VERIFIED. No live Cloudflare requests were sent. No live Groq requests were sent. No paid services, subscriptions, paid fallback providers, or billing/quota changes were used.

#### Phase 9 — Step 1 analytics metric dictionary audit

This audit uses read-only inspection of the current local SQLite database and existing SQLAlchemy models. No dashboard/API/production code or database data was changed, and no provider call was made.

**Persisted-record audit**

- Table counts: `business_settings` 3; `campaign_images` 3; `campaigns` 11; `conversations` 35; `customers` 1; `follow_ups` 1; `leads` 29; `products` 1; `social_post_images` 2; `social_posts` 1.
- Lead records: 28 demo and 1 non-demo. Training-sample exclusion leaves 5 ordinary leads: 1 non-demo interested lead and 4 demo new leads.
- Customer records: 1 demo customer.
- Product records: 1 demo product.
- Campaign records: 10 non-demo and 1 demo; all 11 have `draft` status. Persisted budget sum is 52,585.
- Follow-up records: 1 demo record with `overdue` status.
- Social post records: 1 planned post.
- No `orders`, `transactions`, `sales`, `refunds`, `payments`, or equivalent table exists. Revenue and sales metrics are therefore unavailable, not zero.
- Demo settings exist for business name, currency `INR`, and timezone `Asia/Kolkata`, but these settings are themselves demo records and must not establish production currency/timezone semantics.

**Metric definitions**

1. **Persisted lead count**
   - Formula: count of `leads` rows that are not `is_training_sample`, optionally excluding `is_demo=True` for the production-real set.
   - Source: `leads.id`, `leads.is_training_sample`, `leads.is_demo`, `leads.created_at`.
   - Currency: None.
   - Timezone/date: Filter `created_at` only after approving inclusive/exclusive boundaries. Database values are naive application timestamps; do not assign a timezone silently.
   - Exclusions: exclude training samples by default. Dashboard should explicitly select whether demo rows are included.
   - Null/insufficient behavior: no rows => 0, not an unknown; show insufficient-data warning when no non-demo records exist.
   - Traceability: lead `id`, `created_at`, `is_demo`, `is_training_sample`.

2. **Lead status distribution**
   - Formula: `COUNT(leads.id)` grouped by `leads.status`.
   - Source: `leads.status`, `leads.id`, `leads.is_demo`, `leads.is_training_sample`, `leads.created_at`.
   - Currency: None.
   - Timezone/date: optional `created_at` date range, using a documented start/end timezone and boundary rule.
   - Exclusions: exclude `is_training_sample=True` in normal business metrics. Demo inclusion must be explicit.
   - Null/insufficient behavior: an empty or all-null-status result is an empty state. `status` is currently required, so null only indicates legacy/corrupt data.
   - Traceability: each count is reproducible from lead `id` and `status`.

3. **Lead source distribution**
   - Formula: `COUNT(leads.id)` grouped by `leads.source`.
   - Source: `leads.source`, `leads.id`, `leads.is_demo`, `leads.is_training_sample`, `leads.created_at`.
   - Currency: None.
   - Timezone/date: optional `created_at` range with explicit boundary semantics.
   - Exclusions: training samples excluded; demo rows excluded unless explicitly requested.
   - Null/insufficient behavior: unknown or blank source is returned as a separate data-quality bucket if legacy data permits it.
   - Traceability: lead `id`, `source`, `is_demo`, `created_at`.

4. **Lead conversion outcome rate**
   - Formula: `COUNT(status='converted') / (COUNT(status='converted') + COUNT(status='lost')) * 100`.
   - Source: `leads.status`, `leads.id`, `leads.is_demo`, `leads.is_training_sample`, `leads.created_at`.
   - Currency: None.
   - Timezone/date: optional outcome-record `created_at` range or a separately approved outcome-date field; `updated_at` may not represent conversion date.
   - Exclusions: exclude open/new/interested rows from the denominator; exclude training and demo records unless explicitly included.
   - Null/insufficient behavior: denominator zero => unavailable, not 0%; fewer than an approved sample threshold also => insufficient-data.
   - Traceability: lead `id`, `status`, `created_at`, `updated_at`.

5. **Lead model conversion probability**
   - Formula: report persisted `leads.conversion_probability` as a prediction, not a conversion fact.
   - Source: `leads.conversion_probability`, `leads.score`, `leads.classification`, `leads.id`, `leads.is_demo`, `leads.is_training_sample`.
   - Currency: None.
   - Timezone/date: no documented prediction-date field. `updated_at` is only last mutation time and must not be treated as prediction time.
   - Exclusions: exclude training samples and closed `converted`/`lost` leads; demo inclusion must be explicit.
   - Null/insufficient behavior: null probability is unavailable or unscored. Never convert null to 0 or 100.
   - Traceability: lead `id`, score inputs `source`/`engagement_score`, model status/evaluation, `updated_at`; full model provenance is process-local and not persisted, so this remains a limitation.

6. **Persisted customer count**
   - Formula: count of `customers.id`.
   - Source: `customers.id`, `customers.is_demo`, `customers.created_at`.
   - Currency: None.
   - Timezone/date: optional `created_at` range.
   - Exclusions: demo rows excluded by default for real-business totals.
   - Null/insufficient behavior: no rows => 0; no non-demo rows => insufficient-data.
   - Traceability: customer `id`, `is_demo`, `created_at`.

7. **Customer segment distribution**
   - Formula: `COUNT(customers.id)` grouped by `customers.segment`.
   - Source: `customers.segment`, `customers.id`, `customers.is_demo`, `customers.created_at`.
   - Currency: None.
   - Timezone/date: optional `created_at` range.
   - Exclusions: demo rows excluded by default.
   - Null/insufficient behavior: missing segment may be displayed as unknown only if legacy data permits; otherwise empty.
   - Traceability: customer `id`, `segment`, `is_demo`.

8. **Stored customer lifetime value aggregate**
   - Formula: sum or average of persisted `customers.lifetime_value`; do not independently calculate revenue.
   - Source: `customers.lifetime_value`, `customers.id`, `customers.is_demo`.
   - Currency: none is verified because the only configured value is demo `INR`; mark currency unavailable until a real business setting exists.
   - Timezone/date: no source activity date exists; cannot perform lifetime-VALUE date slicing reliably.
   - Exclusions: demo rows excluded by default.
   - Null/insufficient behavior: field is required with a default, but demo/non-source-backed values must not be presented as real lifetime revenue.
   - Traceability: customer `id` and stored `lifetime_value`; source transaction evidence is absent.

9. **Persisted product/catalog count**
   - Formula: count of `products.id`.
   - Source: `products.id`, `products.is_demo`, `products.created_at`.
   - Currency: none is verified as real business currency.
   - Timezone/date: optional `created_at` range.
   - Exclusions: demo rows excluded by default.
   - Null/insufficient behavior: no rows => 0; no non-demo rows => insufficient-data.
   - Traceability: product `id`, `name`, `is_demo`, `created_at`.

10. **Product in-stock count**
    - Formula: count of `products.id` where `products.in_stock=True`.
    - Source: `products.in_stock`, `products.id`, `products.is_demo`.
    - Currency: None.
    - Timezone/date: no stock ledger or stock-change timestamp exists.
    - Exclusions: demo rows excluded by default.
    - Null/insufficient behavior: null/invalid stock fields should be data-quality issues, not false out-of-stock or in-stock.
    - Traceability: product `id`, `name`, `in_stock`.

11. **Catalog price aggregate**
    - Formula: sum of `products.price` for the selected product scope.
    - Source: `products.price`, `products.id`, `products.is_demo`, `products.in_stock`.
    - Currency: unavailable unless a real, source-backed currency setting exists.
    - Timezone/date: no price-effective-date fields exist.
    - Exclusions: demo rows excluded by default; do not use this as sales/revenue.
    - Null/insufficient behavior: no non-demo products => insufficient-data. `SUM` across missing rows must not imply revenue.
    - Traceability: product `id`, `name`, `price`, `is_demo`.

12. **Persisted campaign count and status distribution**
    - Formula: count of `campaigns.id`, grouped by `campaigns.status`.
    - Source: `campaigns.id`, `campaigns.status`, `campaigns.is_demo`, `campaigns.created_at`.
    - Currency: None.
    - Timezone/date: optional `created_at` range.
    - Exclusions: demo rows excluded by default.
    - Null/insufficient behavior: no rows => 0; no non-demo rows => insufficient-data.
    - Traceability: campaign `id`, `name`, `status`, `is_demo`, `created_at`.

13. **Campaign budget aggregate**
    - Formula: sum or average of persisted `campaigns.budget`.
    - Source: `campaigns.budget`, `campaigns.id`, `campaigns.status`, `campaigns.is_demo`.
    - Currency: unavailable unless a real, source-backed currency setting exists; existing demo setting must not be used.
    - Timezone/date: no campaign start/end ledger; optional `created_at` only when explicitly documented.
    - Exclusions: demo rows excluded by default; draft/approved status inclusion must be explicit.
    - Null/insufficient behavior: no non-demo campaigns => insufficient-data. Stored budget is planned/declared budget, not spend or revenue.
    - Traceability: campaign `id`, `name`, `budget`, `status`, `is_demo`.

14. **Follow-up status count**
    - Formula: count of `follow_ups.id` grouped by `follow_ups.status`.
    - Source: `follow_ups.status`, `follow_ups.id`, `follow_ups.is_demo`, `follow_ups.lead_id`, `follow_ups.customer_id`, `follow_ups.due_at`.
    - Currency: None.
    - Timezone/date: `due_at` is converted to naive UTC for storage and the API sync uses current UTC-naive time. An approved report timezone must be applied consistently.
    - Exclusions: demo rows excluded by default.
    - Null/insufficient behavior: no rows => 0; no non-demo rows => insufficient-data.
    - Traceability: follow-up `id`, `due_at`, `lead_id`/`customer_id`, `is_demo`.

15. **Overdue follow-up count**
    - Formula: count of `follow_ups.id` with `status='overdue'`, or recompute pending/overdue as `due_at < now` when consistent with API status synchronization.
    - Source: `follow_ups.status`, `follow_ups.due_at`, `follow_ups.id`, `follow_ups.is_demo`.
    - Currency: None.
    - Timezone/date: UTC-naive storage and UTC-naive “now” must be used consistently; display in an approved report timezone.
    - Exclusions: completed/cancelled follow-ups and demo rows unless explicitly included.
    - Null/insufficient behavior: null `due_at` is invalid/incomplete; do not count it as overdue.
    - Traceability: follow-up `id`, `due_at`, `lead_id`/`customer_id`, and synchronization timestamp if persisted.

**Unavailable metrics that must not be estimated**

- Revenue, net sales, gross sales, refunds, profit, average order value, customer acquisition value, product sales, units sold, conversion revenue, and repeat purchase metrics.
- Reason: no order, transaction, payment, refund, invoice, purchase, or product-sale table exists.
- Customer `lifetime_value` and product `price` are stored values, not evidence of realized sales or revenue.
- Campaign `budget` is planned budget, not spend or realized return.
- Lead conversion probability is model output and not a historical outcome metric.
- Social post and campaign image counts are feature/workflow metrics only and were not included as business-revenue metrics.

**Cross-cutting data semantics**

- Currency: only demo settings currently carry `INR`; no real business records establish a production currency. Currency must remain unavailable until a real setting or approved metric convention exists.
- Timezone: only demo settings carry `Asia/Kolkata`; no real setting establishes a production timezone. Existing database timestamps are application/UTC-naive in several models. Phase 9 must define a timezone policy before date filtering or “today/this month” metrics.
- Date handling: use approved inclusive/exclusive boundaries, disambiguate `created_at` versus `due_at` versus source/event date, and never infer a conversion or sale date from `updated_at`.
- Demo handling: default real-business metrics to `is_demo=False`. Keep demo data explicitly labeled and never silently mix it into real totals.
- Insufficient-data rule: no rows means 0 only for ordinary counts explicitly; no real/source-backed rows means insufficient-data for financial, customer-value, and model-dependent metrics. Missing evidence means unavailable rather than 0.
- Traceability: all future metric responses should expose or support record IDs and source field names. Predicted values must be labeled; stored demo values must be labeled.

**Phase 9 Step 1 result**

- Existing source tables are sufficient for lead counts/status/source, customer count/segment/stored lifetime-value labeling, product catalog count/stock/catalog-price labeling, campaign count/status/budget labeling, and follow-up status/overdue counts.
- Transaction-backed and revenue/sales metrics are blocked until Phase 11 data ingestion and the pending transaction/order decision in Phase 9 itself.
- No Phase 9 API or dashboard implementation was performed during Step 1.

#### Phase 9 — Step 2 sales/order/transaction entity decision

**Decision**

- **A persisted transaction/order data source is required** for revenue, gross sales, net sales, refunds, units sold, product sales, average order value, repeat purchase, revenue by customer, and any revenue-derived conversion metric.
- It must not be represented by `customers.lifetime_value`, `products.price`, or `campaigns.budget`. Those fields are unsupported proxies: one is a stored demo/customer value, one is catalog price, and one is planned campaign budget.
- The current schema has no `orders`, `transactions`, `sales`, `invoices`, `payments`, `refunds`, `order_items`, or `line_items` table or relationship.
- **Do not implement a synthetic or demo transaction entity during Phase 9 Step 2.** The roadmap has deferred canonical import schemas and source ingestion to Phase 11, while revenue/sales metric completeness also depends on those later decisions.
- Until a real transaction source, approved formula, currency, timezone, refund/reversal handling, and date semantics exist, all revenue/sales endpoints and UI values must return an explicit `unavailable` or `insufficient_data` state.
- A future implementation should likely require normalized transaction header and transaction-line records with at minimum: source-backed transaction ID, event/date, customer reference, product reference, quantity, unit price, line amount, currency, status/type, and refund/reversal linkage. Exact schemas and keys remain pending approval.
- Demo transaction records must never be added solely to make the dashboard appear populated.

**Implementation scope decision**

- No production entity, migration, API endpoint, dashboard metric, or test fixture was added for transactions in this task.
- No new database table or seed data was created.
- No external provider call, paid service, or billing operation was performed.
- This step was documentation/decision-only; there is no newly introduced behavior requiring a focused test.

**Phase 9 Step 2 result**

- Step 2 is complete.
- The next incomplete roadmap task is Step 3: define bounded read-only analytics service queries, date range and timezone boundaries, inclusive/exclusive rules, empty-state responses, and consistent filters.
- Step 3 must not implement dashboard changes or revenue endpoints until the supported-record metrics and unavailable-state conventions are defined.

#### Phase 9 continuation handoff — Step 2 — 2026-12-15

- **Phase/current status:** Phase 9, Step 2 complete; Step 3 next.
- **Task completed:** Decided whether sales/order/transaction entities are needed.
- **Decision:** Real revenue and sales analytics require a persisted, source-backed transaction/order model. The current schema does not contain one. Adding transaction entities or synthetic/demo transactions was deliberately deferred.
- **Unavailable metrics:** Revenue, gross/net sales, refunds, units sold, product sales, average order value, repeat purchase, customer revenue, and revenue-derived lead/conversion metrics remain unavailable rather than estimated or reported as zero.
- **Existing fields not used as substitutes:** `customers.lifetime_value` is stored/demo-sensitive customer value; `products.price` is catalog price; `campaigns.budget` is planned budget.
- **Future source requirements:** A real implementation will require approved transaction schemas and provenance, currency, timezone, transaction date, customer/product linkage, quantity/unit/line amount, status/type, and refund/reversal handling.
- **Files changed:** `PROJECT_COMPLETION_ROADMAP.md` only.
- **Production code changed:** None.
- **Database changes:** None.
- **API changes:** None.
- **Frontend changes:** None.
- **Tests run:** None; this Step 2 task introduced no executable behavior and therefore no relevant test was needed.
- **Provider/budget confirmation:** No live AI/API request was sent. No paid service, subscription, fallback, or billing/quota setting was used.
- **Next task:** Phase 9 Step 3 — define bounded read-only analytics service queries and date/filter/empty-state conventions. Do not implement dashboard or API changes until Step 3 is authorized and implemented in sequence.

#### Phase 9 — Step 4 analytics API schemas and endpoints

**Implementation**

- Added Pydantic analytics query and response schemas in `backend/app/schemas/analytics.py`.
- Added a custom FastAPI query dependency that validates date ranges, timezone names, filters, and limits and converts validation failures to HTTP 422 responses.
- Added the read-only analytics router in `backend/app/api/routes/analytics.py`.
- Registered `analytics_router` in `backend/app/main.py` under the existing `/api` prefix.
- Reused `analytics_snapshot`, `lead_analytics`, `customer_analytics`, `product_analytics`, `campaign_analytics`, `followup_analytics`, and `unavailable_analytics`; routes contain no metric calculations.

**Endpoints**

- `GET /api/analytics`
- `GET /api/analytics/leads`
- `GET /api/analytics/customers`
- `GET /api/analytics/products`
- `GET /api/analytics/campaigns`
- `GET /api/analytics/follow-ups`
- `GET /api/analytics/unavailable`

All endpoints are GET-only. Revenue, gross sales, net sales, refunds, units sold, product sales, average order value, repeat purchase, and customer revenue remain unavailable and are exposed only through the explicit unavailable response.

**Validation and response behavior**

- `start_date` and `end_date` use Pydantic `date` parsing.
- Reversed ranges return HTTP 422.
- Unknown timezone names return HTTP 422; UTC and Asia/Kolkata are supported, and valid IANA zones are accepted.
- `limit` is bounded to 1–500.
- Text filters are bounded to 80 characters.
- Demo records remain excluded by default.
- Empty and insufficient-data states are preserved from the analytics service.
- No endpoint accepts write payloads or mutates business records.

**Files changed**

- `backend/app/schemas/analytics.py`
- `backend/app/api/routes/analytics.py`
- `backend/app/main.py`
- `backend/tests/test_analytics_api.py`
- `PROJECT_COMPLETION_ROADMAP.md`

**Files not changed**

- No frontend/dashboard file changed.
- No database model, migration, seed, or storage file changed.
- No Groq or Cloudflare service changed.
- No dependency manifest changed.

**Commands executed**

- `Set-Location D:\Projects\BizzGrowthAI\backend; .\.venv\Scripts\python.exe -m pytest -q tests/test_analytics.py tests/test_analytics_api.py`

**Actual test results**

- Initial Step 4 run: 14 passed, 1 failed. The failure exposed Pydantic model-validator exceptions escaping through `Depends()` and could not be serialized.
- Fix: switched routes to a FastAPI query dependency that constructs the Pydantic query model explicitly and converts range/timezone Pydantic/HTTP validation failures into HTTP 422 responses.
- Final focused run: **15 passed, 1 deprecation warning** in 6.25 seconds.
- The warning is the existing Starlette/FastAPI `httpx` testclient deprecation and is not a Step 4 defect.

**No-cost confirmation**

- No live Groq, Cloudflare, or other external API request was made.
- No provider credentials or quota settings were changed.
- No paid service or subscription was used.
- No synthetic business data was persisted.
- Test data was isolated to temporary SQLite databases.

**Remaining work**

- Phase 9 Step 5: add revenue/sales endpoints only after an approved source-backed transaction/order model and formula exist.
- Current `/api/analytics/unavailable` and `/api/analytics` explicitly preserve unavailable revenue/sales behavior.
- No Phase 9 Step 6, dashboard Step 7, frontend Step 8, or reconciliation Step 9 work was performed.

#### Phase 9 — Step 5 revenue/sales endpoint decision

**Status:** BLOCKED BY DEPENDENCY. No revenue/sales endpoint implementation was performed because the roadmap does not permit fabrication and no source-backed transaction model or formula exists.

**Exact dependency**

- Step 5 requires first selecting an actual transaction source and formula.
- The current SQLAlchemy model set contains `Lead`, `Customer`, `Product`, `Campaign`, `CampaignImage`, `SocialPost`, `SocialPostImage`, `FollowUp`, `Conversation`, and `BusinessSetting`.
- No `Order`, `Transaction`, `Sale`, `Payment`, `Refund`, `Invoice`, `OrderItem`, or `LineItem` model exists.
- The local SQLite audit previously found no corresponding persisted table.
- Canonical transaction/import schemas are pending roadmap decisions in Phase 11.
- Therefore revenue, gross sales, net sales, refunds, units sold, product sales, average order value, repeat purchase, customer revenue, and revenue-derived conversion metrics cannot be calculated honestly at this stage.

**Behavior preserved**

- `backend/app/services/analytics.py` exposes `unavailable_analytics()` with explicit status `unavailable`, a source-table limitation reason, and the complete unavailable metric list.
- `GET /api/analytics/unavailable` returns that explicit response.
- `/api/analytics` includes the unavailable block in its snapshot.
- Existing customer lifetime value and product/catalog price fields are not used as substitutes for sales or revenue.
- Campaign budget is not used as spend or revenue.
- No synthetic business records or transaction tables were introduced.

**Files changed**

- `PROJECT_COMPLETION_ROADMAP.md` only.

**Production code/test changes**

- None.
- No new revenue or sales endpoint was created.
- No existing endpoint was modified.
- No test was rerun or changed because no implementation or regression was introduced.

**No-cost confirmation**

- No external API call was made.
- No paid service or subscription was used.
- No billing/quota setting changed.
- No synthetic business data was created.

**Required unblocking decisions**

1. Approve normalized transaction header and line-item schemas.
2. Approve transaction date, timezone, currency, status, customer, product, quantity, unit price, line amount, refund/reversal, and source-provenance fields.
3. Select gross-sales and net-sales formulas.
4. Define refund timing and reversal treatment.
5. Decide whether revenue completeness depends on transaction/activity import in Phase 11.
6. Add transaction entities and source-backed records before implementing Step 5 calculations.

**Step 5 handoff result**

- Step 5 is not complete and is explicitly blocked by a prerequisite dependency.
- This is not a failure of Steps 1–4.
- Continue roadmap work only after the source/formula decision is approved, or defer Step 5 until Phase 11 transaction ingestion is implemented.

#### Phase 9 — Step 6 focused formula, filter, boundary, and reconciliation tests

**Status:** COMPLETE for already implemented supported analytics.

**Implementation regression fixes**

- Applied lead `status` and `source` filters to the conversion-outcome and scoped-real-total queries.
- Applied customer `segment` filtering to scoped and real-total queries.
- Applied campaign `status` and `platform` filtering to scoped and real-total queries.
- Applied follow-up `status` filtering to scoped and real-total queries.
- Reworked empty/insufficient scope state so it distinguishes:
  - no real source records anywhere => `insufficient_data`;
  - real source records exist but a date/filter selection has no matches => `empty`.

**Test coverage added**

- Conversion-outcome formula reconciliation: converted 1, lost 1, denominator 2, conversion rate 50%.
- Lead source filter applied consistently to scope count and conversion outcome.
- Reconciliation of lead, customer, campaign, product, and follow-up records against temporary SQLite source rows.
- Filter selection with no matching real records returns `empty`, while a database with no real records remains `insufficient_data`.
- Existing coverage also verifies date boundaries, timezone conversion, malformed ranges/timezones/limits, demo/training exclusion, distribution limits, unavailable revenue metrics, API validation, and read-only behavior.

**Files changed**

- `backend/app/services/analytics.py`
- `backend/tests/test_analytics.py`
- `PROJECT_COMPLETION_ROADMAP.md`

**Commands executed**

- `Set-Location D:\Projects\BizzGrowthAI\backend; .\.venv\Scripts\python.exe -m pytest -q tests/test_analytics.py tests/test_analytics_api.py`

**Actual test result**

- **18 passed, 1 existing Starlette/FastAPI TestClient deprecation warning** in 7.51 seconds.

**No-cost confirmation**

- No external API call or provider request was made.
- No paid service, subscription, or billing/quota setting was used.
- No synthetic business data was persisted; tests used isolated temporary SQLite databases.
- Revenue/sales remain explicitly unavailable.

**Remaining work**

- Step 5: blocked by missing source-backed transaction/order data and an approved formula.
- Step 7: previously unstarted; now complete under the historical handoff below.
- Step 8: frontend tests for dashboard API values/filter/loading/error/empty behavior; not started.
- Step 9: manual UI/API reconciliation and remaining Phase 11/12 dependency documentation; not started.

#### Phase 9 — Step 8 frontend analytics regression tests

**Status:** COMPLETE for current frontend analytics integration.

**Regression correction**

- Found and fixed a Step 7 metric-label mismatch: the Today “New leads” card was using the full lead scope count instead of the `new` status-distribution count.
- The card now uses `status_distribution.find(item.value === "new")?.count`.
- Other lead status values remain shown in the API-backed pipeline distribution.

**Frontend coverage added**

- Analytics 30-day `start_date`, `end_date`, `limit=500`, campaign `status=active`, and follow-up `status=pending` request filters.
- Loading state before analytics responses resolve.
- Persisted analytics values and explicitly unavailable revenue.
- Insufficient-data and no-real-record states.
- Analytics API error state.
- Persisted prioritized-lead rendering.
- No hardcoded legacy values: `₹4.82L`, `1,284`, `8.42%`, and `Demo attribution` are absent.
- Structural assertions prevent ambiguous repeated numeric values.

**Dependencies and regressions checked**

- Step 8 depends on Steps 3–4 analytics service/API behavior and Step 7 Today integration.
- Step 5 remains blocked because no real transaction source or formula exists.
- No frontend/dashboard values are derived from demo data.
- Revenue and sales remain unavailable.
- Existing Social Planner and Campaign frontend regressions remain in the 40-test page suite.

**Files changed**

- `frontend/src/app/page.tsx`
- `frontend/src/app/page.test.tsx`
- `PROJECT_COMPLETION_ROADMAP.md`

**No production CSS or backend change was required in Step 8.**

**Commands executed**

- `Set-Location D:\Projects\BizzGrowthAI\frontend; npm test -- src/app/page.test.tsx`
- `Set-Location D:\Projects\BizzGrowthAI\frontend; npm run lint`
- `Set-Location D:\Projects\BizzGrowthAI\frontend; npx tsc --noEmit`
- `Set-Location D:\Projects\BizzGrowthAI\backend; .\.venv\Scripts\python.exe -m pytest -q tests/test_analytics.py tests/test_analytics_api.py`

**Actual test results**

- Frontend Vitest: **40 passed** in 14.10 seconds.
- Frontend ESLint: **passed**.
- Frontend TypeScript: **passed**.
- Backend analytics/service/API: **18 passed, 1 existing Starlette/FastAPI TestClient deprecation warning**.
- A stale frontend assertion initially expected the full lead scope count of 3 after “New leads” logic changed; corrected the test to assert the `new` status count of 2 in the New leads tile.

**No-cost confirmation**

- No external API/provider call was made.
- No live Groq or Cloudflare request was made.
- No paid service, subscription, or billing/quota setting was used.
- No synthetic business data was persisted.

**Remaining work**

- Step 9: manual UI/API reconciliation against known fixture records and documentation of remaining Phase 11/12 dependencies.
- Step 5: remains blocked until a source-backed transaction/order model and approved formula exist.
- Steps 10+ outside Phase 9 were not started.

#### Phase 9 — Step 9 final reconciliation and handoff

**Status:** COMPLETE for implemented Steps 1–4 and 6–8. Step 5 remains documented as blocked.

**Source reconciliation**

- Confirmed remaining Today hardcoded fixtures were removed; no old `₹4.82L`, `1,284`, `8.42%`, demo attribution, pipeline, or source fixture remains in the Today implementation.
- Existing Customer screen fixtures remain in a separate screen and were not modified in Phase 9; they are not Today analytics fixtures.
- Revenue and sales remain explicit `Unavailable` and point to the missing transaction source.
- New-lead count now uses the `new` status distribution, not the overall lead count.
- Priority leads use existing persisted priority API data and exclude demo/training records.

**Defects found and fixed during reconciliation**

- The Next.js 16 dev server blocked `127.0.0.1` HMR resources. Added `allowedDevOrigins: ["127.0.0.1", "localhost"]` to `frontend/next.config.ts`, restored client hydration, and reran the browser reconciliation.
- The prioritized-lead endpoint could return demo leads. Added `LeadModel.is_demo.is_(False)` in `backend/app/api/routes/leads.py`.
- Added frontend defense to filter demo leads from the prioritized-lead response before passing them to Today.
- Added 15-second `AbortSignal.timeout` protection to each Today analytics request so stalled requests resolve as bounded errors rather than indefinite loading.

**Manual browser/API reconciliation**

- Local frontend served successfully at `http://127.0.0.1:3000`.
- Local backend health and analytics endpoints responded successfully at `http://127.0.0.1:8000`.
- Browser UI reconciled to local persisted state:
  - Revenue: `Unavailable`; no transaction source.
  - New leads: `0` for the current 30-day data.
  - Conversion: insufficient data/no closed outcomes.
  - Active campaigns: insufficient data for the date/status selection.
  - Pending follow-ups: insufficient data.
  - Pipeline: persisted `contacted` lead count displayed.
  - Leads by source: persisted `Website` source displayed at 100%.
  - Follow-up priority: persisted non-demo `Venkatesh` lead was displayed; demo names disappeared.
- Live external Groq and Cloudflare providers were not called.

**Commands executed**

- `Set-Location D:\Projects\BizzGrowthAI\backend; .\.venv\Scripts\python.exe -m pytest -q tests/test_api.py tests/test_analytics.py tests/test_analytics_api.py tests/test_campaign_images_api.py tests/test_campaign_image_storage.py`
- `Set-Location D:\Projects\BizzGrowthAI\frontend; npm test -- src/app/page.test.tsx`
- `Set-Location D:\Projects\BizzGrowthAI\frontend; npm run lint`
- `Set-Location D:\Projects\BizzGrowthAI\frontend; npx tsc --noEmit`
- `curl.exe -sS -i http://127.0.0.1:8000/api/health`
- `curl.exe -sS -i "http://127.0.0.1:8000/api/analytics?..."`
- Browser open/reload and local Playwright reconciliation against `http://127.0.0.1:3000`.

**Actual test results**

- Backend API/analytics/campaign regressions: **57 passed, 1 Starlette/FastAPI TestClient deprecation warning**.
- Frontend page suite: **40 passed**.
- ESLint: **passed**.
- TypeScript: **passed**.
- Local health: HTTP 200.
- Analytics snapshot: HTTP 200.
- Local frontend: HTTP 200 after restart.

**Files changed during final reconciliation**

- `backend/app/api/routes/leads.py`
- `backend/tests/test_api.py`
- `frontend/src/app/page.tsx`
- `frontend/next.config.ts`
- `PROJECT_COMPLETION_ROADMAP.md`

**Outstanding blockers**

- Step 5 remains blocked: no real order/transaction/payment/refund data source or approved revenue formula exists.
- Revenue, sales, refunds, units sold, repeat purchase, average order value, and customer revenue remain unavailable.
- Manual date-picker/cross-browser UI verification is not a Phase 9 analytics blocker.
- Phase 11 data ingestion and transaction schema decisions are required before real revenue metrics can be implemented.

**Final Phase 9 status**

- Implemented and verified: Steps 1–4 and Steps 6–9.
- Step 5: documented blocked exception; no synthetic data or fabricated endpoints were introduced.
- Phase 9 does not mark revenue data complete.
- Phase 10 is not started.

#### Phase 9 — Step 7 Today dashboard API integration

**Status:** COMPLETE for API-backed supported metrics.

**Implementation**

- Added frontend analytics response types for the existing `/api/analytics` snapshot.
- Exported `TodayScreen` so it can be tested independently.
- Replaced the hardcoded Today summary cards with read-only analytics API values:
  - Revenue remains **Unavailable** with “No transaction source”.
  - New leads use the `new` status-distribution count.
  - Conversion uses the source-backed lead conversion-outcome percentage.
  - Active campaigns use `/api/analytics/campaigns?status=active`.
  - Pending follow-ups use `/api/analytics/follow-ups?status=pending`.
- Replaced the hardcoded weekly pipeline bars with lead status distribution counts from the analytics snapshot.
- Replaced hardcoded source percentages with persisted lead-source distribution counts and calculated percentages.
- Replaced hardcoded priority names with existing persisted prioritized-lead API data passed through `Home`.
- Added loading, API error, insufficient-data, and empty-state presentation.
- The 30-day query uses an inclusive start date and inclusive API end date; the backend applies the documented `[start_date, end_date + 1 day)` boundary.

**Preserved behavior**

- Revenue and sales remain explicitly unavailable.
- Demo/training records remain excluded by default in the backend analytics service.
- No synthetic business values or real-looking fallback numbers were added.
- Existing navigation and follow-up view actions remain unchanged.
- No Groq or Cloudflare request was added.

**Files changed**

- `frontend/src/app/page.tsx`
- `frontend/src/app/page.test.tsx`
- `frontend/src/app/globals.css`
- `PROJECT_COMPLETION_ROADMAP.md`

**Frontend tests added**

- Persisted analytics and unavailable revenue rendering.
- Empty/insufficient-state rendering.
- API error state.
- Persisted prioritized-lead rendering instead of hardcoded names.

**Commands executed**

- `Set-Location D:\Projects\BizzGrowthAI\frontend; npm test -- src/app/page.test.tsx`
- `Set-Location D:\Projects\BizzGrowthAI\frontend; npm run lint`
- `Set-Location D:\Projects\BizzGrowthAI\frontend; npx tsc --noEmit`

**Actual test results**

- Frontend Vitest: **37 passed** in 8.86 seconds.
- ESLint: **passed**.
- TypeScript `npx tsc --noEmit`: **passed**.
- Initial frontend run found one ambiguous test assertion where multiple summary/chart values were “2”; the assertion was changed to validate the Active campaigns tile structurally.
- A React lint rule initially rejected a synchronous loading-state reset inside the analytics effect; redundant state reset calls were removed and lint passed.

**No-cost confirmation**

- No external API/provider call was made in verification.
- No live Groq or Cloudflare request was made.
- No paid service, subscription, or billing/quota setting was used.
- No synthetic business data was persisted.

**Remaining work**

- Step 8: add or strengthen frontend tests for analytics values, filters, loading/error/empty states, and no hardcoded business fallback.
- Step 9: perform manual UI/API reconciliation and document remaining Phase 11/12 dependencies.
- Step 5: remains blocked for real revenue/sales endpoints.

#### Phase 9 — Step 3 bounded analytics service

**Implementation**

- Added `backend/app/services/analytics.py` as a read-only analytics service.
- Added `AnalyticsDateRange` for validated IANA/report timezone names, inclusive `start_date`, exclusive `end_date + 1 day`, and UTC-naive database-bound conversion.
- Added `AnalyticsFilters` with demo inclusion, status/source/segment/platform filters, and a distribution limit capped at 500.
- Added bounded lead, customer, product, campaign, and follow-up query functions plus `analytics_snapshot()`.
- Distribution queries use `GROUP BY`, ordering, and `LIMIT`.
- Count and aggregate queries use SQLAlchemy aggregates rather than loading full result sets.
- Existing persisted `created_at` or `due_at` fields are used; no source/effective-date field is invented.
- UTC and `Asia/Kolkata` work without an additional timezone-data dependency. Unknown timezone names are rejected. On systems with IANA timezone data, `ZoneInfo` is used for DST-aware boundaries.
- Empty data returns explicit `empty` or `insufficient_data`; it does not become zero for insufficient source-backed real data.
- Revenue, gross/net sales, refunds, units sold, product sales, average order value, repeat purchase, and customer revenue remain explicit `unavailable` values.
- Catalog price totals and campaign budget totals are labeled as catalog/planned values, with currency unavailable and caveats against interpreting them as revenue or spend.

**Filters and exclusions**

- Demo records are excluded by default across customer, product, campaign, and follow-up analytics.
- Lead analytics always excludes `is_training_sample=True`; demo leads are excluded unless `include_demo=True`.
- Lead filters: status and source.
- Customer filters: segment.
- Campaign filters: status and platform.
- Follow-up filters: status.
- Date ranges use UTC-naive lower/upper bounds derived from the requested reporting timezone.
- Date boundary semantics are `[start_date, end_date + 1 day)`.

**Files changed**

- `backend/app/services/analytics.py`
- `backend/tests/test_analytics.py`
- `PROJECT_COMPLETION_ROADMAP.md`

**Production behavior changed**

- No router was added or changed.
- No frontend/dashboard component was changed.
- No database table or seed record was changed.
- No external API or provider call was made.
- No paid service or billing setting was used.

**Commands executed**

- `Set-Location D:\Projects\BizzGrowthAI\backend; .\.venv\Scripts\python.exe -m pytest -q tests/test_analytics.py`

**Actual test results**

- Initial timezone-data run: 8 failed, 1 passed because Windows lacked IANA tzdata.
- Root-cause fix: added zero-dependency UTC and Asia/Kolkata fallback handling; unknown zones remain rejected.
- SQLAlchemy aggregate correction: replaced invalid `func.case(...)` usage with SQLAlchemy `case(...)`.
- Final focused run: **9 passed in 2.72 seconds**.

**Remaining work**

- Phase 9 Step 4: add analytics API response schemas and read-only endpoints for the supported source-backed metrics.
- Step 5 remains blocked for revenue/sales because no transaction source exists.
- No dashboard/frontend implementation was performed.

### Reusable handoff template — duplicate and complete after every step

- **Current phase and step:**
- **Objective:**
- **What was implemented:**
- **What was deliberately not implemented:**
- **Exact files created:**
- **Exact files modified:**
- **Database changes:**
- **API changes:**
- **Frontend changes:**
- **Tests executed (exact commands):**
- **Exact test results:**
- **Failed tests and fixes:**
- **Checks not executed:**
- **Manual verification completed:**
- **Manual verification pending:**
- **Known issues:**
- **Budget/provider considerations:**
- **Decisions made:**
- **Decisions still pending / approval needed:**
- **Exact next step:**
- **Ready-to-use prompt for the next coding agent:**

### Demo dataset implementation — 2026-12-15

**Status:** Implemented with focused automated verification. The live application was unavailable for end-to-end UI verification in this session.

- Seeded Dataset 1 per user from `test-data/business-dataset-1.csv` as an idempotent demo `BusinessDataset` and ready `DatasetVersion`.
- The seed creates exactly 85 linked business records: 25 leads, 20 customers, 20 transactions, 5 campaigns, and 15 follow-ups. Transactions reference seeded customers; each follow-up references exactly one seeded lead or customer; campaign audience IDs reference the seeded dataset. Source rows retain record provenance.
- Demo seeding preserves a user's existing active uploaded dataset and refuses to seed duplicate lead/customer contacts. New users receive demo data during registration; existing users are seeded at startup. Demo datasets remain selectable after an upload.
- Dataset-version context is used by analytics, business-data Assistant retrieval, campaign generation, social-content generation, and frontend Customers, Campaigns, Follow-ups, Social Planner, and Assistant requests. Frontend sections remount on dataset changes to clear stale state.
- The Assistant's factual responses use persisted records; Groq remains the text provider for generated social/campaign content. Provider-context tests use mocks; no live Groq call was made.
- Fixed the legacy transaction-table migration: existing databases now receive nullable dataset/source lineage columns and a non-null `is_demo` column with a false default, preserving existing transaction rows.
- Existing upload/ownership behavior was not reset or bypassed. No file-import retry, external communication, or database deletion was performed.

**Focused verification**

- `backend\.venv\Scripts\python.exe -m pytest tests\test_demo_dataset.py tests\test_assistant.py -q --tb=short --maxfail=1` — **79 passed**, 1 existing Starlette/httpx deprecation warning.
- Backend tests verify idempotent 85-record seeding, existing-upload preservation, duplicate-contact refusal, transaction migration preservation, record relationships, API counts, lead stage/source distributions, campaign/follow-up metrics, revenue/refund/net totals against persisted transactions, follow-up creation for leads and customers, lead status/create updates, Assistant answers from stored customer/lead/transaction/campaign data, and mocked Groq context.
- An additional in-memory SQLite seed/analytics run committed the 85 records and calculated: leads **25** (5 each in new/contacted/interested/converted/lost; 5 each from LinkedIn/Partner/Referral/Trade Show/Website); customer **20** (4 each in At Risk/Core/Growth/Loyal/New; sentiment 7 Negative, 7 Neutral, 6 Positive); conversions **5/10 = 50%**; transactions **20**, of which 18 completed/refunded, gross **$8,200**, refunds **$1,691**, net **$6,509**; campaigns **5** (2 active, 1 completed, 1 paused, 1 scheduled; planned budget **$6,000**); follow-ups **15** (6 pending, 4 overdue, 3 completed, 2 cancelled). Lead stages/sources, customer segment/sentiment, and the five prioritized follow-ups were compared directly to persisted rows.
- `frontend` `npm run test -- src/app/page.test.tsx` — **63 passed**.
- `frontend` `npm run lint` — **passed**.
- `frontend` `npx tsc --noEmit` — **passed**.
- Live service probe did not establish an available app: `http://localhost:8000/health` returned 404 and `/api/health` timed out. No browser/UI or live-provider results are claimed.

**Files changed for this objective**

- Backend: `app/database/seed.py`, `app/database/connection.py`, `app/models/entities.py`, `app/main.py`, `app/api/routes/auth.py`, `app/api/routes/datasets.py`, `app/api/routes/assistant.py`, `app/api/routes/campaigns.py`, `app/schemas/entities.py`, `app/services/dataset_context.py`, `app/services/groq.py`, and `tests/test_demo_dataset.py`.
- Frontend: `src/app/page.tsx` and `src/app/page.test.tsx`.
- Handoff: `PROJECT_COMPLETION_ROADMAP.md`.

**Remaining limitation:** The seeded data and dashboard/Assistant behavior are verified through the focused TestClient suite, but the actual running UI could not be reconciled in this session because the backend endpoint was unavailable. No claim is made that live dashboard screens or a live Groq response were manually verified.

### Demo data dashboard — 2026-12-15

**Status:** Implemented and focused automated checks passed. No live service was restarted.

- Expanded the existing per-owner demo dataset in place, preserving its dataset version and all uploaded datasets. The one-time audit marker makes volume seeding idempotent and ensures later user changes are not reset at startup.
- The persisted demo version now contains **15,045 leads, 8,420 customers, 54 transactions, 7 active campaigns, and 140 follow-ups**, including **131 pending**. Relationships stay within the same owner/version: transactions point to demo customers; follow-ups point to demo leads/customers; campaigns retain linked audience IDs.
- Generated 15,020 synthetic leads, 8,400 synthetic customers, 34 completed USD transactions, two active campaigns, and 125 future-due pending follow-ups. Existing campaign records are activated once during the initial dashboard expansion. All additions are real database records, not dashboard-only constants.
- Calculated all-time dashboard values from persisted rows: leads **15,045**, customers **8,420**, conversion **40.01%**, net revenue **$40,509**, active campaigns **7**, pending follow-ups **131**. The latest-30-day lead count remains displayed as supporting text.
- Dashboard KPI cards now use the all-time active dataset for totals/revenue/conversion and status-filtered all-time queries for active campaigns and pending/overdue follow-ups. Empty metrics display zero values instead of “Insufficient data”; thousands separators are applied.
- Dashboard and application headings identify the workspace as **DEMO DATA**, including the mobile header.
- Campaign history now supports Activate/Pause and Delete using the existing authenticated campaign APIs. Status/deletion changes update persisted analytics; generated campaigns remain drafts until explicitly activated.
- Added authenticated `/transactions` list/create/update support with selected-version scoping and same-version customer validation. Completed and refunded records update revenue analytics.
- Assistant dataset context now includes generated records without requiring import source-row links, uses actual category counts, and returns bounded record matches for factual lead/customer questions.

**Focused verification**

- `backend\.venv\Scripts\python.exe -m pytest tests\test_demo_dataset.py -q --tb=short` — **8 passed**, 1 existing Starlette/httpx deprecation warning. Covers target counts, revenue and conversion calculations, Assistant retrieval for generated contacts, persisted lead/customer/transaction/follow-up/campaign changes, repeated-seed idempotency, and existing dataset preservation.
- `frontend` `npm run test -- src/app/page.test.tsx -t "Today analytics dashboard|Campaign status and deletion"` — **10 passed, 55 skipped**. Covers visible KPI values, all-time dataset requests, and campaign activation/pause/deletion UI actions.
- `frontend` ESLint for `src/app/page.tsx` and `src/app/page.test.tsx` — **passed**.
- `frontend` `npx tsc --noEmit` — **passed**.

**Files changed for this objective**

- Backend: `app/database/seed.py`, `app/services/dataset_context.py`, `app/api/routes/transactions.py`, `app/main.py`, `app/schemas/entities.py`, and `tests/test_demo_dataset.py`.
- Frontend: `src/app/page.tsx`, `src/app/page.test.tsx`, and `src/app/globals.css`.
- Handoff: `PROJECT_COMPLETION_ROADMAP.md`.

**Implementation-time limitation:** The initial implementation was verified by automated tests only. This was superseded by the live UI verification below.

### Live UI functional verification — 2026-12-15

**Status:** Partial. Authenticated browser workflows were executed. Several application sections work, but the live workspace does not match the populated demo baseline and live business-data Assistant retrieval remains unresolved.

- Dashboard initially displayed **$0.00 revenue** (no completed/refunded transactions), **1 lead**, **100 customers**, **0.00% conversion**, **0 active campaigns**, and **0 pending follow-ups**. This differs from the seeded target values above. The Data screen showed **Imported Dataset · Active**; no import was attempted.
- Leads: created a synthetic lead and verified the dashboard count changed **1 → 2**; edited its name/source; deleted that synthetic lead and verified the count returned to **1**. A second synthetic lead was created and persisted, bringing the count to **2**.
- Follow-ups: created a pending reminder for the second synthetic lead and verified the dashboard count changed **0 → 1**; completed it and verified the count returned to **0**. Deleting the first synthetic lead left its reminder linked to the reused lead ID in the live database. The test-only reminder was removed through the UI.
- Campaigns: Groq campaign generation saved a review-required draft. Activating, pausing, and reactivating the synthetic campaign changed the dashboard count **0 → 1 → 0 → 1**. No campaign was published or sent.
- Social Planner: generated captions for Instagram and Facebook, saved both as drafts, edited the Instagram draft, and verified the saved posts and edit remained after navigation/reload. No posts were published.
- Assistant: regular Groq content generation succeeded and the conversation was saved. A business-data question about the synthetic lead returned the live backend's old “Only imported, non-demo records…” fallback instead of the record. The current source was corrected to include records scoped to the selected dataset version, and a focused regression passed; the live backend did not load that change. No local listener for port 8000 was visible to the shell, so restarting it was not safe.
- Customers: the page exposed segment, stored lifetime-value, and sentiment summaries, but no customer list/details or customer-create workflow. No customer was created.
- Transactions: no transaction section or creation workflow was exposed; dashboard revenue remained $0.00. Campaigns, Data, Today, Leads, Follow-ups, Customers, Social Planner, and Assistant were visited.
- A second live issue was fixed in source: lead deletion now removes linked follow-ups within the same owner/dataset version. The focused regression reproduced and then passed. This fix is also not confirmed in the running server.

**Focused verification after the fixes:** Five targeted backend tests covering demo-tagged Assistant context, lead deletion/reminder integrity, seeded Assistant and analytics, campaign/social context, and selected-version context — **5 passed**, with one existing Starlette/httpx deprecation warning. `git diff --check` passed for the changed files.

**Remaining unverified:** The live Assistant data lookup after backend reload; the expected large seeded dashboard totals and revenue; customer creation/details; transaction analytics beyond the live zero-value state. The live browser session did not show an import/upload attempt or any external communication.

### Production signup � seed revenue type fix

- Fixed demo dashboard seeding in `backend/app/database/seed.py` by normalizing transaction amounts to `Decimal` before revenue calculations.
- Added a regression test in `backend/tests/test_demo_dataset.py`. Note: SQLite may coerce string amounts to Decimal, so direct reproduction of the production type mismatch is not yet guaranteed.
- Focused tests: **11 passed**.
- Full backend suite: **104 passed, 2 failed; interrupted before completion**. The failures concern ML training sample expectations and demo-lead isolation; they remain unresolved.
- Production health and database connectivity verified. Signup still requires deployment verification.
- Next: commit and deploy the fix, then verify production registration.
