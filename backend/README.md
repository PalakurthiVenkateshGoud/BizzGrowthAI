# BizzGrowth AI Backend

FastAPI and SQLite backend for BizzGrowth AI, including lead scoring and Groq-powered AI generation. Follow-up drafts are saved for review and are never sent automatically.

## Setup

From the workspace root:

```powershell
cd backend
python -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
Copy-Item .env.example .env
python -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

## Environment

The backend loads optional values from `backend/.env` regardless of the process working directory. A template with placeholder values is provided in `backend/.env.example`.

Groq is optional for the rest of the API. To enable follow-up drafts, content generation, and campaign generation, create a Groq API key and set these values in `backend/.env`:

```env
GROQ_API_KEY=your_groq_api_key_here
GROQ_MODEL=openai/gpt-oss-20b
GROQ_TIMEOUT_SECONDS=45
```

`GROQ_MODEL` defaults to `openai/gpt-oss-20b`; `GROQ_TIMEOUT_SECONDS` defaults to 45. Keep the real API key only in the ignored `backend/.env` file or in the process environment, never in source control. The backend uses Groq's OpenAI-compatible Chat Completions API with bearer authentication. Campaign generation requests JSON mode and validates the returned structure and business claims before saving an unapproved draft. Timeouts, connection failures, authentication failures, and invalid responses are returned as explicit API errors rather than demo content.

Browser sessions use a host-only, HttpOnly, `SameSite=None; Secure` cookie for cross-origin deployments, with path `/` and a 24-hour lifetime; no cookie domain is set and the raw session token is never returned in JSON. `SESSION_COOKIE_SECURE` defaults to enabled outside development/test, and startup rejects an insecure cookie setting in those environments. The frontend's local API default is `http://localhost:8000/api`. The two trusted Vercel origins (`https://bizz-growth-ai-beta.vercel.app` and `https://bizz-growth-83oiwt10e-bizz-growth-ai.vercel.app`) are included by default; `CORS_ORIGINS` adds any additional exact trusted origins. Wildcard origins are rejected when credentialed CORS is enabled. Authentication responses and `/auth/me` use `Cache-Control: no-store`.

Registration first stores a temporary record and sends a six-digit email code through Brevo. The code expires after five minutes, can be resent after a 60-second cooldown, and is limited to five verification attempts and five resends. A user and session are created only after the code is verified. Configure `BREVO_API_KEY`, a Brevo-verified `EMAIL_FROM`, `EMAIL_FROM_NAME`, and a long random `OTP_HASH_SECRET` in the backend environment. Keep these values out of the frontend. After verification, owner-scoped demo seeding runs in a separate database session; a seed failure does not invalidate the new account or session.

Database schema setup, shared and per-user demo seeding, and lead-model training run in a worker after the server starts so migrations and large demo imports do not prevent Uvicorn from opening its port. The health endpoint remains available for platform probes; other API requests return `503` with `Retry-After` until schema setup finishes. Demo seeding and model training continue in the background after the API becomes available. Schema failures are logged and remain visible as `503` responses. The worker rolls back on failure and always closes its database session. The seed-status endpoint requires authentication and reports only the signed-in user's demo records. The unauthenticated HTTP seed mutation route is not exposed.

Generated campaign image files are stored locally under `backend/storage/campaign-images` by default; `CAMPAIGN_IMAGE_STORAGE_DIR` can point to another writable directory. Social Planner poster files are stored separately under `backend/storage/social-post-images` by default; `SOCIAL_POST_IMAGE_STORAGE_DIR` can point to another writable directory. The `campaign_images` and `social_post_images` database tables store metadata and relative storage keys only, not image bytes. The local directories are excluded from source control. Ensure configured directories are on persistent disk: containers or hosting platforms with ephemeral filesystems can lose generated images on restart or redeployment. No paid storage service is configured or required.

The Follow-ups screen checks Groq credentials and model availability. `GET /api/follow-ups/groq/status` is the current status endpoint; the legacy `/api/follow-ups/ollama/status` route remains available and returns the same Groq status fields for compatibility. The legacy `primary_model`, `fallback_model`, `primary_available`, and `fallback_available` response fields remain present; there is no configured fallback model. Successful assistant responses keep reporting the model in their existing `model` field. Follow-up and campaign responses include `X-Groq-Model` and retain `X-Ollama-Model` as a compatibility header.

## API

- Interactive documentation: http://127.0.0.1:8000/docs
- OpenAPI schema: http://127.0.0.1:8000/openapi.json
- Health check: http://127.0.0.1:8000/api/health
- Seed status: http://127.0.0.1:8000/api/seed/status

Available resource routes:

- `/api/leads`
- `/api/customers`
- `/api/products`
- `/api/campaigns` — campaign CRUD and saved draft history.
- `/api/follow-ups`
- `/api/assistant`
- `/api/conversations`
- `/api/settings`

Lead scoring endpoints:

- `GET /api/leads/model/status` — current readiness and evaluation details.
- `POST /api/leads/model/train` — train and evaluate using Converted/Lost lead outcomes.
- `POST /api/leads/score` — score all open leads using the trained model.
- `POST /api/leads/{id}/score` — score one lead.
- `GET /api/leads/prioritized` — open leads ordered by conversion probability.
- `GET /api/follow-ups` — list persisted reminders, with optional `status`, `due_after`, `due_before`, `demo`, `limit`, and `offset` filters. Pending reminders past their due time are persisted as overdue.
- `POST /api/follow-ups` — create a reminder linked to an existing lead or customer.
- `GET`, `PATCH`, and `DELETE /api/follow-ups/{id}` — read, update, and delete a reminder.
- `GET /api/follow-ups/groq/status` — check Groq credentials and configured-model availability; the legacy `/api/follow-ups/ollama/status` path is also supported.
- `POST /api/follow-ups/{id}/draft` — generate and save a personalized draft using the linked lead's name, source, status, engagement score, and classification. Draft generation is available for lead-linked reminders; it does not send messages.
- `GET /api/assistant/conversations` — list saved content-assistant conversations.
- `GET /api/assistant/conversations/{conversation_id}` — retrieve messages in chronological order.
- `POST /api/assistant/generate` — generate one of the supported marketing-content types with the configured Groq model. Inputs include the task, platform, tone, business type, product, verified product details, target audience, and objective. User prompts are saved even when generation fails; an `X-Conversation-ID` response header identifies that thread for retry.
- `POST /api/assistant/conversations/{conversation_id}/regenerate` — regenerate from the latest saved user prompt and its original content settings.
- `POST /api/social-posts` and `GET /api/social-posts` — create or list social planner posts; listing supports `platform`, `status`, `start_date`, and `end_date` filters.
- `GET`, `PUT`, and `DELETE /api/social-posts/{post_id}` — retrieve, update, and delete a post. Deleting a post also removes associated poster files and metadata.
- `POST /api/social-posts/{post_id}/images` — generate a Cloudflare Workers AI poster using the configured image model and the saved post caption/platform, with an optional `topic`. Generated variants are stored as unselected candidates; generation does not publish the post.
- `GET /api/social-posts/{post_id}/images` and `GET /api/social-posts/{post_id}/images/{image_id}` — list poster metadata and preview an image.
- `POST /api/social-posts/{post_id}/images/{image_id}/select` — select a saved poster for its post, replacing the prior selection without deleting other variants.
- `DELETE /api/social-posts/{post_id}/images/{image_id}` — delete one poster and its metadata.
- `POST /api/campaigns/generate` — create a Groq-generated campaign draft from its name, business/product/service, objective, audience, occasion, platform, budget, and preferred tone. The response includes headlines, marketing copy, calls to action, hashtags, an audience suggestion, strategy, and the model used. Original generation inputs are retained with the campaign.
- `POST /api/campaigns/{id}/regenerate` — regenerate an existing unapproved draft from its saved inputs. Campaigns remain `draft` and unapproved; generation never publishes, schedules, or sends them.
- `POST /api/campaigns/{campaign_id}/images` — generate a Cloudflare Workers AI campaign image from the saved campaign brief. Repeated identical prompts reuse the existing image; send a different creative direction or use the regenerate endpoint for another variant.
- `GET /api/campaigns/{campaign_id}/images` — list image metadata for the campaign.
- `GET /api/campaigns/{campaign_id}/images/{image_id}` and `GET /api/campaigns/{campaign_id}/images/{image_id}/download` — preview or download a campaign image.
- `POST /api/campaigns/{campaign_id}/images/{image_id}/regenerate` — create a new image variant while preserving existing images.
- `DELETE /api/campaigns/{campaign_id}/images/{image_id}` — delete one image and its metadata.

Business, dataset/import, image, analytics, AI, and ML APIs require a valid session and are scoped to the authenticated user. Legacy rows without a verified owner remain unassigned and are not visible through authenticated APIs; they require an approved ownership mapping before backfill.

Import preview accepts CSV or XLSX request bodies up to 10 MB and enforces the limit while streaming. XLSX parsing rejects workbooks with multiple worksheets rather than silently importing only one; it also rejects formulas, macros, external links, XML entity declarations, encrypted/unsupported ZIP packages, unsafe package paths, duplicate entries, and oversized packages. Original upload bytes are not retained; owner-scoped metadata, validated source rows, and imported business records are persisted.

The content assistant supports social captions, promotional content, product descriptions, marketing emails, seasonal content, business announcements, and hashtag/content ideas. Generated content must be reviewed before use. The backend rejects output containing unsupported currency/amount, discount, stock/availability, or business-policy claims based on the verified details supplied. This rule-based check supplements the model instructions and cannot guarantee that every factual implication is correct.

The Scikit-learn pipeline uses the recorded lead source and 0–100 engagement score as features. Converted and Lost are the only training labels. Scores are predicted conversion probabilities converted to 0–100; Hot is at least 70%, Warm at least 40%, otherwise Cold. Training requires at least eight labeled examples with at least four in each outcome, and reports holdout accuracy, precision, recall, ROC-AUC and confusion matrix. Protected model state is isolated per authenticated owner and dataset version; startup's unassigned demo records are not visible to authenticated users or used as their training fallback.

The frontend reads the backend base URL from `NEXT_PUBLIC_API_BASE_URL`, defaulting to `http://localhost:8000/api`.

## Demo data

Seed records are marked with `is_demo: true` and include prefix-safe demo names. Real records default to `is_demo: false`. Re-running the seed only creates missing demo records.

## Tests

```powershell
cd backend
python -m pytest -q
```

