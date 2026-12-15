# BizzGrowth AI
## Project Report and Academic Submission Document

**Project:** BizzGrowth AI â€” Intelligent Business Growth and Marketing Automation
**Report date:** 15 December 2026
**Prepared from:** Existing project source, roadmap, database, configuration, and application state
**Technology base:** Next.js, React, FastAPI, SQLAlchemy, SQLite, Groq, Cloudflare Workers AI

---

## Table of Contents

1. Abstract
2. Introduction
3. Problem Statement and Motivation
4. Objectives and Scope
5. Proposed Solution
6. Complete System Workflow
7. Implemented Feature Documentation
8. Technology Stack and Architecture
9. AI and Data Intelligence
10. Database and Data Management
11. Screenshots and Application State
12. Future Scope
13. Security, Scalability, and Limitations
14. Project Setup and Execution
15. Testing and Verification Context
16. Conclusion
17. References
18. Glossary
19. Abbreviations
20. Feature Summary Table

---

# 1. Abstract

BizzGrowth AI is a full-stack business-growth application that combines lead management, customer records, follow-ups, campaigns, social post planning, data imports, analytics, and AI-assisted content generation. The frontend is an interactive Next.js/React application, while the backend uses FastAPI and SQLAlchemy with SQLite storage. The implementation supports authenticated sessions and owner-scoped access to protected business resources.

The system converts uploaded CSV/XLSX business information into versioned datasets and source-linked records. It also supports lead scoring with scikit-learn, dataset-aware analytics, and bounded business-context requests to Groq for text and data questions. The campaign and Social Planner modules can generate drafts and, where configured, call Cloudflare Workers AI to create poster images. Generated marketing material remains reviewable and is not automatically published or sent.

The project has a substantial local implementation: protected APIs, dataset import and activation, provenance, EDA and ML workflow metadata, lead/customer/follow-up/campaign/social modules, session authentication, and a responsive UI. It does not represent a production-grade autonomous marketing platform. Live external-provider usage is optional and was not assumed for this report. The report therefore separates confirmed implemented behavior from FUTURE SCOPE.

# 2. Introduction

Small and growing businesses frequently manage leads, customer relationships, marketing tasks, and datasets across disconnected spreadsheets and tools. This creates duplicate records, delayed follow-up, weak data visibility, and inconsistent marketing communication. BizzGrowth AI provides a unified application shell intended to improve these workflows by storing the underlying records, applying lead scoring, surfacing analytics, and generating draft content with AI.

The application has eight main user-facing areas:

1. Today dashboard.
2. Leads.
3. Customers.
4. Follow-ups.
5. Campaigns.
6. Social Planner.
7. AI Assistant.
8. Data Management.

The implementation is grounded in source records rather than purely decorative metrics. The analytics service uses persisted database values, reporting date ranges, dataset filters, and explicit insufficient-data states. Some older demo values remain useful as seed data, but production-facing dashboards can exclude demo/training records and clearly identify unavailable revenue or transaction metrics.

# 3. Problem Statement and Motivation

## 3.1 Problem statement

Business teams need one application that can:

- maintain and classify leads;
- preserve customer information and segments;
- plan and track follow-ups;
- prepare campaign drafts and internal social content;
- import and version business datasets;
- analyze source-backed metrics;
- use AI while constraining generated claims to available business evidence.

A basic CRM or dashboard does not address these needs when it is not connected to a governed dataset and cannot isolate one user's records from another.

## 3.2 Motivation

The project was motivated by the repetitive operational cost of manually prioritizing leads, recalling customer context, organizing reminders, preparing campaign material, and separating demo records from real imports. BizzGrowth AI demonstrates how these responsibilities can share a common backend, database lineage, and AI context.

# 4. Objectives and Scope

## 4.1 Objectives

- provide CRUD workflows for lead, customer, follow-up, campaign, and social data;
- prioritize open leads using persisted scoring fields;
- support lead follow-up reminders and generated follow-up drafts;
- support dataset upload, preview, validation, confirmation, and version activation;
- maintain lineage from source rows to imported business records;
- calculate source-backed analytics and clearly mark unsupported metrics;
- integrate Groq for text generation and Cloudflare Workers AI for image generation;
- enforce authenticated access and owner scope for protected resources;
- prevent demo/training records from contaminating production analytics.

## 4.2 Scope

The current scope is a local/web application, not an external publishing or delivery platform. Social posts are created and planned; they are not published. Campaigns remain drafts and require explicit approval outside an automatic publishing mechanism. Follow-up reminders support draft generation but do not send email or messages. Data imports support CSV and XLSX, but the canonical live transaction/import policy remains subject to approved schemas.

# 5. Proposed Solution

BizzGrowth AI uses a layered architecture:

- Next.js renders the responsive application and maintains navigation, theme, authentication, loading, error, and data-state UI.
- FastAPI exposes REST routes for authentication, business CRUD, data imports, analytics, AI, ML, and image operations.
- SQLAlchemy models the database and owner/dataset relationships.
- SQLite provides a simple local database.
- scikit-learn trains a lead-conversion model from persisted lead outcomes.
- Groq generates marketing text and answers data questions.
- Cloudflare Workers AI generates campaign and social poster images when credentials are configured.
- Browser/local storage retains theme preference and HttpOnly cookies maintain server sessions.

## 5.1 Major innovations

- active and explicit dataset-version context;
- source-row and target-record lineage;
- owner-scoped protected ORM operations;
- demo/training exclusion in analytics and lead scoring;
- bounded source-linked AI context;
- deterministic insufficient-data and unavailable-metric states;
- explicit draft/no-publishing and no-automatic-send boundaries.

# 6. Complete System Workflow

```mermaid
flowchart LR
    U[User] --> F[Next.js Frontend]
    F -->|Cookie + JSON| A[FastAPI API]
    A -->|Authenticate| S[Auth Session]
    A -->|Owner-scoped ORM| D[(SQLite Database)]
    D --> A
    A -->|Analytics| F
    A -->|Groq request| G[Groq API]
    G --> A
    A -->|Image request| C[Cloudflare Workers AI]
    C --> A
```

**Primary workflow:**

1. The user signs in or creates an account.
2. The frontend calls `/auth/me` to verify the session.
3. Protected screens load owner-scoped records.
4. The user selects a dataset version or the application resolves the active ready version.
5. Leads, customers, analytics, campaigns, follow-ups, social posts, and Assistant requests use that context where supported.
6. Data imports are previewed and validated before explicit confirmation.
7. Confirmed imports create normalized records and source provenance.
8. Lead scoring or workflow training uses eligible records and stores readiness/evaluation metadata.
9. Groq or Cloudflare calls produce drafts or images that are persisted for later review.
10. The user revises or deletes local drafts; no external publishing occurs automatically.

# 7. Implemented Feature Documentation

## 7.1 Dashboard / Today

**Purpose:** provide a consolidated overview of leads, customer activity, campaigns, follow-ups, and supported analytics.

**User actions:**

- navigate to detailed sections;
- view loading, insufficient-data, unavailable, and API-error states;
- inspect priority leads;
- switch the active reporting dataset where dataset controls are available.

**How it works:** The frontend requests the `/api/analytics` snapshot and selected domain analytics. Its 30-day view uses inclusive reporting dates and the configured timezone. Revenue remains unavailable where no approved transaction source exists. The UI does not derive business values from invented frontend fallbacks.

**Technical implementation:** `TodayScreen` in `frontend/src/app/page.tsx`, analytics routes in `backend/app/api/routes/analytics.py`, and bounded SQL aggregation in `backend/app/services/analytics.py`.

**Other-section connections:** dashboard lead totals connect to Leads; follow-up counts connect to Follow-ups; campaign status connects to Campaigns; customer totals connect to Customers and Data.

**Business use case:** a manager sees the current source-backed operating snapshot before deciding where to follow up or which segment needs attention.

## 7.2 Leads

**Purpose:** maintain leads and prioritize them for conversion activities.

**Implemented functionality:**

- list leads;
- create a lead;
- read lead details;
- edit a lead;
- delete a lead;
- score a lead or all open leads;
- train the lead model;
- retrieve prioritized open leads;
- persist engagement, status, source, score, classification, conversion probability, and demo/training flags.

**How it works:** lead scoring uses the configured scikit-learn pipeline and lead source/engagement features. Training requires eligible labeled Converted/Lost examples. Open lead predictions are stored as score and conversion probability fields. Owner and dataset scopes restrict records and model state.

**Technical implementation:** `LeadsScreen`, `/api/leads`, `/api/leads/model/train`, `/api/leads/score`, and `backend/app/services/lead_scoring.py`.

**Connections:** follow-ups can be linked to leads; prioritized leads can appear on Today; imported leads preserve source-row lineage; Lead status feeds analytics.

**Business use case:** sales teams can prioritize warm/hot leads and review persisted conversion probabilities rather than relying solely on manual judgment.

## 7.3 Customers

**Purpose:** manage customer records and segmentation.

**Implemented functionality:**

- list customers;
- create, update, read, and delete customer records;
- display segment and sentiment information;
- show active-dataset scope and dataset-related labels;
- provide customer intelligence endpoints and source-backed recommendations where sufficient data exists.

**Technical implementation:** resources route/customer model support, analytics intelligence routes, and dataset-linked Customer records.

**Connections:** customers connect to transactions, follow-ups, analytics, customer intelligence, and source datasets.

**Business use case:** customer segments and activity support targeted outreach and identify records requiring follow-up.

## 7.4 Follow-ups

**Purpose:** schedule and track lead/customer reminders without sending them externally.

**Implemented functionality:**

- list follow-ups and filter status;
- create reminders with due date, channel, priority, message, and lead/customer link;
- update status and details;
- mark reminders completed;
- delete reminders;
- automatically classify overdue pending items based on due time;
- generate Groq-assisted email/communication drafts for lead-linked reminders.

**Technical implementation:** `FollowUpsScreen`, `/api/follow-ups`, and the follow-up Groq status/draft endpoints.

**Connections:** follow-ups link to Leads or Customers and feed Today/analytics.

**Business use case:** sales and account teams can keep reminders visible and prepare draft communication for review.

## 7.5 Campaigns

**Purpose:** create and manage marketing campaign drafts.

**Implemented functionality:**

- view persisted campaigns;
- generate AI campaign drafts from name, objective, platform, business/product/service information, audience, and budget;
- save drafts with generated headlines, copy, calls to action, hashtags, audience suggestion, and strategy;
- activate approved/ready campaign workflows in the UI;
- regenerate unapproved drafts;
- generate, preview, download, regenerate, and delete campaign images;
- preserve campaign generation metadata and dataset lineage.

**Technical implementation:** `CampaignsScreen`, `/api/campaigns`, Groq JSON response generation, Cloudflare image integration, campaign image storage.

**Connections:** campaign data is linked to the active dataset; campaign context contributes to dataset/marketing analytics and AI context.

**Business use case:** marketers can prepare and review structured campaign drafts, but no campaign is published or sent automatically.

## 7.6 Social Planner

**Purpose:** plan social posts as internal drafts.

**Implemented functionality:**

- create, list, edit, and delete social posts;
- select platform;
- set planned date/time;
- save draft or planned status;
- filter posts by platform/status/date;
- generate and store poster image candidates;
- preview/select/delete images.

**Technical implementation:** `SocialPlannerScreen`, `/api/social-posts`, the SocialPost model, Cloudflare image storage and metadata.

**Connections:** social posts are attached to the active dataset version; captions and images are persisted locally and remain internal.

**Business use case:** marketing teams can maintain a content calendar and review generated poster variants without posting externally.

## 7.7 AI Assistant

**Purpose:** generate marketing content and answer source-backed business questions.

**Implemented functionality:**

- maintain conversation threads;
- generate marketing copy for supported content types;
- regenerate from a saved prompt and original settings;
- retrieve conversation history;
- answer `data_question` requests from the resolved dataset context;
- store user and assistant messages and generation metadata;
- return the conversation ID in a response header.

**Technical implementation:** `AssistantScreen`, `/api/assistant`, Groq chat completions, bounded dataset context, and persisted Conversation records.

**Connections:** active dataset records provide leads, customers, products, transactions, campaigns, and follow-ups to the Assistant. It may share context with analytics and dashboard operations.

**Business use case:** users can prepare content drafts or ask bounded questions about their active business dataset.

## 7.8 Data Management

**Purpose:** manage imported datasets, versions, source provenance, EDA, and ML workflows.

**Implemented functionality:**

- list datasets and versions;
- create/import CSV or XLSX datasets;
- preview bounded uploads and validation diagnostics;
- explicitly confirm a validated import;
- activate ready dataset versions;
- view dataset details, source rows, EDA, history, and workflows;
- update dataset metadata;
- archive and restore datasets/versions;
- train lead workflows for explicit dataset versions.

**Technical implementation:** `/api/imports`, `/api/datasets`, `/api/datasets/{id}/eda`, `/api/ml/workflows`, import parser/service modules, and database lineage entities.

**Connections:** imported leads/customers/products/feed Lead, Customer, analytics, Assistant, and lead-training workflows.

**Business use case:** the user maintains controlled, repeatable business datasets instead of overwriting or mixing unrelated files.

# 8. Technology Stack and Architecture

| Area | Technology | Responsibility |
|---|---|---|
| Frontend framework | Next.js 16 App Router | application shell and routing |
| UI library | React 19 | components and client state |
| Language | TypeScript | frontend typing |
| Styling | CSS, Tailwind/Turbopack configuration | responsive layout and theme |
| Icons | Lucide React | interface icons |
| Tests | Vitest, Testing Library, JSDOM | frontend behavior tests |
| Backend framework | FastAPI | REST API |
| Runtime | Uvicorn | ASGI server |
| Language | Python | backend, imports, analytics, ML |
| ORM | SQLAlchemy 2 | database models and queries |
| Database | SQLite | local persistence |
| Validation | Pydantic | request/response schemas |
| ML | scikit-learn | lead-conversion pipeline |
| Text AI | Groq API | chat completions and structured marketing JSON |
| Image AI | Cloudflare Workers AI | campaign/social generated images |
| Storage | Local filesystem | campaign, social, and import metadata/image files |
| Environment | python-dotenv | local environment loading |
| HTTP | HTTPX | provider and HTTP communication |

## 8.1 System architecture

```mermaid
flowchart TB
    subgraph Browser["Browser / Client"]
        UI[React Screens]
        State[Local UI State]
        Theme[Theme localStorage]
    end
    subgraph Server["FastAPI Backend"]
        Auth[Session Auth]
        Routes[REST Routers]
        Dataset[Dataset Context]
        Analytics[Analytics Service]
        ML[Lead Scoring]
        Import[Import Processing]
        Groq[Groq Client]
        Images[Cloudflare Image Client]
    end
    subgraph Data["Persistence"]
        DB[(SQLite)]
        Files[(Local Storage)]
    end
    UI --> Routes
    Theme --> UI
    Routes --> Auth
    Routes --> Dataset
    Dataset --> DB
    Analytics --> DB
    ML --> DB
    Import --> DB
    Import --> Files
    Groq --> Routes
    Images --> Files
    Routes --> DB
```

## 8.2 Frontend-backend communication

```mermaid
sequenceDiagram
    participant C as Browser
    participant F as Next.js
    participant B as FastAPI
    participant DB as SQLite
    C->>F: Open application
    F->>B: GET /api/auth/me (credentials)
    B->>DB: Resolve HttpOnly session
    DB-->>B: Session/user
    B-->>F: Authenticated user or 401
    F->>B: Protected API request with cookie
    B->>DB: Owner/dataset-scoped query
    DB-->>B: Results
    B-->>F: JSON response
    F-->>C: Render screen/state
```

## 8.3 Database/data flow

```mermaid
flowchart LR
    Upload[CSV/XLSX Upload] --> Preview[Preview + Validation]
    Preview --> Confirm[Explicit Confirmation]
    Confirm --> Batch[ImportBatch]
    Confirm --> Source[SourceRows]
    Confirm --> Records[Leads/Customers/Products/Transactions]
    Batch --> Version[DatasetVersion]
    Source --> Version
    Records --> Version
    Version --> Analytics
    Version --> Assistant
    Version --> ML[ML Workflow]
```

# 9. AI and Data Intelligence

## 9.1 Groq integration

The backend sends chat-completion requests to `https://api.groq.com/openai/v1/chat/completions`. The configured model defaults to `openai/gpt-oss-20b`; it can be overridden through environment configuration. Status checks call the provider model list. Generation requests use JSON mode for campaign structures where specified and enforce Pydantic validation.

Prompts include user-selected task, platform, tone, business context, product details, audience, and objective. For Assistant data questions, the backend builds a bounded data context before formulating or answering the question. The system rejects unsupported marketing or product claims in rule-checked generation paths.

## 9.2 Text generation workflow

```mermaid
sequenceDiagram
    participant U as User
    participant F as Frontend
    participant B as Assistant/Campaign API
    participant D as Dataset Context
    participant G as Groq
    U->>F: Submit prompt or campaign brief
    F->>B: Authenticated JSON request
    B->>D: Resolve active/explicit dataset
    D-->>B: Bounded business records
    B->>B: Construct prompt and validate input
    B->>G: POST chat/completions
    G-->>B: Generated text/JSON
    B->>B: Validate claims and structure
    B->>D: Persist conversation/campaign/follow-up
    B-->>F: Generated response/model metadata
    F-->>U: Render draft for review
```

## 9.3 Image generation

Campaign and Social Planner image generation is implemented through Cloudflare Workers AI. The project has explicit configuration fields for account ID, API token, image model, timeout, and local storage. Campaign and social image metadata and image files are stored separately. Image variants can be previewed, downloaded where supported, selected, regenerated, or deleted.

The live provider was not assumed in this report. Source confirms an external image integration, but the report does not claim a successful live allowance or generation.

# 10. Database and Data Management

The main SQLite entities include:

- `users` and `auth_sessions`;
- `leads`, `customers`, `products`, and `transactions`;
- `campaigns` and `campaign_images`;
- `social_posts` and `social_post_images`;
- `follow_ups`;
- `conversations`;
- `business_settings`;
- `business_datasets`, `dataset_versions`, `import_batches`, `uploaded_files`, and `source_rows`;
- `dataset_audit_records` and `ml_workflows`.

## 10.1 Relationships

- A user can own business and data records.
- A dataset can have multiple versions.
- An import batch belongs to a dataset version and can contain uploaded files and source rows.
- Source rows map to normalized target records.
- Leads, customers, products, transactions, campaigns, social posts, follow-ups, and conversations can carry dataset-version lineage.
- A campaign can have multiple campaign images.
- A social post can have multiple social-post images.
- Follow-ups can optionally link to a lead or customer.

```mermaid
erDiagram
    USERS ||--o{ AUTH_SESSIONS : creates
    USERS ||--o{ BUSINESS_DATASETS : owns
    BUSINESS_DATASETS ||--o{ DATASET_VERSIONS : has
    DATASET_VERSIONS ||--o{ IMPORT_BATCHES : receives
    IMPORT_BATCHES ||--o{ UPLOADED_FILES : contains
    IMPORT_BATCHES ||--o{ SOURCE_ROWS : contains
    DATASET_VERSIONS ||--o{ SOURCE_ROWS : versions
    DATASET_VERSIONS ||--o{ LEADS : contains
    DATASET_VERSIONS ||--o{ CUSTOMERS : contains
    DATASET_VERSIONS ||--o{ PRODUCTS : contains
    DATASET_VERSIONS ||--o{ TRANSACTIONS : contains
    CUSTOMERS ||--o{ FOLLOW_UPS : receives
    LEADS ||--o{ FOLLOW_UPS : receives
    DATASET_VERSIONS ||--o{ CAMPAIGNS : contains
    CAMPAIGNS ||--o{ CAMPAIGN_IMAGES : has
    DATASET_VERSIONS ||--o{ SOCIAL_POSTS : contains
    SOCIAL_POSTS ||--o{ SOCIAL_POST_IMAGES : has
```

## 10.2 Data isolation

Protected API routers use a shared authenticated-user dependency. Owned ORM models include `owner_id`, and list/read/update/delete operations are designed to scope rows to the current owner. Dataset, import, source-row, audit, and ML records are owner-scoped. Legacy records with no verified owner remain unassigned and inaccessible until an approved ownership mapping exists.

## 10.3 Demo data

Demo seed records are marked `is_demo=True`. Lead analytics excludes training samples and demo leads by default; customer, product, campaign, and follow-up analytics apply demo exclusions in the applicable service logic. Dataset activity distinguishes demo datasets from imported datasets.

## 10.4 Existing database snapshot

The existing SQLite database contains the following table-row counts at inspection time:

| Table | Approximate row count |
|---|---:|
| users | 1 |
| auth_sessions | 5 |
| business_datasets | 14 |
| dataset_versions | 14 |
| leads | 15,077 |
| customers | 8,521 |
| campaigns | 21 |
| follow_ups | 145 |
| social_posts | 6 |
| transactions | 54 |
| products | 1 |
| import_batches | 14 |
| source_rows | 1,201 |

The report does not reproduce actual user, lead, customer, or campaign details.

# 11. Screenshots and Application State

## 11.1 Captured genuine screenshot

The browser session could reach the local application, but no authenticated browser session was available to the screenshot tool. Therefore the application rendered the sign-in screen and no protected main-section data was captured.

![BizzGrowth AI sign-in screen](docs/project-report/screenshots/01-login.png)

**Caption:** Genuine capture of the local BizzGrowth AI sign-in screen. No credentials or private records are displayed.

## 11.2 Required section screenshots

| Application section | Screenshot status |
|---|---|
| Dashboard / Today | Not captured: protected screen requires an authenticated browser session |
| Leads | Not captured: protected screen requires an authenticated browser session |
| Customers | Not captured: protected screen requires an authenticated browser session |
| Follow-ups | Not captured: protected screen requires an authenticated browser session |
| Campaigns | Not captured: protected screen requires an authenticated browser session |
| Social Planner | Not captured: protected screen requires an authenticated browser session |
| AI Assistant | Not captured: protected screen requires an authenticated browser session |
| Data Management | Not captured: protected screen requires an authenticated browser session |

No fabricated section screenshots were added. This report distinguishes unavailable visual evidence from source-confirmed functionality.

# 12. Future Scope

All items in this chapter are **FUTURE SCOPE** and are not implemented merely because they are described here.

## A. Email automation

- **Capability:** generate and personalize email campaigns, reminders, and lead-nurturing sequences.
- **Why useful:** reduces repetitive communication work and provides consistent follow-up.
- **Implementation:** add an EmailMessage/sequence model, provider abstraction, scheduling queue, template system, unsubscribe handling, and explicit send approval.
- **Potential technologies:** Gmail/Outlook APIs, SMTP, Celery/RQ or hosted task queue, DKIM/SPF/DMARC and webhook processing.
- **Business benefit:** faster response and measurable lead nurturing.

## B. AI poster and image generation

- **Capability:** create promotional posters, product advertisements, platform-specific creatives, and combined text/image campaigns.
- **Why useful:** standardizes visual output and reduces design time.
- **Implementation:** add size templates, editable design layers, prompt revision history, image moderation, and background/object storage.
- **Potential technologies:** Cloudflare or other approved image APIs, SVG/Canvas rendering, signed object storage, and a template catalog.
- **Business benefit:** more consistent brand creative and faster campaign preparation.

## C. Social media automation

- **Capability:** calendar planning, scheduling, platform uploads, post publishing, performance tracking, and engagement-aware recommendations.
- **Why useful:** turns the internal Social Planner into an operational marketing system.
- **Implementation:** OAuth provider connections, scheduled jobs, approval gates, publishing adapters, analytics webhooks, and retry/dead-letter handling.
- **Potential technologies:** Meta/LinkedIn/X APIs, task scheduler, encrypted token vault, and content monitoring.
- **Business benefit:** coordinated publishing and measurable campaign outcomes.

## D. Live data upload and analytics

- **Capability:** upload larger live datasets, validate and map columns, refresh data, and generate dynamic charts and KPIs.
- **Why useful:** supports more frequent operational decisions and scales beyond local demo data.
- **Implementation:** streaming upload validation, schema registry, column mapping UI, refresh jobs, version snapshots, warehouse storage, and cache invalidation.
- **Potential technologies:** PostgreSQL, object storage, dbt-style transformations, Apache Spark for large datasets, and BI libraries.
- **Business benefit:** faster insight with reliable refresh and provenance.

## E. Advanced analytics

- **Capability:** conversion forecasting, customer churn, revenue forecasting, campaign ROI, and automated recommendations.
- **Why useful:** moves from reporting to predictive and prescriptive decisions.
- **Implementation:** stable event/transaction data, feature stores, train/holdout pipelines, model-versioning, drift monitoring, and explainability.
- **Potential technologies:** scikit-learn, XGBoost/LightGBM, MLflow, time-series libraries, and warehouse analytics.
- **Business benefit:** proactive lead, customer, and campaign prioritization.

## F. Autonomous AI agents

- **Capability:** research leads, plan campaigns, draft social content, engage customers, analyze business data, and orchestrate approved workflows.
- **Why useful:** reduces tool switching and repetitive coordination.
- **Implementation:** scoped tools, deterministic workflow plans, tool authorization, human approval checkpoints, audit logs, retry policies, and action limits.
- **Potential technologies:** agent orchestration framework, vector search, workflow engine, provider abstraction, and policy enforcement.
- **Business benefit:** higher operational throughput, with transparent review and control.

## G. Additional improvements

- migrate from SQLite to PostgreSQL for concurrent multi-user deployments;
- use Redis for throttling, caching, and background-task coordination;
- add object storage for upload and image assets;
- implement password reset, MFA, account lifecycle, CSRF protections, and deployment threat controls;
- add RBAC/teams/workspaces and complete tenant isolation;
- introduce background import and training workers;
- add audit dashboards, retention policy, deletion requests, and encrypted secrets;
- improve accessibility, keyboard navigation, localization, and cross-browser verification;
- add observability with structured logs, metrics, tracing, and provider-cost dashboards;
- establish API versioning and a formal OpenAPI release process.

# 13. Security, Scalability, and Limitations

## 13.1 Existing security controls

- server-side auth sessions represented by hashed token values;
- HttpOnly, host-only cookies with configurable Secure policy;
- protected API routers with shared `get_current_user`;
- owner-scoped ORM operations for protected resource families;
- Pydantic request validation;
- upload limits and CSV/XLSX parser protections;
- provider credentials kept in environment variables;
- no raw session tokens in auth JSON;
- no automatic social publishing or follow-up sending.

## 13.2 Database safety

The migration helper creates tables and ownership columns and preserves legacy rows rather than guessing account ownership. Legacy unassigned rows are not visible through authenticated owner-scoped APIs. Local storage paths and SQLite persistence require deployment backup and volume planning.

## 13.3 Input and provider handling

Provider calls have timeouts and explicit unavailable/authentication/network/response errors. Marketing claim validation supplements model instructions. Import previews and confirmations use transaction and idempotency behavior in source; this does not by itself establish enterprise-grade recovery.

## 13.4 Scalability

FastAPI and SQLite are suitable for local and limited use. SQLite concurrency, local filesystem image/storage, and process-level state require redesign for horizontal deployment. Background imports, training, image generation, caching, and multiple worker instances need dedicated infrastructure.

## 13.5 Current limitations

- live external-provider success was not verified for this report;
- protected sections could not be screenshot-captured without an authenticated browser;
- no live production deployment or real-browser security acceptance was established;
- legacy ownership mapping requires approval;
- a complete canonical transaction/revenue source is not assumed;
- no external email or social publishing;
- no production object storage or backup automation;
- no final multi-tenant deployment acceptance.

# 14. Project Setup and Execution

## 14.1 Prerequisites

- Windows or another supported development environment;
- Node.js and npm;
- Python 3.11 or a compatible supported Python version;
- FastAPI/Uvicorn dependencies;
- local SQLite support;
- optional Groq API key;
- optional Cloudflare account ID/API token for image generation.

## 14.2 Folder structure

```text
BizzGrowthAI/
  backend/
    app/
      api/routes/
      core/
      database/
      models/
      schemas/
      services/
    storage/
    tests/
  frontend/
    src/app/
    src/test/
  test-data/
  PROJECT_COMPLETION_ROADMAP.md
```

## 14.3 Backend setup

```powershell
cd D:\Projects\BizzGrowthAI\backend
python -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
Copy-Item .env.example .env
python -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

## 14.4 Frontend setup

```powershell
cd D:\Projects\BizzGrowthAI\frontend
npm install
npm run dev
```

The frontend defaults to `http://localhost:8000/api`; development CORS origins are configured for localhost and 127.0.0.1.

## 14.5 Environment placeholders

```env
APP_NAME=BizzGrowth AI API
ENVIRONMENT=development
SESSION_COOKIE_SECURE=false
DATABASE_URL=sqlite:///./bizzgrowth.db
CORS_ORIGINS=http://localhost:3000,http://127.0.0.1:3000
API_PREFIX=/api
GROQ_API_KEY=your_groq_api_key_here
GROQ_MODEL=openai/gpt-oss-20b
GROQ_TIMEOUT_SECONDS=45
CLOUDFLARE_ACCOUNT_ID=your_account_id
CLOUDFLARE_API_TOKEN=your_api_token
CLOUDFLARE_IMAGE_MODEL=@cf/black-forest-labs/flux-1-schnell
```

Never commit real provider tokens or credentials.

## 14.6 API overview

| Area | Example routes |
|---|---|
| Health/Auth | `/api/health`, `/api/auth/register`, `/api/auth/login`, `/api/auth/me`, `/api/auth/logout` |
| Leads | `/api/leads`, `/api/leads/model/train`, `/api/leads/score`, `/api/leads/prioritized` |
| Follow-ups | `/api/follow-ups`, `/api/follow-ups/{id}/draft` |
| Campaigns | `/api/campaigns/generate`, `/api/campaigns/{id}/images` |
| Social | `/api/social-posts`, `/api/social-posts/{id}/images` |
| Assistant | `/api/assistant/generate`, `/api/assistant/conversations` |
| Analytics | `/api/analytics`, `/api/analytics/leads`, `/api/analytics/revenue` |
| Data | `/api/imports/preview`, `/api/imports/{batch_id}/confirm`, `/api/datasets`, `/api/ml/workflows` |

# 15. Testing and Verification Context

The roadmap records extensive backend/frontend automated verification, including focused ownership, authentication, dataset, import, analytics, and UI tests. The report does not replace a live acceptance test. It also does not claim that live Groq or Cloudflare calls succeeded. This report was prepared without a new comprehensive test or database modification.

Useful project commands include:

```powershell
cd D:\Projects\BizzGrowthAI\backend
python -m pytest -q

cd D:\Projects\BizzGrowthAI\frontend
npm run test
npm run lint
npx tsc --noEmit
npm run build
```

# 16. Conclusion

BizzGrowth AI demonstrates an integrated business-growth workflow spanning lead and customer records, follow-ups, campaign drafts, social planning, datasets, analytics, lead scoring, and AI assistance. Its strongest implementation characteristics are dataset-aware context, owner-scoped protected resources, source provenance, and explicit unavailable/insufficient states instead of invented business metrics.

AI improves the workflow by drafting marketing text, preparing lead follow-up communication, generating structured campaigns, and answering bounded questions from persisted business data. It does not replace human approval, and generated campaigns and social posts remain internal drafts. Cloudflare image generation is a separate external capability and should not be described as a completed live workflow without provider verification.

The project has clear value for small businesses and academic demonstration, while the next step toward real deployment is a production database, persistent object/file storage, complete tenant controls, live-provider qualification, external integration approval, and operations/backup planning.

# 17. References

- Next.js documentation: https://nextjs.org/docs
- React documentation: https://react.dev/
- FastAPI documentation: https://fastapi.tiangolo.com/
- SQLAlchemy documentation: https://docs.sqlalchemy.org/
- Pydantic documentation: https://docs.pydantic.dev/
- Groq documentation: https://console.groq.com/docs
- Cloudflare Workers AI documentation: https://developers.cloudflare.com/workers-ai/
- scikit-learn documentation: https://scikit-learn.org/stable/
- SQLite documentation: https://www.sqlite.org/docs.html
- Vitest documentation: https://vitest.dev/
- Testing Library documentation: https://testing-library.com/
- Mermaid documentation: https://mermaid.js.org/

# 18. Glossary

| Term | Meaning |
|---|---|
| Active dataset | The ready dataset version selected as the main business context |
| Dataset version | A numbered snapshot of an imported or seeded dataset |
| Source row | Original parsed row retained with provenance metadata |
| Normalized record | A lead/customer/product/transaction created from a source row |
| Owner scope | Restriction of database operations to an authenticated user's records |
| Insufficient data | The source has no statistically or semantically complete basis for a metric |
| Unavailable | The application has no approved source or formula for a metric |
| Regeneration | Re-generation of saved AI text or an image variant |
| Demo record | Seeded sample record marked to distinguish it from real imported records |

# 19. Abbreviations

| Abbreviation | Full form |
|---|---|
| API | Application Programming Interface |
| ASGI | Asynchronous Server Gateway Interface |
| CRUD | Create, Read, Update, Delete |
| EDA | Exploratory Data Analysis |
| ML | Machine Learning |
| ORM | Object-Relational Mapping |
| Pydantic | Python data-validation library |
| REST | Representational State Transfer |
| SQL | Structured Query Language |
| UUID | Universally Unique Identifier |
| XLSX | Microsoft Excel Open XML Spreadsheet |
| CSV | Comma-Separated Values |

# 20. Project Feature Summary

| Feature | Implemented status | Evidence |
|---|---|---|
| Session registration/login/logout | Implemented | Auth models/routes and frontend session initialization |
| Owner-scoped protected APIs | Implemented | Shared auth dependency and owner columns/scoped queries |
| Leads CRUD and scoring | Implemented | Lead routes and scikit-learn service |
| Customers and customer analytics | Implemented | Customer resources and analytics/intelligence endpoints |
| Follow-up scheduling/drafts | Implemented | Follow-up routes and Groq draft integration |
| Campaign text generation | Implemented | Campaign routes and Groq JSON response validation |
| Campaign image generation | Implemented in source | Cloudflare image service/routes; live success not claimed |
| Social post planning | Implemented | Social post CRUD/planning and image storage |
| Social publishing | Not implemented | The project is internal planning only |
| CSV/XLSX import preview and confirmation | Implemented | Import routes and parser/import services |
| Dataset activation/versioning | Implemented | Dataset/version routes and active context |
| Dataset lineage | Implemented | SourceRow and dataset_version fields |
| Dashboard analytics | Implemented | Analytics service/API and Today frontend integration |
| Revenue/transaction analytics | Partially or unavailable | Transaction model exists, but approved revenue source/formula limitations remain |
| Groq text generation | Implemented/configurable | Groq service and assistant/campaign/follow-up routes |
| Cloudflare image generation | Implemented/configurable | Cloudflare service and campaign/social image routes |
| Email sending | FUTURE SCOPE | Not implemented |
| Social publishing automation | FUTURE SCOPE | Not implemented |
| Autonomous AI agents | FUTURE SCOPE | Not implemented |
