# BizzGrowthAI – AI-Powered Business Intelligence & Growth Optimization Platform

<p align="center">
  <strong>Transforming business data into intelligent, actionable decisions.</strong>
</p>

<p align="center">
  <a href="https://bizz-growth-ai-beta.vercel.app/">Live Application</a> •
  <a href="https://bizzgrowthai-backend.onrender.com/docs">API Documentation</a> •
  <a href="https://github.com/PalakurthiVenkateshGoud/BizzGrowthAI">GitHub Repository</a>
</p>

---

## 1. Overview

**BizzGrowthAI** is an AI-powered business intelligence and growth optimization platform designed to help businesses organize their operations, understand their data, and make informed decisions.

It combines business management tools, data analytics, machine learning workflows, and Large Language Model (LLM) integration in one centralized platform.

The platform supports lead management, customer insights, follow-up tracking, campaign management, data imports, analytics, AI-assisted content generation, and intelligent business assistance.

## 2. Problem Statement

Many small and growing businesses manage leads, customers, campaigns, and follow-ups using disconnected tools and spreadsheets. This makes it difficult to:

- Maintain centralized and organized business data.
- Identify promising leads and prioritize opportunities.
- Understand customer behavior and business performance.
- Track follow-ups and campaign activities.
- Convert raw business data into useful insights.
- Use AI capabilities without switching between multiple tools.

BizzGrowthAI addresses these challenges through a centralized, data-driven business platform with integrated AI and ML capabilities.

## 3. Proposed Solution

BizzGrowthAI provides a unified platform that combines business operations with intelligent analytics.

Its approach includes:

- Centralized management of leads, customers, campaigns, and follow-ups.
- Dataset import, mapping, versioning, and analysis.
- ML-based lead scoring, prediction, and prioritization workflows.
- AI-assisted business content generation.
- LLM-powered conversational assistance.
- Dashboard analytics to support business decisions.

## 4. Key Features

| Module | Description |
|---|---|
| Dashboard | Business overview and key performance indicators. |
| Lead Management | Create, update, search, and manage leads. |
| Lead Intelligence | ML-based lead scoring, prediction, and prioritization workflows. |
| Customer Management | Maintain customer profiles, segments, and lifetime value. |
| Follow-ups | Track scheduled activities and generate AI-assisted follow-up drafts. |
| Campaign Management | Create and manage business campaigns. |
| Social Planner | Plan social media content internally; no automatic publishing. |
| AI Assistant | LLM-powered assistance for business-related tasks. |
| AI Content Generation | Generate marketing content with AI assistance. |
| AI Image Generation | Generate campaign and social content images using Cloudflare Workers AI. |
| Data Import | Import and map supported CSV/XLSX business datasets. |
| Dataset Management | Manage dataset versions, history, restoration, and analysis. |
| Analytics | Analyze leads, customers, campaigns, products, follow-ups, and revenue data. |
| Authentication | Email OTP registration, login, and session-based access control. |

## 5. AI and Machine Learning Components

### Machine Learning

The platform includes lead intelligence workflows for:

- Lead scoring.
- Lead prioritization.
- Conversion prediction.
- Model training and status tracking.

These workflows are intended to help businesses identify and prioritize potential opportunities. Model results should be interpreted in the context of available training data; they are not presented as guaranteed predictions.

### Large Language Model Integration

BizzGrowthAI integrates the Groq API using the `openai/gpt-oss-20b` model for supported AI-assisted text and business workflows.

Applications include:
- Business-related conversational assistance.
- Marketing content generation.
- AI-assisted follow-up drafts.
- Campaign content support.

### AI Image Generation

Cloudflare Workers AI is integrated with the `@cf/black-forest-labs/flux-1-schnell` model for AI-generated visual content.

## 6. Technology Stack

| Category | Technologies |
|---|---|
| Frontend | Next.js, React, TypeScript |
| Backend | Python, FastAPI |
| Database | PostgreSQL, SQLite |
| ORM | SQLAlchemy |
| Data Processing | Pandas, NumPy |
| AI / LLM | Groq API, `openai/gpt-oss-20b` |
| Image Generation | Cloudflare Workers AI, FLUX.1 Schnell |
| Authentication | Password hashing, email OTP, HTTP-only session cookies |
| Testing | Pytest, Vitest, React Testing Library |
| Deployment | Vercel, Render |
| Version Control | Git, GitHub |

## 7. System Architecture

```mermaid
flowchart TD
    A[User] --> B[Next.js Frontend]
    B --> C[FastAPI Backend]
    C --> D[Authentication and Authorization]
    C --> E[Business APIs]
    C --> F[Analytics and ML Workflows]
    C --> G[AI Services]
    E --> H[(PostgreSQL)]
    E --> I[Dataset Management]
    F --> H
    G --> J[Groq LLM API]
    G --> K[Cloudflare Workers AI]
```

The frontend communicates with the FastAPI backend through REST APIs. The backend handles authentication, business operations, data processing, analytics, and external AI integrations.

## 8. Database and Data Management

The platform uses SQLAlchemy for database interaction and supports PostgreSQL for deployment, with SQLite available for local development.

Major data entities include:

- Users and sessions.
- Leads and customers.
- Campaigns and social posts.
- Follow-ups and conversations.
- Products and transactions.
- Datasets and dataset versions.
- Import batches, uploaded files, and source rows.
- Generated campaign and social images.
- ML workflows.

Business records are associated with authenticated user ownership. Dataset versioning supports organized data management and analysis.

## 9. Security

Security measures implemented in the platform include:

- Password hashing using PBKDF2.
- Email OTP-based registration verification.
- Short-lived registration proof through an HTTP-only cookie.
- HTTP-only session cookies.
- Authenticated access to protected business APIs.
- User ownership checks for business records.
- Environment-based configuration for secrets and provider credentials.

Sensitive credentials are not included in the source repository.

## 10. Project Workflow

```mermaid
flowchart TD
    A[User Registration] --> B[Email OTP Verification]
    B --> C[Secure Account Creation]
    C --> D[Login]
    D --> E[Business Dashboard]
    E --> F[Manage Leads and Customers]
    E --> G[Import Business Data]
    E --> H[Manage Campaigns and Follow-ups]
    G --> I[Dataset Analysis]
    F --> J[ML Lead Intelligence]
    H --> K[AI Content Assistance]
    I --> L[Business Insights]
    J --> L
    K --> L
```

## 11. Live Project Links

- **Live Application:** https://bizz-growth-ai-beta.vercel.app/
- **Backend API:** https://bizzgrowthai-backend.onrender.com/
- **Interactive API Documentation:** https://bizzgrowthai-backend.onrender.com/docs
- **GitHub Repository:** https://github.com/PalakurthiVenkateshGoud/BizzGrowthAI

## 12. Local Development Setup

### Prerequisites

- Node.js and npm.
- Python 3.11 or compatible version.
- Git.
- PostgreSQL for a PostgreSQL-based local setup, or SQLite for supported local development.

### Clone the Repository

```bash
git clone https://github.com/PalakurthiVenkateshGoud/BizzGrowthAI.git
cd BizzGrowthAI
```

### Backend Setup

```bash
cd backend
python -m venv .venv
```

Activate the virtual environment:

**Windows:**

```powershell
.venv\Scripts\Activate.ps1
```

Install dependencies:

```bash
pip install -r requirements.txt
```

Configure the backend environment variables using the provided `.env.example` file. Add the required database and AI provider configuration locally.

Start the backend using the project's configured FastAPI application entry point.

### Frontend Setup

Open another terminal:

```bash
cd frontend
npm install
```

Configure the frontend API base URL using the environment variable documented in the frontend configuration:

```env
NEXT_PUBLIC_API_BASE_URL=http://localhost:8000/api
```

Start the frontend:

```bash
npm run dev
```

Open:

```text
http://localhost:3000
```

**Note:** Use the repository's current environment examples and project configuration for exact provider credentials and startup commands. Never commit `.env` files or API keys.

## 13. Testing

The project uses:

- **Pytest** for backend testing.
- **Vitest** for frontend testing.
- **React Testing Library** for UI component and page testing.

Testing covers important areas such as authentication, business operations, dataset handling, and frontend behavior.

## 14. Deployment

The current hosted architecture uses:

| Component | Hosting |
|---|---|
| Frontend | Vercel |
| Backend | Render |
| Database | Render PostgreSQL |
| Source Code | GitHub |

The frontend communicates with the deployed backend using the configured API base URL.

Free-tier hosting may have cold starts, resource limits, and availability constraints.

## 15. Current Limitations

- ML predictions depend on the quality and quantity of available training data.
- AI-generated responses and content may require human review.
- External AI services depend on provider availability and usage limits.
- Free hosting services may experience cold starts and resource restrictions.
- Social media content planning does not automatically publish posts.
- Business insights depend on the completeness and accuracy of imported data.

## 16. Future Enhancements

Potential future improvements include:

- More extensive ML training datasets and model evaluation.
- Advanced customer segmentation and predictive analytics.
- Additional business intelligence visualizations.
- Improved automated reporting.
- More AI-assisted business recommendations.
- Scalable background processing and performance optimization.
- Additional integrations with external business platforms.

These are future possibilities and should not be interpreted as already implemented features.

## 17. Project Documentation

Detailed project reports are available separately:

1. **BizzGrowthAI Project Documentation** – Technical architecture, modules, API reference, database design, security, testing, and implementation details.
2. **BizzGrowthAI Problem Statement and Solution** – Business problem, proposed solution, AI/ML approach, technology choices, limitations, and future scope.

## 18. Author

**Venkatesh Goud Palakurthi**

- GitHub: https://github.com/PalakurthiVenkateshGoud
- LinkedIn: https://linkedin.com/in/venkatesh-goud-palakurthi
- Portfolio: https://palakurthivenkateshgoud.github.io/my-portfolio

---

<p align="center">
  <strong>BizzGrowthAI</strong><br/>
  Intelligent Insights. Smarter Decisions. Sustainable Growth.
</p>
