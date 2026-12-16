"use client";

import { useCallback, useEffect, useMemo, useRef, useState, useSyncExternalStore, type DragEvent } from "react";
import NextImage from "next/image";
import type { LucideIcon } from "lucide-react";
import {
  ArrowRight,
  BarChart3,
  Bell,
  Bot,
  BriefcaseBusiness,
  CalendarClock,
  CalendarDays,
  Check,
  CheckCircle2,
  ChevronRight,
  CircleAlert,
  Clock3,
  Copy,
  Database,
  Download,
  Eye,
  EyeOff,
  Filter,
  History,
  ImagePlus,
  LayoutDashboard,
  LockKeyhole,
  Mail,
  LogOut,
  Megaphone,
  Moon,
  MoreHorizontal,
  Plus,
  Pencil,
  Search,
  Send,
  RefreshCw,
  Sparkles,
  Sun,
  Target,
  TrendingUp,
  Trash2,
  Upload,
  UserRound,
  Users,
  WandSparkles,
  X,
  Zap,
} from "lucide-react";

type NavName = "Today" | "Leads" | "Follow-ups" | "Customers" | "Campaigns" | "Social Planner" | "Assistant" | "Data";
type LeadStatus = "New" | "Contacted" | "Interested" | "Converted" | "Lost";
type Theme = "light" | "dark";

const THEME_STORAGE_KEY = "bizzgrowth-theme";
const THEME_CHANGE_EVENT = "bizzgrowth-theme-change";

function getThemeSnapshot(): Theme {
  if (typeof window === "undefined") return "light";
  const saved = window.localStorage.getItem(THEME_STORAGE_KEY);
  if (saved === "dark" || saved === "light") return saved;
  return window.matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light";
}

function getServerThemeSnapshot(): Theme {
  return "light";
}

function subscribeToTheme(onChange: () => void) {
  window.addEventListener("storage", onChange);
  window.addEventListener(THEME_CHANGE_EVENT, onChange);
  return () => {
    window.removeEventListener("storage", onChange);
    window.removeEventListener(THEME_CHANGE_EVENT, onChange);
  };
}

function saveTheme(theme: Theme) {
  window.localStorage.setItem(THEME_STORAGE_KEY, theme);
  document.documentElement.dataset.theme = theme;
  window.dispatchEvent(new Event(THEME_CHANGE_EVENT));
}

type Lead = {
  id: number;
  name: string;
  email: string;
  source: string;
  score: number;
  engagementScore: number;
  status: LeadStatus;
  classification: "Hot" | "Warm" | "Cold";
  conversionProbability: number | null;
  isDemo: boolean;
};

type ApiLead = {
  id: number;
  name: string;
  email: string;
  source: string;
  score: number;
  engagement_score: number;
  status: string;
  classification: "Hot" | "Warm" | "Cold";
  conversion_probability: number | null;
  is_demo: boolean;
  is_training_sample: boolean;
};

type FollowUpStatus = "pending" | "completed" | "overdue" | "cancelled";
type FollowUpChannel = "email" | "whatsapp" | "phone" | "in_person";
type FollowUpPriority = "low" | "medium" | "normal" | "high" | "urgent";

type ApiFollowUp = {
  id: number;
  lead_id: number | null;
  customer_id: number | null;
  due_at: string;
  status: FollowUpStatus;
  priority: FollowUpPriority;
  channel: FollowUpChannel;
  message: string | null;
  ai_generated: boolean;
  is_demo: boolean;
};
type FollowUpCustomer = {
  id: number;
  name: string;
  email: string;
  is_demo: boolean;
};

type SocialPostStatus = "draft" | "planned";
type ApiSocialPost = {
  id: number;
  platform: string;
  caption: string;
  planned_at: string | null;
  status: SocialPostStatus;
  created_at: string;
  updated_at: string;
};
type ApiSocialPostImage = {
  id: number;
  social_post_id: number;
  mime_type: string;
  file_size_bytes: number;
  width: number | null;
  height: number | null;
  provider: string;
  model: string;
  is_selected: boolean;
  created_at: string;
};

type AIProviderStatus = {
  provider: string;
  available: boolean;
  model: string;
  message: string;
};

type AnalyticsScope = {
  status: "ready" | "empty" | "insufficient_data";
  total: number;
};
type AnalyticsDistributionItem = {
  value: string;
  count: number;
};
type AnalyticsSnapshot = {
  timezone: string;
  date_inclusivity: "[start_date, end_date)";
  filters: Record<string, unknown>;
  leads: {
    scope: AnalyticsScope;
    status_distribution: AnalyticsDistributionItem[];
    source_distribution: AnalyticsDistributionItem[];
    conversion_outcome: {
      converted: number;
      lost: number;
      denominator: number;
      conversion_rate_percent: number | null;
      status: "ready" | "insufficient_data";
    };
  };
  customers: {
    scope: AnalyticsScope;
    segment_distribution: AnalyticsDistributionItem[];
  };
  all_time_customers: AnalyticsScope;
  products: unknown;
  revenue: {
    scope: AnalyticsScope;
    currency: string | null;
    gross_sales: number | null;
    refunds: number | null;
    net_sales: number | null;
    currency_breakdown: Array<{
      currency: string;
      gross_sales: number;
      refunds: number;
      net_sales: number;
      transaction_count: number;
    }>;
  };
  campaigns: {
    scope: AnalyticsScope;
  };
  follow_ups: {
    scope: AnalyticsScope;
    status_distribution: AnalyticsDistributionItem[];
    priority_items?: Array<{
      id: number;
      lead_id: number | null;
      customer_id: number | null;
      due_at: string;
      status: FollowUpStatus;
      priority: FollowUpPriority;
      channel: FollowUpChannel;
      contact_name: string;
      contact_email: string | null;
    }>;
  };
  unavailable: {
    status: "unavailable";
    reason: string;
    metrics: string[];
  };
};

type CustomerIntelligence = {
  timezone: string;
  date_inclusivity: "[start_date, end_date)";
  customer: {
    scope: AnalyticsScope;
    segment_distribution: AnalyticsDistributionItem[];
    stored_sentiment_distribution: AnalyticsDistributionItem[];
    stored_lifetime_value: {
      status: "stored_value" | "insufficient_data";
      value: number | null;
      currency: "unavailable";
      caveat: string;
    };
  };
  availability: Record<string, {
    status: "available" | "insufficient_data" | "unavailable";
    caveat?: string;
    reason?: string;
    source?: string[];
  }>;
};

type CustomerRecommendation = {
  status: "insufficient_data" | "generated";
  recommendation: string | null;
  model: string | null;
  limitations: string[];
};

type CampaignPlatform =
  | "Instagram"
  | "Facebook"
  | "LinkedIn"
  | "WhatsApp"
  | "Email"
  | "Website"
  | "X"
  | "TikTok"
  | "Other";
type CampaignTone =
  | "Professional"
  | "Friendly"
  | "Persuasive"
  | "Playful"
  | "Empathetic"
  | "Authoritative";
type CampaignBrief = {
  campaign_name: string;
  business_or_product: string;
  objective: string;
  target_audience: string;
  occasion: string;
  platform: CampaignPlatform;
  budget: number;
  tone: CampaignTone;
  audience_customer_ids?: number[];
  audience_lead_ids?: number[];
  dataset_version_id?: number;
};
type CampaignPerformanceMetrics = {
  reach: number;
  clicks: number;
  conversions: number;
};
type CampaignGenerationMetadata = CampaignBrief & {
  performance_metrics?: CampaignPerformanceMetrics;
};
type CampaignFormState = Omit<
  CampaignBrief,
  "budget" | "audience_customer_ids" | "audience_lead_ids"
> & {
  budget: string;
  audience_customer_ids: number[];
  audience_lead_ids: number[];
};
type CampaignCreative = {
  headlines: string[];
  marketing_copy: string;
  calls_to_action: string[];
  hashtags: string[];
  target_audience_suggestion: string;
  strategy: string;
};
type ApiCampaign = {
  id: number;
  name: string;
  objective: string;
  platform: CampaignPlatform;
  status: "draft" | "scheduled" | "active" | "paused" | "completed";
  budget: number;
  content: string | null;
  approved: boolean;
  is_demo: boolean;
  generation_metadata: CampaignGenerationMetadata | null;
  performance_metrics: CampaignPerformanceMetrics | null;
  created_at: string;
  updated_at: string;
};
type CampaignGenerationResponse = {
  campaign: ApiCampaign;
  generated_content: CampaignCreative;
  model: string;
};
type CampaignImage = {
  id: number;
  campaign_id: number;
  mime_type: string;
  file_size_bytes: number;
  width: number | null;
  height: number | null;
  provider: string;
  model: string;
  created_at: string;
};

type ContentTask =
  | "data_question"
  | "social_caption"
  | "promotional_content"
  | "product_description"
  | "marketing_email"
  | "seasonal_content"
  | "business_announcement"
  | "hashtags_ideas";
type ContentPlatform = "Instagram" | "Facebook" | "LinkedIn" | "X" | "WhatsApp" | "TikTok" | "Email" | "Website" | "Other";
type ContentTone = "Professional" | "Friendly" | "Persuasive" | "Playful" | "Empathetic" | "Authoritative";

type ContentMetadata = {
  task: ContentTask;
  platform: ContentPlatform;
  tone: ContentTone;
  dataset_version_id?: number;
  business_type?: string;
  product?: string;
  product_details?: string;
  target_audience?: string;
  objective?: string;
};

type AssistantMessageRecord = {
  id: number;
  conversation_id: string;
  title: string;
  role: "user" | "assistant";
  content: string;
  generation_metadata: ContentMetadata | null;
  is_ai_generated: boolean;
  created_at: string;
};

type AssistantThread = {
  conversation_id: string;
  title: string;
  created_at: string;
  updated_at: string;
  message_count: number;
  last_message: string;
};
type AssistantThreadPage = {
  items: AssistantThread[];
  limit: number;
  offset: number;
  has_more: boolean;
};

const ASSISTANT_THREAD_PAGE_SIZE = 20;

type GeneratedContentResponse = {
  conversation_id: string;
  title: string;
  user_message: AssistantMessageRecord;
  assistant_message: AssistantMessageRecord;
  model: string;
};

type ModelStatus = {
  status: string;
  model_ready: boolean;
  message?: string;
  training_source?: string;
  sample_counts?: { converted: number; lost: number; total: number };
  evaluation?: { accuracy: number; precision: number; recall: number; roc_auc: number; evaluation_samples: number };
};

const DEFAULT_API_BASE = process.env.NODE_ENV === "production"
  ? "https://bizzgrowthai-backend.onrender.com/api"
  : "http://localhost:8000/api";
const API_BASE = (
  process.env.NEXT_PUBLIC_API_BASE_URL?.trim() || DEFAULT_API_BASE
).replace(/\/+$/, "");
const SESSION_EXPIRED_EVENT = "bizzgrowth-session-expired";
const SESSION_VERIFICATION_TIMEOUT_MS = 15_000;

type AuthenticatedUser = {
  id: number;
  email: string;
  display_name: string;
  is_active: boolean;
};

class ApiRequestError extends Error {
  constructor(
    message: string,
    readonly status: number,
    readonly conversationId?: string,
  ) {
    super(message);
    this.name = "ApiRequestError";
  }
}

async function apiRequest<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`${API_BASE}${path}`, {
    ...init,
    credentials: "include",
    headers: {
      ...(init?.body ? { "Content-Type": "application/json" } : {}),
      ...init?.headers,
    },
  });
  if (response.status === 401 && !path.startsWith("/auth/")) {
    window.dispatchEvent(new Event(SESSION_EXPIRED_EVENT));
  }
  const body: unknown = response.status === 204
    ? undefined
    : await response.json().catch(() => undefined);
  if (!response.ok) {
    const detail = typeof body === "object" && body !== null && "detail" in body
      ? body.detail
      : `Request failed (${response.status})`;
    const message = Array.isArray(detail)
      ? detail.map((item) => typeof item === "object" && item !== null && "msg" in item ? String(item.msg) : "Invalid input").join(", ")
      : String(detail);
    throw new ApiRequestError(
      message,
      response.status,
      response.headers.get("X-Conversation-ID") ?? undefined,
    );
  }
  return body as T;
}

async function apiBinaryRequest(path: string): Promise<Blob> {
  const response = await fetch(`${API_BASE}${path}`, { credentials: "include" });
  if (response.status === 401) {
    window.dispatchEvent(new Event(SESSION_EXPIRED_EVENT));
  }
  if (!response.ok) {
    let detail = `Request failed (${response.status})`;
    try {
      const body: unknown = await response.json();
      if (typeof body === "object" && body !== null && "detail" in body) {
        detail = String(body.detail);
      }
    } catch {
      // Keep the status-based message for non-JSON error responses.
    }
    throw new ApiRequestError(detail, response.status);
  }
  return response.blob();
}

function campaignImageErrorMessage(error: unknown, fallback: string): string {
  if (!(error instanceof ApiRequestError)) {
    return error instanceof TypeError
      ? "Could not connect to the image service. Check your connection and try again."
      : fallback;
  }

  const detail = error.message.toLowerCase();
  if (error.status === 429) {
    return detail.includes("free") || detail.includes("daily")
      ? "The free daily image allowance is exhausted. Please try again later."
      : "Image generation is being rate limited. Please wait and try again.";
  }
  if ((error.status === 502 && detail.includes("authentication")) || error.status === 401 || error.status === 403) {
    return "The image provider could not authenticate. Ask an administrator to check the server configuration.";
  }
  if (error.status === 503) {
    return "Image generation is not configured or is temporarily unavailable. Please try again later.";
  }
  if (error.status === 504) {
    return "Image generation timed out. Please try again.";
  }
  if (error.status === 404) {
    return "The selected campaign or image could not be found. Refresh the campaign list and try again.";
  }
  if (error.status === 422) {
    return "The image request is invalid. Shorten the creative direction and try again.";
  }
  return fallback;
}

function mapApiLead(lead: ApiLead): Lead {
  const statuses: Record<string, LeadStatus> = {
    new: "New",
    contacted: "Contacted",
    interested: "Interested",
    converted: "Converted",
    lost: "Lost",
  };
  return {
    id: lead.id,
    name: lead.name,
    email: lead.email,
    source: lead.source,
    score: lead.score,
    engagementScore: lead.engagement_score,
    status: statuses[lead.status] ?? "New",
    classification: lead.classification,
    conversionProbability: lead.conversion_probability,
    isDemo: lead.is_demo,
  };
}

const navigation: { name: NavName; icon: LucideIcon }[] = [
  { name: "Today", icon: LayoutDashboard },
  { name: "Leads", icon: Users },
  { name: "Follow-ups", icon: CalendarClock },
  { name: "Customers", icon: UserRound },
  { name: "Campaigns", icon: Megaphone },
  { name: "Social Planner", icon: CalendarDays },
  { name: "Assistant", icon: Bot },
  { name: "Data", icon: Database },
];

function Brand({ compact = false }: { compact?: boolean }) {
  return (
    <div className="brand">
      <div className="brand-mark" aria-label="BizzGrowth AI logo">
        <TrendingUp size={18} strokeWidth={2.5} />
        <span />
      </div>
      {!compact && (
        <div className="brand-copy">
          <strong>Bizz<span>Growth</span></strong>
          <small>AI</small>
        </div>
      )}
    </div>
  );
}

export default function Home() {
  const [active, setActive] = useState<NavName>("Today");
  const theme = useSyncExternalStore(subscribeToTheme, getThemeSnapshot, getServerThemeSnapshot);
  const [authStatus, setAuthStatus] = useState<
    "loading" | "authenticated" | "unauthenticated" | "error"
  >("loading");
  const [authError, setAuthError] = useState("");
  const [currentUser, setCurrentUser] = useState<AuthenticatedUser | null>(null);
  const [leads, setLeads] = useState<Lead[]>([]);
  const [prioritizedLeads, setPrioritizedLeads] = useState<Lead[]>([]);
  const [leadsLoading, setLeadsLoading] = useState(true);
  const [leadError, setLeadError] = useState("");
  const [modelStatus, setModelStatus] = useState<ModelStatus | null>(null);
  const [trainingModel, setTrainingModel] = useState(false);
  const [dashboardRefreshKey, setDashboardRefreshKey] = useState(0);
  const [activeDatasetVersionId, setActiveDatasetVersionId] = useState<number | null>(null);
  const [editingLead, setEditingLead] = useState<Lead | null>(null);
  const [search, setSearch] = useState("");
  const [sourceFilter, setSourceFilter] = useState("All sources");
  const [toast, setToast] = useState("");

  const requestSession = useCallback(
    () => apiRequest<AuthenticatedUser>("/auth/me", {
      signal: AbortSignal.timeout(SESSION_VERIFICATION_TIMEOUT_MS),
    }),
    [],
  );
  const acceptSession = useCallback((user: AuthenticatedUser) => {
    setCurrentUser(user);
    setAuthStatus("authenticated");
  }, []);
  const rejectSession = useCallback((error: unknown) => {
    setCurrentUser(null);
    if (error instanceof ApiRequestError && error.status === 401) {
      setAuthStatus("unauthenticated");
    } else {
      let message = "Could not verify the session.";
      const errorName = typeof error === "object" && error !== null && "name" in error
        && typeof error.name === "string"
        ? error.name
        : error instanceof Error
          ? error.name
          : "";
      if (error instanceof TypeError) {
        message = "We couldn’t connect to BizzGrowthAI. Check your connection and retry.";
      } else if (["TimeoutError", "AbortError"].includes(errorName)) {
        message = "Session verification timed out. Check your connection and retry.";
      } else if (error instanceof Error) {
        message = error.message;
      } else if (
        typeof error === "object"
        && error !== null
        && "message" in error
        && typeof error.message === "string"
      ) {
        message = error.message;
      }
      setAuthError(message);
      setAuthStatus("error");
    }
  }, []);
  const loadSession = useCallback(async () => {
    try {
      acceptSession(await requestSession());
    } catch (error) {
      rejectSession(error);
    }
  }, [acceptSession, rejectSession, requestSession]);

  const verifySession = useCallback(async () => {
    setAuthStatus("loading");
    setAuthError("");
    await loadSession();
  }, [loadSession]);

  useEffect(() => {
    void requestSession().then(acceptSession, rejectSession);
  }, [acceptSession, rejectSession, requestSession]);

  useEffect(() => {
    const handleSessionExpired = () => {
      setCurrentUser(null);
      setAuthStatus("unauthenticated");
    };
    window.addEventListener(SESSION_EXPIRED_EVENT, handleSessionExpired);
    return () => window.removeEventListener(SESSION_EXPIRED_EVENT, handleSessionExpired);
  }, []);

  const refreshLeadData = useCallback(async () => {
    const datasetQuery = activeDatasetVersionId
      ? `?dataset_version_id=${activeDatasetVersionId}`
      : "";
    try {
      const [records, priorities, model] = await Promise.all([
        apiRequest<ApiLead[]>(`/leads${datasetQuery}`),
        apiRequest<ApiLead[]>(`/leads/prioritized?limit=5${datasetQuery ? `&dataset_version_id=${activeDatasetVersionId}` : ""}`),
        apiRequest<ModelStatus>("/leads/model/status"),
      ]);
      setLeads(records.map(mapApiLead));
      setPrioritizedLeads(
        priorities
          .map(mapApiLead)
          .filter((lead) => !lead.isDemo),
      );
      setModelStatus(model);
      setLeadError("");
      setLeadsLoading(false);
    } catch (error) {
      setLeadError(error instanceof Error ? error.message : "Could not load leads from the backend");
      setLeadsLoading(false);
    }
  }, [activeDatasetVersionId]);

  useEffect(() => {
    if (authStatus !== "authenticated") return;
    const timer = window.setTimeout(() => void refreshLeadData(), 0);
    return () => window.clearTimeout(timer);
  }, [authStatus, refreshLeadData]);

  useEffect(() => {
    if (authStatus !== "authenticated") return;
    let cancelled = false;
    void apiRequest<Array<{ id: number; is_active: boolean }>>("/datasets")
      .then(async (datasets) => {
        const activeDataset = datasets.find((dataset) => dataset.is_active);
        if (!activeDataset) {
          if (!cancelled) setActiveDatasetVersionId(null);
          return;
        }
        const detail = await apiRequest<{
          versions: Array<{ id: number; status: string; is_active: boolean }>;
        }>(`/datasets/${activeDataset.id}`);
        const activeVersion = detail.versions.find((version) => (
          version.is_active && version.status === "ready"
        ));
        if (!cancelled) setActiveDatasetVersionId(activeVersion?.id ?? null);
      })
      .catch(() => {
        if (!cancelled) setActiveDatasetVersionId(null);
      });
    return () => {
      cancelled = true;
    };
  }, [authStatus]);

  useEffect(() => {
    if (!toast) return;
    const timer = window.setTimeout(() => setToast(""), 2600);
    return () => window.clearTimeout(timer);
  }, [toast]);

  function showToast(text: string) {
    setToast(text);
  }

  function toggleTheme() {
    saveTheme(theme === "light" ? "dark" : "light");
  }

  async function addLead(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const formElement = event.currentTarget;
    const form = new FormData(formElement);
    const name = String(form.get("name") || "").trim();
    const email = String(form.get("email") || "").trim();
    const source = String(form.get("source") || "Website");
    const engagementScore = Number(form.get("engagement_score"));
    if (!name || !email || !Number.isInteger(engagementScore) || engagementScore < 0 || engagementScore > 100) {
      showToast("Enter a name, valid email and engagement score from 0 to 100");
      return;
    }
    try {
      const created = await apiRequest<ApiLead>("/leads", {
        method: "POST",
        body: JSON.stringify({ name, email, source, engagement_score: engagementScore }),
      });
      setLeads((current) => [mapApiLead(created), ...current]);
      formElement.reset();
      showToast("Lead added to New");
      void refreshLeadData();
    } catch (error) {
      showToast(error instanceof Error ? error.message : "Could not add lead");
    }
  }

  async function handleDrop(event: DragEvent<HTMLDivElement>, status: LeadStatus) {
    event.preventDefault();
    const id = Number(event.dataTransfer.getData("lead-id"));
    try {
      const updated = await apiRequest<ApiLead>(`/leads/${id}`, {
        method: "PATCH",
        body: JSON.stringify({ status: status.toLowerCase() }),
      });
      setLeads((current) => current.map((lead) => lead.id === id ? mapApiLead(updated) : lead));
      void refreshLeadData();
      showToast(`Lead moved to ${status}`);
    } catch (error) {
      showToast(error instanceof Error ? error.message : "Could not update lead");
    }
  }

  async function trainLeadModel(datasetVersionId?: number): Promise<boolean> {
    setTrainingModel(true);
    try {
      const query = datasetVersionId ? `?dataset_version_id=${datasetVersionId}` : "";
      const result = await apiRequest<ModelStatus>(`/ml/workflows/leads/train${query}`, { method: "POST" });
      setModelStatus(result);
      if (result.model_ready) {
        await refreshLeadData();
        showToast("Lead scoring model trained and evaluated");
        return true;
      } else {
        showToast(result.message || "More converted/lost examples are needed");
        return false;
      }
    } catch (error) {
      showToast(error instanceof Error ? error.message : "Could not train model");
      return false;
    } finally {
      setTrainingModel(false);
    }
  }

  async function scoreAllLeads() {
    try {
      const result = await apiRequest<{ scored: number }>("/leads/score", { method: "POST" });
      await refreshLeadData();
      showToast(`${result.scored} leads scored`);
    } catch (error) {
      showToast(error instanceof Error ? error.message : "Could not score leads");
    }
  }

  async function updateLead(event: React.FormEvent<HTMLFormElement>, leadId: number) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const name = String(form.get("name") || "").trim();
    const email = String(form.get("email") || "").trim();
    const source = String(form.get("source") || "").trim();
    const engagementScore = Number(form.get("engagement_score"));
    if (!name || !email || !source || !Number.isInteger(engagementScore) || engagementScore < 0 || engagementScore > 100) {
      showToast("Check the lead details and engagement score");
      return;
    }
    try {
      const updated = await apiRequest<ApiLead>(`/leads/${leadId}`, {
        method: "PATCH",
        body: JSON.stringify({ name, email, source, engagement_score: engagementScore }),
      });
      setLeads((current) => current.map((lead) => lead.id === leadId ? mapApiLead(updated) : lead));
      setEditingLead(null);
      void refreshLeadData();
      showToast("Lead updated");
    } catch (error) {
      showToast(error instanceof Error ? error.message : "Could not update lead");
    }
  }

  async function deleteLead(leadId: number) {
    const lead = leads.find((item) => item.id === leadId);
    if (!lead || !window.confirm(`Delete ${lead.name}?`)) return;
    try {
      await apiRequest<void>(`/leads/${leadId}`, { method: "DELETE" });
      setLeads((current) => current.filter((item) => item.id !== leadId));
      void refreshLeadData();
      showToast("Lead deleted");
    } catch (error) {
      showToast(error instanceof Error ? error.message : "Could not delete lead");
    }
  }

  if (authStatus === "loading") {
    return <main className="login-page" role="status">Verifying your session…</main>;
  }
  if (authStatus === "error") {
    return (
      <main className="login-page">
        <div className="login-card">
          <Brand />
          <div className="login-heading">
            <h1>Session unavailable</h1>
            <p>{authError}</p>
          </div>
          <button className="primary-button" onClick={() => void verifySession()}>
            Retry
          </button>
        </div>
      </main>
    );
  }
  if (authStatus === "unauthenticated" || !currentUser) {
    return (
      <LoginScreen
        onLogin={(user) => {
          setCurrentUser(user);
          setAuthStatus("authenticated");
        }}
        theme={theme}
        onTheme={toggleTheme}
      />
    );
  }

  return (
    <div className="app-shell">
      <aside className="sidebar">
        <Brand />
        <nav className="desktop-nav" aria-label="Primary navigation">
          {navigation.map((item) => (
            <button
              key={item.name}
              className={`nav-item ${active === item.name ? "active" : ""}`}
              onClick={() => setActive(item.name)}
            >
              <item.icon size={18} />
              <span>{item.name}</span>
            </button>
          ))}
        </nav>
        <div className="sidebar-footer">
          <button className="theme-toggle" onClick={toggleTheme} aria-label="Toggle theme">
            {theme === "light" ? <Moon size={17} /> : <Sun size={17} />}
            <span>{theme === "light" ? "Dark mode" : "Light mode"}</span>
          </button>
          <button className="sign-out" onClick={() => {
            void apiRequest("/auth/logout", { method: "POST" })
              .then(() => {
                setCurrentUser(null);
                setAuthStatus("unauthenticated");
              })
              .catch((error: unknown) => {
                if (error instanceof ApiRequestError && error.status === 401) {
                  setCurrentUser(null);
                  setAuthStatus("unauthenticated");
                } else {
                  showToast(error instanceof Error ? error.message : "Could not sign out.");
                }
              });
          }}>
            <LogOut size={17} />
            <span>Sign out</span>
          </button>
          <div className="profile">
            <div className="profile-avatar">BG</div>
            <div><strong>{currentUser.display_name}</strong><small>{currentUser.email}</small></div>
          </div>
        </div>
      </aside>

      <main className="main-area">
        <header className="topbar">
          <div>
            <span className="topbar-label">BizzGrowth workspace</span>
            <strong>{active}</strong>
          </div>
          <div className="topbar-actions">
            <button className="icon-button" aria-label="Notifications"><Bell size={18} /><span className="notification-dot" /></button>
            <button className="mobile-theme" onClick={toggleTheme} aria-label="Toggle theme">
              {theme === "light" ? <Moon size={18} /> : <Sun size={18} />}
            </button>
          </div>
        </header>

        <div className="page-content">
          {active === "Today" && (
            <TodayScreen
              setActive={setActive}
              prioritizedLeads={prioritizedLeads}
              refreshKey={dashboardRefreshKey}
              datasetVersionId={activeDatasetVersionId}
            />
          )}
          {active === "Leads" && (
            <LeadsScreen
              leads={leads}
              prioritizedLeads={prioritizedLeads}
              modelStatus={modelStatus}
              loading={leadsLoading}
              error={leadError}
              search={search}
              setSearch={setSearch}
              sourceFilter={sourceFilter}
              setSourceFilter={setSourceFilter}
              addLead={addLead}
              handleDrop={handleDrop}
              scoreAllLeads={scoreAllLeads}
              onEditLead={setEditingLead}
              onDeleteLead={deleteLead}
            />
          )}
          {active === "Follow-ups" && (
            <FollowUpsScreen
              key={activeDatasetVersionId ?? "none"}
              leads={leads}
              datasetVersionId={activeDatasetVersionId}
              showToast={showToast}
            />
          )}
          {active === "Customers" && (
            <CustomersScreen
              key={activeDatasetVersionId ?? "none"}
              datasetVersionId={activeDatasetVersionId}
            />
          )}
          {active === "Campaigns" && <CampaignsScreen
            key={activeDatasetVersionId ?? "none"}
            showToast={showToast}
            datasetVersionId={activeDatasetVersionId}
          />}
          {active === "Social Planner" && (
            <SocialPlannerScreen
              key={activeDatasetVersionId ?? "none"}
              showToast={showToast}
              datasetVersionId={activeDatasetVersionId}
            />
          )}
          {active === "Assistant" && (
            <AssistantScreen
              key={activeDatasetVersionId ?? "none"}
              showToast={showToast}
              datasetVersionId={activeDatasetVersionId}
            />
          )}
          {active === "Data" && (
            <DataScreen
              showToast={showToast}
              modelStatus={modelStatus}
              training={trainingModel}
              onTrain={trainLeadModel}
              onImportSuccess={() => {
                setDashboardRefreshKey((current) => current + 1);
                void refreshLeadData();
              }}
              datasetVersionId={activeDatasetVersionId}
              onDatasetContextChange={(datasetId, datasetVersionId) => {
                setActiveDatasetVersionId(datasetVersionId);
                setDashboardRefreshKey((current) => current + 1);
                void refreshLeadData();
              }}
            />
          )}
        </div>
      </main>

      <nav className="bottom-nav" aria-label="Mobile navigation">
        {navigation.map((item) => (
          <button key={item.name} className={active === item.name ? "active" : ""} onClick={() => setActive(item.name)}>
            <item.icon size={18} />
            <span>{item.name}</span>
          </button>
        ))}
      </nav>

      {toast && <div className="toast"><CheckCircle2 size={18} />{toast}</div>}
      {editingLead && (
        <LeadEditDialog
          lead={editingLead}
          onClose={() => setEditingLead(null)}
          onSave={updateLead}
        />
      )}
    </div>
  );
}

function PageHeading({ title, subtitle, badge }: { title: string; subtitle: string; badge?: string }) {
  return (
    <div className="page-heading">
      <div><h1>{title}</h1><p>{subtitle}</p></div>
      {badge && <span className="demo-badge">{badge}</span>}
    </div>
  );
}

export function TodayScreen({
  setActive,
  refreshKey = 0,
  datasetVersionId = null,
}: {
  setActive: (value: NavName) => void;
  prioritizedLeads?: Lead[];
  refreshKey?: number;
  datasetVersionId?: number | null;
}) {
  const [snapshot, setSnapshot] = useState<AnalyticsSnapshot | null>(null);
  const [allTimeSnapshot, setAllTimeSnapshot] = useState<AnalyticsSnapshot | null>(null);
  const [activeCampaigns, setActiveCampaigns] = useState<AnalyticsScope | null>(null);
  const [pendingFollowUps, setPendingFollowUps] = useState<{
    scope: AnalyticsScope;
    status_distribution: AnalyticsDistributionItem[];
  } | null>(null);
  const [overdueFollowUps, setOverdueFollowUps] = useState<AnalyticsScope | null>(null);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState("");

  useEffect(() => {
    let cancelled = false;
    const end = new Date();
    const start = new Date(end.getTime() - 29 * 24 * 60 * 60 * 1000);
    const startDate = start.toISOString().slice(0, 10);
    const endDate = end.toISOString().slice(0, 10);
    const datasetQuery = datasetVersionId
      ? `&dataset_version_id=${datasetVersionId}`
      : "";

    Promise.all([
      apiRequest<AnalyticsSnapshot>(
        `/analytics?start_date=${startDate}&end_date=${endDate}&limit=500${datasetQuery}`,
        { signal: AbortSignal.timeout(15_000) },
      ),
      apiRequest<AnalyticsSnapshot>(
        `/analytics?limit=500${datasetQuery}`,
        { signal: AbortSignal.timeout(15_000) },
      ),
      apiRequest<{ scope: AnalyticsScope }>(
        `/analytics/campaigns?status=active&limit=500${datasetQuery}`,
        { signal: AbortSignal.timeout(15_000) },
      ),
      apiRequest<{ scope: AnalyticsScope; status_distribution: AnalyticsDistributionItem[] }>(
        `/analytics/follow-ups?status=pending&limit=500${datasetQuery}`,
        { signal: AbortSignal.timeout(15_000) },
      ),
      apiRequest<{ scope: AnalyticsScope }>(
        `/analytics/follow-ups?status=overdue&limit=500${datasetQuery}`,
        { signal: AbortSignal.timeout(15_000) },
      ),
    ])
      .then(([analytics, allTimeAnalytics, campaigns, followUps, overdue]) => {
        if (cancelled) return;
        setSnapshot(analytics);
        setAllTimeSnapshot(allTimeAnalytics);
        setActiveCampaigns(campaigns.scope);
        setPendingFollowUps(followUps);
        setOverdueFollowUps(overdue.scope);
      })
      .catch((error: unknown) => {
        if (cancelled) return;
        setSnapshot(null);
        setAllTimeSnapshot(null);
        setActiveCampaigns(null);
        setPendingFollowUps(null);
        setOverdueFollowUps(null);
        setLoadError(error instanceof Error ? error.message : "Could not load analytics.");
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });

    return () => {
      cancelled = true;
    };
  }, [refreshKey, datasetVersionId]);

  const leadScope = allTimeSnapshot?.leads.scope;
  const customerScope = allTimeSnapshot?.all_time_customers;
  const statusDistribution = snapshot?.leads.status_distribution ?? [];
  const newLeadCount = leadScope?.status === "ready"
    ? snapshot?.leads.status_distribution.find((item) => item.value === "new")?.count ?? 0
    : 0;
  const conversion = allTimeSnapshot?.leads.conversion_outcome.conversion_rate_percent ?? 0;
  const campaignCount = activeCampaigns?.total ?? 0;
  const pendingCount = pendingFollowUps?.scope.total ?? 0;
  const overdueCount = overdueFollowUps?.total ?? 0;
  const revenue = allTimeSnapshot?.revenue;
  const revenueValue = revenue?.currency && revenue.net_sales !== null
      ? `${revenue.currency === "USD" ? "$" : `${revenue.currency} `}${revenue.net_sales.toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`
      : (revenue?.currency_breakdown.length ?? 0) > 1
        ? "Multiple currencies"
        : "$0.00";

  const summary = [
    {
      label: "Revenue",
      value: revenueValue,
      change: revenue?.currency_breakdown.length
        ? `${revenue.currency_breakdown.reduce((sum, item) => sum + item.transaction_count, 0)} completed or refunded transactions`
        : "No completed or refunded transactions",
      icon: BriefcaseBusiness,
    },
    {
      label: "Total Leads",
      value: (leadScope?.total ?? 0).toLocaleString(),
      change: `${newLeadCount.toLocaleString()} new in the latest 30 days`,
      icon: Users,
    },
    {
      label: "Customers",
      value: (customerScope?.total ?? 0).toLocaleString(),
      change: "Active dataset · all records",
      icon: UserRound,
    },
    {
      label: "Conversion",
      value: `${conversion.toFixed(2)}%`,
      change: `${allTimeSnapshot?.leads.conversion_outcome.denominator ?? 0} closed outcomes`,
      icon: Target,
    },
    {
      label: "Active campaigns",
      value: campaignCount.toLocaleString(),
      change: "Current status: active",
      icon: Megaphone,
    },
    {
      label: "Pending follow-ups",
      value: pendingCount.toLocaleString(),
      change: `${overdueCount.toLocaleString()} overdue`,
      icon: CalendarClock,
    },
  ];

  const maxStatusCount = Math.max(1, ...statusDistribution.map((item) => item.count));
  const sourceDistribution = snapshot?.leads.source_distribution ?? [];
  const sourceTotal = sourceDistribution.reduce((sum, item) => sum + item.count, 0);
  return (
    <>
      <PageHeading title="Today" subtitle="Your business pulse for the latest 30 days." />
      {loading && <div className="analytics-loading">Loading analytics…</div>}
      {!loading && loadError && (
        <div className="analytics-error" role="alert">
          <strong>Analytics unavailable</strong>
          <span>{loadError}</span>
        </div>
      )}
      <div className="summary-grid">
        {summary.map((item) => (
          <div className="summary-tile" key={item.label}>
            <div className="tile-top"><span>{item.label}</span><item.icon size={17} /></div>
            <strong>{item.value}</strong>
            <small>{item.change}</small>
          </div>
        ))}
      </div>
      <div className="today-grid">
        <div className="card chart-card">
          <div className="card-heading"><div><h2>Pipeline</h2><p>Leads by stage</p></div><button className="text-icon">30 days <ChevronRight size={14} /></button></div>
          {!loading && loadError && <div className="analytics-empty">Pipeline unavailable.</div>}
          {!loading && !loadError && statusDistribution.length === 0 && (
            <div className="analytics-empty">No leads in the latest 30 days.</div>
          )}
          {!loading && !loadError && statusDistribution.length > 0 && (
            <div className="bar-chart" aria-label="Pipeline lead counts">
              {statusDistribution.map((item) => (
                <div className="bar-column" key={item.value}>
                  <div
                    className="bar"
                    style={{ height: `${Math.max(4, (item.count / maxStatusCount) * 100)}%` }}
                  />
                  <span>{item.value}</span>
                  <small>{item.count}</small>
                </div>
              ))}
            </div>
          )}
        </div>
        <div className="card source-card">
          <div className="card-heading"><div><h2>Leads by source</h2><p>Persisted source records</p></div><button className="icon-button" aria-label="More options"><MoreHorizontal size={18} /></button></div>
          {!loading && loadError && <div className="analytics-empty">Source data unavailable.</div>}
          {!loading && !loadError && sourceDistribution.length === 0 && (
            <div className="analytics-empty">No lead sources for this period.</div>
          )}
          {!loading && !loadError && sourceDistribution.length > 0 && (
            <div className="source-list">
              {sourceDistribution.map((source) => {
                const percentage = sourceTotal === 0
                  ? 0
                  : Math.round((source.count / sourceTotal) * 100);
                return (
                  <div className="source-row" key={source.value}>
                    <span>{source.value}</span>
                    <div className="source-track"><div className="green" style={{ width: `${percentage}%` }} /></div>
                    <strong>{percentage}%</strong>
                  </div>
                );
              })}
            </div>
          )}
        </div>
      </div>
      <div className="card followup-first">
        <div className="card-heading"><div><h2>Follow up first</h2><p>Highest priority actions</p></div><button className="secondary-button" onClick={() => setActive("Follow-ups")}>View all <ArrowRight size={15} /></button></div>
        {loading && <div className="analytics-empty">Loading follow-up priorities…</div>}
        {!loading && (snapshot?.follow_ups.priority_items ?? []).length === 0 && (
          <div className="analytics-empty">No pending or overdue follow-ups are available.</div>
        )}
        {!loading && (snapshot?.follow_ups.priority_items ?? []).length > 0 && (
          <div className="priority-list">
            {(snapshot?.follow_ups.priority_items ?? []).slice(0, 5).map((item) => (
              <PriorityItem
                key={item.id}
                name={item.contact_name}
                detail={`${item.priority} priority · ${item.status} · ${item.channel} · due ${new Date(item.due_at).toLocaleDateString()}${item.contact_email ? ` · ${item.contact_email}` : ""}`}
                tone={item.status === "overdue" || item.priority === "urgent" ? "overdue" : "next"}
              />
            ))}
          </div>
        )}
      </div>
    </>
  );
}

function PriorityItem({ name, detail, tone }: { name: string; detail: string; tone: string }) {
  return (
    <div className="priority-item">
      <div className={`priority-avatar ${tone}`}>{name.charAt(0)}</div>
      <div><strong>{name}</strong><span>{detail}</span></div>
      <button className="icon-button" aria-label={`Open ${name}`}><ChevronRight size={17} /></button>
    </div>
  );
}

function LeadsScreen({
  leads,
  prioritizedLeads,
  modelStatus,
  loading,
  error,
  search,
  setSearch,
  sourceFilter,
  setSourceFilter,
  addLead,
  handleDrop,
  scoreAllLeads,
  onEditLead,
  onDeleteLead,
}: {
  leads: Lead[];
  prioritizedLeads: Lead[];
  modelStatus: ModelStatus | null;
  loading: boolean;
  error: string;
  search: string;
  setSearch: (value: string) => void;
  sourceFilter: string;
  setSourceFilter: (value: string) => void;
  addLead: (event: React.FormEvent<HTMLFormElement>) => Promise<void>;
  handleDrop: (event: DragEvent<HTMLDivElement>, status: LeadStatus) => Promise<void>;
  scoreAllLeads: () => Promise<void>;
  onEditLead: (lead: Lead) => void;
  onDeleteLead: (leadId: number) => Promise<void>;
}) {
  const columns: LeadStatus[] = ["New", "Contacted", "Interested", "Converted", "Lost"];
  const filtered = leads.filter((lead) =>
    `${lead.name} ${lead.email} ${lead.source}`.toLowerCase().includes(search.toLowerCase()) &&
    (sourceFilter === "All sources" || lead.source === sourceFilter)
  );

  return (
    <>
      <PageHeading title="Leads" subtitle="Add, qualify and move leads through your pipeline." />
      <div className="model-summary">
        <div className={`model-status-mark ${modelStatus?.model_ready ? "ready" : ""}`}><BarChart3 size={18} /></div>
        <div className="model-summary-copy">
          <strong>{modelStatus?.model_ready ? "Conversion model ready" : "Conversion model needs training"}</strong>
          <span>
            {modelStatus?.model_ready
              ? `${modelStatus.sample_counts?.total ?? 0} labeled outcomes · ${modelStatus.training_source?.startsWith("dataset_version:") ? "selected dataset" : "business history"}`
              : modelStatus?.message || "Score availability depends on enough converted and lost lead outcomes."}
          </span>
        </div>
        <button className="secondary-button" disabled={!modelStatus?.model_ready} onClick={() => void scoreAllLeads()}>
          <Zap size={15} />Score leads
        </button>
      </div>
      {error && <div className="api-error"><CircleAlert size={16} /><span>Backend connection issue: {error}</span><button onClick={() => window.location.reload()}>Retry</button></div>}
      <form className="add-lead-form" onSubmit={(event) => void addLead(event)}>
        <div className="form-title"><Plus size={18} /><span>Add lead</span></div>
        <label><span>Name</span><input name="name" placeholder="Customer name" /></label>
        <label><span>Email</span><input name="email" type="email" placeholder="name@company.com" /></label>
        <label><span>Source</span>
          <select name="source" defaultValue="Website">
            <option>Website</option><option>Instagram</option><option>Referral</option><option>Google Ads</option><option>Facebook</option>
          </select>
        </label>
        <label><span>Engagement (0–100)</span><input name="engagement_score" type="number" min="0" max="100" defaultValue="50" required /></label>
        <button className="primary-button" type="submit"><Plus size={16} />Add lead</button>
      </form>
      <div className="lead-toolbar">
        <label className="search-field"><Search size={17} /><input value={search} onChange={(event) => setSearch(event.target.value)} placeholder="Search leads" /></label>
        <label className="filter-field"><Filter size={16} />
          <select value={sourceFilter} onChange={(event) => setSourceFilter(event.target.value)}>
            <option>All sources</option><option>Website</option><option>Instagram</option><option>Referral</option><option>Google Ads</option><option>Facebook</option>
          </select>
        </label>
      </div>
      {prioritizedLeads.length > 0 && (
        <div className="priority-strip">
          <strong><Target size={15} />Prioritize next</strong>
          {prioritizedLeads.slice(0, 3).map((lead) => (
            <span key={lead.id}>{lead.name}<b>{lead.conversionProbability === null ? "—" : `${Math.round(lead.conversionProbability * 100)}%`}</b></span>
          ))}
        </div>
      )}
      {loading && <div className="leads-skeleton"><i /><i /><i /></div>}
      <div className="kanban-board">
        {columns.map((column) => {
          const columnLeads = filtered.filter((lead) => lead.status === column);
          return (
            <div
              className="kanban-column"
              key={column}
              onDragOver={(event) => event.preventDefault()}
              onDrop={(event) => handleDrop(event, column)}
            >
              <div className="kanban-heading">
                <div><span className={`status-dot ${column.toLowerCase()}`} /><strong>{column}</strong></div>
                <span>{columnLeads.length}</span>
              </div>
              <div className="kanban-scroll">
                {columnLeads.map((lead) => (
                  <div
                    className="lead-card"
                    key={lead.id}
                    draggable
                    onDragStart={(event) => event.dataTransfer.setData("lead-id", String(lead.id))}
                  >
                    <div className="lead-card-top">
                      <div className="lead-avatar">{lead.name.charAt(0)}</div>
                      <div className="lead-card-actions">
                        <button type="button" aria-label={`Edit ${lead.name}`} onClick={() => onEditLead(lead)}><Pencil size={14} /></button>
                        <button type="button" aria-label={`Delete ${lead.name}`} onClick={() => void onDeleteLead(lead.id)}><Trash2 size={14} /></button>
                      </div>
                    </div>
                    <strong>{lead.name}</strong>
                    <span>{lead.email}</span>
                    <div className="lead-card-score">
                      {lead.conversionProbability === null
                        ? <span>Unscored · train model</span>
                        : <><b className={`lead-classification ${lead.classification.toLowerCase()}`}>{lead.classification}</b><span>{Math.round(lead.conversionProbability * 100)}% conversion chance</span></>}
                    </div>
                    <div className="lead-card-meta"><small>{lead.source}</small><b>{lead.conversionProbability === null ? "—" : lead.score}</b></div>
                  </div>
                ))}
                {!loading && columnLeads.length === 0 && <div className="empty-column">{filtered.length === 0 ? "No leads match this filter" : "Drop a lead here"}</div>}
              </div>
            </div>
          );
        })}
      </div>
    </>
  );
}

export function FollowUpsScreen({
  leads,
  datasetVersionId,
  showToast,
}: {
  leads: Lead[];
  datasetVersionId: number | null;
  showToast: (text: string) => void;
}) {
  const [followUps, setFollowUps] = useState<ApiFollowUp[]>([]);
  const [customerData, setCustomerData] = useState<{
    datasetVersionId: number;
    records: FollowUpCustomer[];
    error: string;
  } | null>(null);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState("");
  const [aiProvider, setAIProvider] = useState<AIProviderStatus | null>(null);
  const [targetType, setTargetType] = useState<"lead" | "customer">("lead");
  const [leadId, setLeadId] = useState("");
  const [customerId, setCustomerId] = useState("");
  const [dueAt, setDueAt] = useState("");
  const [dueAtError, setDueAtError] = useState("");
  const [channel, setChannel] = useState<FollowUpChannel>("email");
  const [draftGoal, setDraftGoal] = useState("");
  const [saving, setSaving] = useState(false);
  const [editingId, setEditingId] = useState<number | null>(null);
  const [busyDraftId, setBusyDraftId] = useState<number | null>(null);
  const [draftError, setDraftError] = useState<{ id: number; message: string } | null>(null);

  const refreshFollowUps = useCallback(async () => {
    setLoading(true);
    setLoadError("");
    const datasetQuery = datasetVersionId === null
      ? ""
      : `?dataset_version_id=${datasetVersionId}`;
    let lastError: unknown;
    for (let attempt = 0; attempt < 3; attempt += 1) {
      try {
        setFollowUps(await apiRequest<ApiFollowUp[]>(`/follow-ups${datasetQuery}`));
        setLoadError("");
        setLoading(false);
        return;
      } catch (error) {
        lastError = error;
        const retryable = error instanceof TypeError
          || (error instanceof ApiRequestError && (error.status === 429 || error.status >= 500));
        if (!retryable || attempt === 2) break;
        await new Promise((resolve) => window.setTimeout(resolve, 300 * (attempt + 1)));
      }
    }
    setLoadError(lastError instanceof Error ? lastError.message : "Could not load follow-ups");
    setLoading(false);
  }, [datasetVersionId]);

  function keepFollowUpVisible(saved: ApiFollowUp) {
    setFollowUps((current) => [
      saved,
      ...current.filter((record) => record.id !== saved.id),
    ].sort((left, right) => Date.parse(left.due_at) - Date.parse(right.due_at)));
  }

  useEffect(() => {
    const timer = window.setTimeout(() => {
      void refreshFollowUps();
      void apiRequest<AIProviderStatus>("/follow-ups/groq/status")
        .then(setAIProvider)
        .catch((error: unknown) => setAIProvider({
          available: false,
          provider: "groq",
          model: "",
          message: error instanceof Error ? `Could not check Groq status: ${error.message}` : "Could not check Groq status.",
        }));
    }, 0);
    return () => window.clearTimeout(timer);
  }, [refreshFollowUps]);

  useEffect(() => {
    let cancelled = false;
    if (datasetVersionId === null) return;

    void apiRequest<FollowUpCustomer[]>(`/customers?dataset_version_id=${datasetVersionId}&demo=false&limit=500`)
      .then((records) => {
        if (!cancelled) {
          setCustomerData({
            datasetVersionId,
            records: records.filter((customer) => !customer.is_demo),
            error: "",
          });
        }
      })
      .catch((error: unknown) => {
        if (!cancelled) {
          setCustomerData({
            datasetVersionId,
            records: [],
            error: error instanceof Error ? error.message : "Could not load customers for follow-ups.",
          });
        }
      });

    return () => {
      cancelled = true;
    };
  }, [datasetVersionId]);

  const customers = customerData?.datasetVersionId === datasetVersionId
    ? customerData.records
    : [];
  const customerLoadError = customerData?.datasetVersionId === datasetVersionId
    ? customerData.error
    : "";

  async function saveFollowUp(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const selectedTargetId = targetType === "lead" ? leadId : customerId;
    if (!selectedTargetId) {
      showToast("Choose a lead or customer and a valid reminder date and time");
      return;
    }
    const dueDate = parseLocalDateTime(dueAt);
    if (dueDate === null) {
      setDueAtError("Enter a complete, valid date and time.");
      return;
    }
    setDueAtError("");
    setSaving(true);
    try {
      const payload = {
        lead_id: targetType === "lead" ? Number(leadId) : null,
        customer_id: targetType === "customer" ? Number(customerId) : null,
        due_at: dueDate.toISOString(),
        channel,
        status: "pending",
      };
      if (editingId === null) {
        const saved = await apiRequest<ApiFollowUp>("/follow-ups", {
          method: "POST",
          body: JSON.stringify(payload),
        });
        keepFollowUpVisible(saved);
        showToast("Follow-up reminder saved");
      } else {
        const saved = await apiRequest<ApiFollowUp>(`/follow-ups/${editingId}`, {
          method: "PATCH",
          body: JSON.stringify(payload),
        });
        keepFollowUpVisible(saved);
        showToast("Follow-up updated");
      }
      setEditingId(null);
      setLeadId("");
      setCustomerId("");
      setTargetType("lead");
      setDueAt("");
      setDueAtError("");
      setChannel("email");
      await refreshFollowUps();
    } catch (error) {
      showToast(error instanceof Error ? error.message : "Could not save follow-up");
    } finally {
      setSaving(false);
    }
  }

  function editFollowUp(item: ApiFollowUp) {
    setEditingId(item.id);
    setTargetType(item.customer_id === null ? "lead" : "customer");
    setLeadId(item.lead_id === null ? "" : String(item.lead_id));
    setCustomerId(item.customer_id === null ? "" : String(item.customer_id));
    const localDueAt = toLocalDateTimeInput(item.due_at);
    setDueAt(localDueAt ?? "");
    setDueAtError(localDueAt === null ? "This reminder has an invalid date and time." : "");
    setChannel(item.channel);
  }

  async function updateFollowUpStatus(item: ApiFollowUp, nextStatus: FollowUpStatus) {
    try {
      const updated = await apiRequest<ApiFollowUp>(`/follow-ups/${item.id}`, {
        method: "PATCH",
        body: JSON.stringify({ status: nextStatus }),
      });
      setFollowUps((current) => current.map((record) => record.id === item.id ? updated : record));
      showToast(`Follow-up marked ${updated.status}`);
    } catch (error) {
      showToast(error instanceof Error ? error.message : "Could not update follow-up");
    }
  }

  async function deleteFollowUp(item: ApiFollowUp) {
    if (!window.confirm("Delete this follow-up reminder?")) return;
    try {
      await apiRequest<void>(`/follow-ups/${item.id}`, { method: "DELETE" });
      setFollowUps((current) => current.filter((record) => record.id !== item.id));
      showToast("Follow-up deleted");
    } catch (error) {
      showToast(error instanceof Error ? error.message : "Could not delete follow-up");
    }
  }

  async function generateDraft(item: ApiFollowUp) {
    setBusyDraftId(item.id);
    setDraftError(null);
    try {
      const updated = await apiRequest<ApiFollowUp>(`/follow-ups/${item.id}/draft`, {
        method: "POST",
        body: JSON.stringify({
          goal: draftGoal.trim() || "Check in and offer a helpful next step",
        }),
      });
      setFollowUps((current) => current.map((record) => record.id === item.id ? updated : record));
      showToast("AI draft generated and saved. Review it before sending.");
    } catch (error) {
      const message = error instanceof Error ? error.message : "Could not generate an AI draft";
      const timeoutMessage = error instanceof ApiRequestError && error.status === 504
        ? `Generation timed out. ${message}`
        : message;
      setDraftError({ id: item.id, message: timeoutMessage });
    } finally {
      setBusyDraftId(null);
    }
  }

  function leadName(item: ApiFollowUp) {
    if (item.customer_id !== null) {
      return customers.find((customer) => customer.id === item.customer_id)?.name ?? "Unlinked customer";
    }
    return leads.find((lead) => lead.id === item.lead_id)?.name ?? "Unlinked lead";
  }

  const targetOptionsAvailable = targetType === "lead" ? leads.length > 0 : customers.length > 0;
  const pending = followUps.filter((item) => item.status === "pending");
  const overdue = followUps.filter((item) => item.status === "overdue");
  const closed = followUps.filter((item) => item.status === "completed" || item.status === "cancelled");

  return (
    <>
      <PageHeading title="Follow-ups" subtitle="Manage reminders and prepare personalized messages for review." />
      <div className="card followup-manager">
        <div className="card-heading">
          <div><h2>{editingId === null ? "Schedule a follow-up" : "Edit follow-up"}</h2><p>Reminders are saved to your workspace. Messages are never sent automatically.</p></div>
          <CalendarClock size={19} />
        </div>
        <form className="followup-create-form" onSubmit={(event) => void saveFollowUp(event)}>
          <label className="followup-field">
            Contact type
            <select
              aria-label="Contact type"
              value={targetType}
              onChange={(event) => {
                const nextTargetType = event.target.value;
                if (nextTargetType !== "lead" && nextTargetType !== "customer") return;
                setTargetType(nextTargetType);
                setLeadId("");
                setCustomerId("");
              }}
            >
              <option value="lead">Lead</option>
              <option value="customer">Customer</option>
            </select>
          </label>
          <label className="followup-field">
            {targetType === "lead" ? "Lead" : "Customer"}
            <select
              aria-label={targetType === "lead" ? "Lead" : "Customer"}
              value={targetType === "lead" ? leadId : customerId}
              onChange={(event) => (
                targetType === "lead"
                  ? setLeadId(event.target.value)
                  : setCustomerId(event.target.value)
              )}
              required
            >
              <option value="">
                {targetType === "lead" ? "Select a lead" : "Select a customer"}
              </option>
              {targetType === "lead"
                ? leads.map((lead) => (
                    <option key={lead.id} value={lead.id}>
                      {lead.isDemo ? "Demo · " : ""}{lead.name} · {lead.status}
                    </option>
                  ))
                : customers.map((customer) => (
                    <option key={customer.id} value={customer.id}>
                      {customer.name} · {customer.email}
                    </option>
                  ))}
            </select>
          </label>
          <label className="followup-field">
            Date and time
            <input
              type="datetime-local"
              value={dueAt}
              onChange={(event) => {
                const value = event.target.value;
                setDueAt(value);
                if (parseLocalDateTime(value) !== null) setDueAtError("");
              }}
              onInvalid={(event) => {
                event.preventDefault();
                setDueAtError("Enter a complete, valid date and time.");
              }}
              aria-invalid={dueAtError ? true : undefined}
              aria-describedby={dueAtError ? "due-at-error" : undefined}
              required
            />
            {dueAtError && <span className="followup-error" id="due-at-error" role="alert">{dueAtError}</span>}
          </label>
          <label className="followup-field">
            Channel
            <select value={channel} onChange={(event) => setChannel(event.target.value as FollowUpChannel)}>
              <option value="email">Email</option>
              <option value="whatsapp">WhatsApp</option>
              <option value="phone">Phone</option>
              <option value="in_person">In person</option>
            </select>
          </label>
          <div className="followup-form-actions">
            <button className="primary-button" type="submit" disabled={saving || !targetOptionsAvailable}>
              {saving ? <span className="button-spinner" aria-hidden="true" /> : <Plus size={15} />}
              {saving ? "Saving…" : editingId === null ? "Save reminder" : "Save changes"}
            </button>
            {editingId !== null && (
              <button className="secondary-button" type="button" onClick={() => { setEditingId(null); setLeadId(""); setCustomerId(""); setTargetType("lead"); setDueAt(""); setDueAtError(""); setChannel("email"); }}>
                Cancel
              </button>
            )}
          </div>
        </form>
        {targetType === "lead" && leads.length === 0 && (
          <p className="followup-hint">No leads are available for this dataset. Select Customer to schedule a customer follow-up.</p>
        )}
        {targetType === "customer" && customerLoadError && (
          <p className="followup-error" role="alert">{customerLoadError}</p>
        )}
        {targetType === "customer" && !customerLoadError && customers.length === 0 && (
          <p className="followup-hint">No customers are available in the active dataset.</p>
        )}
        <label className="followup-field followup-goal">
          Optional message goal
          <textarea
            value={draftGoal}
            onChange={(event) => setDraftGoal(event.target.value)}
            maxLength={500}
            placeholder="For example: check whether they have questions about the proposal"
          />
        </label>
        <div className={`ai-provider-status ${aiProvider?.available ? "available" : "unavailable"}`} role="status" aria-live="polite">
          <span className="ai-provider-status-dot" />
          <div>
            <strong>{aiProvider?.available ? "Groq AI ready" : aiProvider ? "Groq AI unavailable" : "Checking Groq AI…"}</strong>
            <span>{aiProvider?.message ?? "Checking the configured Groq model."}</span>
          </div>
        </div>
      </div>
      <div className="followup-layout">
        <div className="card">
          <div className="card-heading"><div><h2>Upcoming</h2><p>{pending.length} reminders</p></div><CalendarClock size={19} /></div>
          <div className="followup-list">
            {pending.map((item) => (
              <FollowUpRow
                key={item.id}
                item={item}
                leadName={leadName(item)}
                busyDraft={busyDraftId === item.id}
                draftError={draftError?.id === item.id ? draftError.message : ""}
                onComplete={() => void updateFollowUpStatus(item, "completed")}
                onCancel={() => void updateFollowUpStatus(item, "cancelled")}
                onEdit={() => editFollowUp(item)}
                onDelete={() => void deleteFollowUp(item)}
                onDraft={() => void generateDraft(item)}
              />
            ))}
            {loading && <div className="followup-loading"><span className="button-spinner" />Loading saved reminders…</div>}
            {!loading && loadError && <div className="followup-load-error"><span>{loadError}</span><button className="secondary-button" onClick={() => void refreshFollowUps()}>Retry</button></div>}
            {!loading && !loadError && pending.length === 0 && <div className="empty-state"><CheckCircle2 size={28} /><strong>No upcoming reminders</strong><span>Schedule a follow-up when you need one.</span></div>}
          </div>
        </div>
        <div className="card overdue-card">
          <div className="card-heading"><div><h2>Overdue</h2><p>{overdue.length} need attention</p></div><CircleAlert size={19} /></div>
          <div className="followup-list">
            {overdue.map((item) => (
              <FollowUpRow
                key={item.id}
                item={item}
                leadName={leadName(item)}
                busyDraft={busyDraftId === item.id}
                draftError={draftError?.id === item.id ? draftError.message : ""}
                onComplete={() => void updateFollowUpStatus(item, "completed")}
                onCancel={() => void updateFollowUpStatus(item, "cancelled")}
                onEdit={() => editFollowUp(item)}
                onDelete={() => void deleteFollowUp(item)}
                onDraft={() => void generateDraft(item)}
              />
            ))}
            {!loading && !loadError && overdue.length === 0 && <div className="empty-state"><CheckCircle2 size={28} /><strong>All caught up</strong><span>No overdue follow-ups.</span></div>}
          </div>
        </div>
      </div>
      {closed.length > 0 && (
        <div className="card followup-closed">
          <div className="card-heading"><div><h2>Completed and cancelled</h2><p>{closed.length} closed reminders</p></div><CheckCircle2 size={19} /></div>
          <div className="followup-list">
            {closed.map((item) => (
              <FollowUpRow
                key={item.id}
                item={item}
                leadName={leadName(item)}
                busyDraft={busyDraftId === item.id}
                draftError={draftError?.id === item.id ? draftError.message : ""}
                onComplete={() => void updateFollowUpStatus(item, "pending")}
                onCancel={() => void updateFollowUpStatus(item, "pending")}
                onEdit={() => editFollowUp(item)}
                onDelete={() => void deleteFollowUp(item)}
                onDraft={() => void generateDraft(item)}
              />
            ))}
          </div>
        </div>
      )}
    </>
  );
}

function parseLocalDateTime(value: string): Date | null {
  const match = /^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2})(?::(\d{2})(?:\.(\d{1,3}))?)?$/.exec(value);
  if (!match) return null;

  const [, yearValue, monthValue, dayValue, hourValue, minuteValue, secondValue = "0", fractionValue = "0"] = match;
  const year = Number(yearValue);
  const month = Number(monthValue);
  const day = Number(dayValue);
  const hour = Number(hourValue);
  const minute = Number(minuteValue);
  const second = Number(secondValue);
  const millisecond = Number(fractionValue.padEnd(3, "0"));
  const date = new Date(0);
  date.setFullYear(year, month - 1, day);
  date.setHours(hour, minute, second, millisecond);

  if (
    date.getFullYear() !== year
    || date.getMonth() !== month - 1
    || date.getDate() !== day
    || date.getHours() !== hour
    || date.getMinutes() !== minute
    || date.getSeconds() !== second
    || date.getMilliseconds() !== millisecond
  ) {
    return null;
  }
  return date;
}

function toLocalDateTimeInput(value: string): string | null {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return null;
  const localDate = new Date(date.getTime() - date.getTimezoneOffset() * 60_000);
  if (Number.isNaN(localDate.getTime())) return null;
  return localDate.toISOString().slice(0, 16);
}

function FollowUpRow({
  item,
  leadName,
  busyDraft,
  draftError,
  onComplete,
  onCancel,
  onEdit,
  onDelete,
  onDraft,
}: {
  item: ApiFollowUp;
  leadName: string;
  busyDraft: boolean;
  draftError: string;
  onComplete: () => void;
  onCancel: () => void;
  onEdit: () => void;
  onDelete: () => void;
  onDraft: () => void;
}) {
  const statusLabel = item.status.charAt(0).toUpperCase() + item.status.slice(1);
  const dateLabel = new Intl.DateTimeFormat(undefined, { dateStyle: "medium", timeStyle: "short" }).format(new Date(item.due_at));
  return (
    <div className={`followup-row ${item.status}`}>
      <div className={`priority-avatar ${item.status === "overdue" ? "overdue" : item.status === "completed" ? "completed" : ""}`}>{leadName.charAt(0)}</div>
      <div className="followup-copy">
        <strong>{leadName}</strong>
        <span>{item.channel.replace("_", " ")} · {statusLabel} {item.is_demo && <em className="followup-tag">Demo</em>}</span>
        <small><Clock3 size={12} />{dateLabel}</small>
        {item.message && (
          <div className="followup-draft">
            <span>{item.ai_generated ? "AI-generated draft · review before sending" : "Saved message"}</span>
            <p>{item.message}</p>
          </div>
        )}
        {draftError && <p className="followup-error" role="alert">{draftError}</p>}
      </div>
      <div className="followup-actions">
        <button className="secondary-button" type="button" onClick={onDraft} disabled={busyDraft} aria-label={`Generate a draft for ${leadName}`}>
          {busyDraft ? <span className="button-spinner" aria-hidden="true" /> : <WandSparkles size={14} />}
          {busyDraft ? "Generating…" : "Draft"}
        </button>
        {item.status === "completed" || item.status === "cancelled" ? (
          <button className="secondary-button" type="button" onClick={onComplete} aria-label={`Reopen follow-up for ${leadName}`}>Reopen</button>
        ) : (
          <button className="secondary-button" type="button" onClick={onComplete} aria-label={`Complete follow-up for ${leadName}`}><Check size={14} />Complete</button>
        )}
        {item.status === "pending" && <button className="icon-button" type="button" onClick={onCancel} aria-label={`Cancel follow-up for ${leadName}`}><X size={15} /></button>}
        <button className="icon-button" type="button" onClick={onEdit} aria-label={`Edit follow-up for ${leadName}`}><Pencil size={14} /></button>
        <button className="icon-button followup-delete" type="button" onClick={onDelete} aria-label={`Delete follow-up for ${leadName}`}><Trash2 size={14} /></button>
      </div>
    </div>
  );
}

export function CustomersScreen({
  datasetVersionId = null,
}: {
  datasetVersionId?: number | null;
}) {
  const [intelligence, setIntelligence] = useState<CustomerIntelligence | null>(null);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState("");
  const [recommendationLoading, setRecommendationLoading] = useState(false);
  const [recommendationError, setRecommendationError] = useState("");
  const [recommendation, setRecommendation] = useState<CustomerRecommendation | null>(null);

  useEffect(() => {
    let cancelled = false;
    const datasetQuery = datasetVersionId === null
      ? ""
      : `&dataset_version_id=${datasetVersionId}`;
    apiRequest<CustomerIntelligence>(
      `/analytics/customers/intelligence?include_demo=false&limit=500${datasetQuery}`,
      { signal: AbortSignal.timeout(15_000) },
    )
      .then((result) => {
        if (!cancelled) setIntelligence(result);
      })
      .catch((error: unknown) => {
        if (!cancelled) {
          setIntelligence(null);
          setLoadError(error instanceof Error ? error.message : "Could not load customer intelligence.");
        }
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [datasetVersionId]);

  async function generateRecommendation() {
    setRecommendationLoading(true);
    setRecommendationError("");
    setRecommendation(null);
    try {
      const datasetQuery = datasetVersionId === null
        ? ""
        : `?dataset_version_id=${datasetVersionId}`;
      const result = await apiRequest<CustomerRecommendation>(
        `/analytics/customers/recommendations${datasetQuery}`,
        {
          method: "POST",
          body: JSON.stringify({
            prompt: "Suggest cautious, source-backed customer engagement actions.",
          }),
          signal: AbortSignal.timeout(15_000),
        },
      );
      setRecommendation(result);
    } catch (error: unknown) {
      setRecommendationError(
        error instanceof Error ? error.message : "Could not generate customer recommendations.",
      );
    } finally {
      setRecommendationLoading(false);
    }
  }

  const scope = intelligence?.customer.scope;
  const segmentDistribution = intelligence?.customer.segment_distribution ?? [];
  const sentimentDistribution = intelligence?.customer.stored_sentiment_distribution ?? [];
  const storedLifetimeValue = intelligence?.customer.stored_lifetime_value;
  const unavailableMetrics = intelligence
    ? Object.entries(intelligence.availability).filter(([, value]) =>
        value.status === "unavailable",
      )
    : [];

  return (
    <>
      <PageHeading title="Customers" subtitle="Stored customer intelligence and evidence limitations." />
      {loading && <div className="analytics-loading">Loading customer intelligence…</div>}
      {!loading && loadError && (
        <div className="analytics-error" role="alert">
          <strong>Customer intelligence unavailable</strong>
          <span>{loadError}</span>
        </div>
      )}
      {!loading && !loadError && !intelligence && (
        <div className="analytics-empty">No customer intelligence data is available.</div>
      )}

      {!loading && !loadError && intelligence && (
        <>
          <div className="customer-grid">
            <div className="card segment-card">
              <div className="card-heading">
                <div><h2>Stored customer segments</h2><p>Labels only; no rule-based segmentation</p></div>
                <UserRound size={19} />
              </div>
              {scope?.status === "insufficient_data" || scope?.status === "empty" || segmentDistribution.length === 0 ? (
                <div className="analytics-empty">No customer segment data is available in the active dataset.</div>
              ) : (
                <>
                  <div className="segment-legend">
                    {segmentDistribution.map((item) => (
                      <span key={item.value}><i className="green" />{item.value}: {item.count}</span>
                    ))}
                  </div>
                  <div className="segment-chart">
                    {segmentDistribution.slice(0, 4).map((item) => {
                      const total = segmentDistribution.reduce((sum, value) => sum + value.count, 0);
                      const percentage = total === 0 ? 0 : Math.round((item.count / total) * 100);
                      return (
                        <div className="segment-ring" key={item.value} style={{ "--segment": `${percentage * 3.6}deg` } as React.CSSProperties}>
                          <span>{percentage}%</span>
                        </div>
                      );
                    })}
                  </div>
                </>
              )}
            </div>

            <div className="card insight-stack">
              <div className="card-heading">
                <div><h2>Evidence status</h2><p>Observed metadata and unavailable metrics</p></div>
                <WandSparkles size={19} />
              </div>
              <div className="customer-insight">
                <CheckCircle2 size={18} />
                <div><strong>Eligible customers in the active dataset</strong><span>{scope?.status === "ready" ? String(scope.total) : scope?.status ?? "Unavailable"}</span></div>
              </div>
              <div className="customer-insight">
                <CheckCircle2 size={18} />
                <div>
                  <strong>Stored lifetime value</strong>
                  <span>{storedLifetimeValue?.status === "stored_value" && storedLifetimeValue.value !== null ? String(storedLifetimeValue.value) : "Insufficient data"} — unverified metadata; currency unavailable.</span>
                </div>
              </div>
              <div className="customer-insight">
                <CheckCircle2 size={18} />
                <div>
                  <strong>Stored sentiment labels</strong>
                  <span>{sentimentDistribution.length > 0 ? sentimentDistribution.map((item) => `${item.value}: ${item.count}`).join(", ") : "No stored sentiment labels."}</span>
                </div>
              </div>
            </div>
          </div>

          <div className="card table-card">
            <div className="card-heading">
              <div><h2>Unavailable customer behavior</h2><p>Not inferred from stored profile fields</p></div>
            </div>
            <div className="customer-unavailable-list">
              {unavailableMetrics.map(([name, value]) => (
                <div className="customer-insight" key={name}>
                  <div>
                    <strong>{name.replaceAll("_", " ")}</strong>
                    <span>{value.reason ?? "Unavailable"}</span>
                  </div>
                </div>
              ))}
            </div>
          </div>

          <div className="card insight-stack customer-recommendations">
            <div className="card-heading">
              <div><h2>Customer recommendations</h2><p>Source-bounded, uncertainty-aware guidance</p></div>
              <button
                className="secondary-button"
                type="button"
                onClick={() => void generateRecommendation()}
                disabled={recommendationLoading || scope?.status !== "ready"}
              >
                {recommendationLoading ? "Generating…" : "Get recommendations"}
              </button>
            </div>
            {recommendationError && <div className="analytics-error" role="alert">{recommendationError}</div>}
            {recommendation?.status === "insufficient_data" && (
              <div className="analytics-empty">Insufficient customer evidence for recommendations.</div>
            )}
            {recommendation?.status === "generated" && (
              <>
                <div className="customer-insight">
                  <WandSparkles size={18} />
                  <div><strong>Groq recommendation</strong><span>{recommendation.recommendation}</span></div>
                </div>
                {recommendation.limitations.map((limitation) => (
                  <div className="customer-insight" key={limitation}>
                    <CheckCircle2 size={18} />
                    <div><span>{limitation}</span></div>
                  </div>
                ))}
              </>
            )}
          </div>
        </>
      )}
    </>
  );
}

const socialPlatforms = ["Instagram", "Facebook", "LinkedIn", "X", "WhatsApp", "TikTok", "Other"];
const initialSocialPostForm = {
  platform: "Instagram",
  caption: "",
  planned_at: "",
  status: "draft" as SocialPostStatus,
};

function formatSocialPostDate(value: string | null): string {
  if (value === null) return "Not scheduled";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "Date unavailable";
  return new Intl.DateTimeFormat(undefined, {
    dateStyle: "medium",
    timeStyle: "short",
  }).format(date);
}

export function SocialPlannerScreen({
  showToast,
  datasetVersionId = null,
}: {
  showToast: (text: string) => void;
  datasetVersionId?: number | null;
}) {
  const [posts, setPosts] = useState<ApiSocialPost[]>([]);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState("");
  const [formError, setFormError] = useState("");
  const [actionError, setActionError] = useState("");
  const [form, setForm] = useState(initialSocialPostForm);
  const [editingId, setEditingId] = useState<number | null>(null);
  const [selectedId, setSelectedId] = useState<number | null>(null);
  const [saving, setSaving] = useState(false);
  const [deletingId, setDeletingId] = useState<number | null>(null);
  const [topic, setTopic] = useState("");
  const [tone, setTone] = useState<ContentTone | "">("");
  const [generatedCaption, setGeneratedCaption] = useState("");
  const [generatingCaption, setGeneratingCaption] = useState(false);
  const [generationError, setGenerationError] = useState("");
  const [posterTopic, setPosterTopic] = useState("");
  const [socialPostImages, setSocialPostImages] = useState<ApiSocialPostImage[]>([]);
  const [socialImagesPostId, setSocialImagesPostId] = useState<number | null>(null);
  const [socialImagesLoading, setSocialImagesLoading] = useState(false);
  const [socialImageError, setSocialImageError] = useState("");
  const [posterAction, setPosterAction] = useState<string | null>(null);
  const [filterPlatform, setFilterPlatform] = useState("");
  const [filterStatus, setFilterStatus] = useState<SocialPostStatus | "">("");
  const [filterStartDate, setFilterStartDate] = useState("");
  const [filterEndDate, setFilterEndDate] = useState("");
  const postsRequestIdRef = useRef(0);
  const imagesRequestIdRef = useRef(0);
  const socialImagesOwnerId = editingId ?? selectedId;
  const editingSocialPost = editingId === null
    ? undefined
    : posts.find((post) => post.id === editingId);
  const posterContextChanged = editingId !== null && (
    !editingSocialPost
    || form.platform !== editingSocialPost.platform
    || form.caption.trim() !== editingSocialPost.caption
  );

  const refreshPosts = useCallback(async () => {
    const requestId = ++postsRequestIdRef.current;
    const params = new URLSearchParams();
    if (datasetVersionId !== null) {
      params.set("dataset_version_id", String(datasetVersionId));
    }
    if (filterPlatform) params.set("platform", filterPlatform);
    if (filterStatus) params.set("status", filterStatus);
    if (filterStartDate) params.set("start_date", filterStartDate);
    if (filterEndDate) params.set("end_date", filterEndDate);
    setLoading(true);
    setLoadError("");
    try {
      const query = params.toString();
      const result = await apiRequest<ApiSocialPost[]>(
        query ? `/social-posts?${query}` : "/social-posts",
      );
      if (requestId === postsRequestIdRef.current) setPosts(result);
    } catch (error) {
      if (requestId === postsRequestIdRef.current) {
        setLoadError(error instanceof Error ? error.message : "Could not load social posts.");
      }
    } finally {
      if (requestId === postsRequestIdRef.current) setLoading(false);
    }
  }, [datasetVersionId, filterEndDate, filterPlatform, filterStartDate, filterStatus]);

  const refreshSocialPostImages = useCallback(async (postId: number) => {
    const requestId = ++imagesRequestIdRef.current;
    setSocialImagesPostId(postId);
    setSocialImagesLoading(true);
    setSocialImageError("");
    try {
      const result = await apiRequest<ApiSocialPostImage[]>(`/social-posts/${postId}/images`);
      if (requestId === imagesRequestIdRef.current) setSocialPostImages(result);
    } catch (error) {
      if (requestId === imagesRequestIdRef.current) {
        setSocialImageError(error instanceof Error ? error.message : "Could not load poster images.");
      }
    } finally {
      if (requestId === imagesRequestIdRef.current) setSocialImagesLoading(false);
    }
  }, []);

  useEffect(() => {
    const timer = window.setTimeout(() => void refreshPosts(), 0);
    return () => {
      window.clearTimeout(timer);
      postsRequestIdRef.current += 1;
    };
  }, [refreshPosts]);

  useEffect(() => {
    if (socialImagesOwnerId === null) {
      imagesRequestIdRef.current += 1;
      return;
    }
    const timer = window.setTimeout(
      () => void refreshSocialPostImages(socialImagesOwnerId),
      0,
    );
    return () => {
      window.clearTimeout(timer);
      imagesRequestIdRef.current += 1;
    };
  }, [refreshSocialPostImages, socialImagesOwnerId]);

  const hasActiveFilters = Boolean(
    filterPlatform || filterStatus || filterStartDate || filterEndDate,
  );
  const dateOrderedPosts = useMemo(
    () => [...posts].sort((first, second) => {
      const firstDate = first.planned_at === null ? Number.POSITIVE_INFINITY : Date.parse(first.planned_at);
      const secondDate = second.planned_at === null ? Number.POSITIVE_INFINITY : Date.parse(second.planned_at);
      return firstDate - secondDate || second.id - first.id;
    }),
    [posts],
  );
  const postsWithDate = dateOrderedPosts.filter((post) => post.planned_at !== null);
  const postsWithoutDate = dateOrderedPosts.filter((post) => post.planned_at === null);

  function resetForm() {
    setForm(initialSocialPostForm);
    setEditingId(null);
    setFormError("");
  }

  function editPost(post: ApiSocialPost) {
    if (
      socialImagesOwnerId === post.id
      && (socialImagesPostId !== post.id || socialImageError)
    ) {
      void refreshSocialPostImages(post.id);
    }
    const plannedAt = post.planned_at === null
      ? ""
      : toLocalDateTimeInput(post.planned_at);
    setForm({
      platform: post.platform,
      caption: post.caption,
      planned_at: plannedAt ?? "",
      status: post.status,
    });
    setEditingId(post.id);
    setSelectedId(post.id);
    setFormError(
      post.planned_at !== null && plannedAt === null
        ? "This post has an invalid planned date and time."
        : "",
    );
    setGeneratedCaption("");
    setGenerationError("");
    setTopic("");
    setTone("");
    setPosterTopic("");
    setSocialImageError("");
  }

  async function generatePoster() {
    if (editingId === null) return;
    const savedPost = posts.find((post) => post.id === editingId);
    if (
      !savedPost
      || form.platform !== savedPost.platform
      || form.caption.trim() !== savedPost.caption
    ) {
      setSocialImageError("Save the current platform and caption before generating a poster.");
      return;
    }

    setPosterAction("generate");
    setSocialImageError("");
    try {
      const image = await apiRequest<ApiSocialPostImage>(
        `/social-posts/${editingId}/images`,
        {
          method: "POST",
          body: JSON.stringify({ topic: posterTopic.trim() || null }),
        },
      );
      setSocialPostImages((current) => [
        image,
        ...current.filter((item) => item.id !== image.id),
      ]);
      setSocialImagesPostId(editingId);
      showToast("Poster generated. Select it to use it with this post.");
    } catch (error) {
      setSocialImageError(error instanceof Error ? error.message : "Could not generate a poster.");
    } finally {
      setPosterAction(null);
    }
  }

  async function selectPoster(image: ApiSocialPostImage) {
    setPosterAction(`select:${image.id}`);
    setSocialImageError("");
    try {
      const selected = await apiRequest<ApiSocialPostImage>(
        `/social-posts/${image.social_post_id}/images/${image.id}/select`,
        { method: "POST" },
      );
      setSocialPostImages((current) => current.map((item) => ({
        ...item,
        is_selected: item.id === selected.id,
      })));
      showToast("Poster selected for this social post.");
    } catch (error) {
      setSocialImageError(error instanceof Error ? error.message : "Could not select this poster.");
    } finally {
      setPosterAction(null);
    }
  }

  async function deletePoster(image: ApiSocialPostImage) {
    if (!window.confirm("Delete this generated poster?")) return;
    setPosterAction(`delete:${image.id}`);
    setSocialImageError("");
    try {
      await apiRequest<void>(
        `/social-posts/${image.social_post_id}/images/${image.id}`,
        { method: "DELETE" },
      );
      setSocialPostImages((current) => current.filter((item) => item.id !== image.id));
      showToast("Generated poster deleted.");
    } catch (error) {
      setSocialImageError(error instanceof Error ? error.message : "Could not delete this poster.");
    } finally {
      setPosterAction(null);
    }
  }

  async function generateCaption() {
    const cleanTopic = topic.trim();
    if (!cleanTopic) {
      setGenerationError("Enter a topic or post idea to generate a caption.");
      return;
    }

    setGeneratingCaption(true);
    setGenerationError("");
    setGeneratedCaption("");
    try {
      const request: {
        prompt: string;
        task: "social_caption";
        platform: string;
        tone?: ContentTone;
        dataset_version_id?: number;
      } = {
        prompt: cleanTopic,
        task: "social_caption",
        platform: form.platform,
      };
      if (tone) request.tone = tone;
      if (datasetVersionId !== null) {
        request.dataset_version_id = datasetVersionId;
      }
      const result = await apiRequest<GeneratedContentResponse>("/assistant/generate", {
        method: "POST",
        body: JSON.stringify(request),
        signal: AbortSignal.timeout(60_000),
      });
      const content = result.assistant_message.content.trim();
      if (!content) {
        setGenerationError("AI returned an empty caption. Please try again.");
        return;
      }
      setGeneratedCaption(content);
    } catch (error) {
      setGenerationError(error instanceof Error ? error.message : "Could not generate a caption.");
    } finally {
      setGeneratingCaption(false);
    }
  }

  function applyGeneratedCaption() {
    if (!generatedCaption) return;
    setForm((current) => ({ ...current, caption: generatedCaption }));
    setGeneratedCaption("");
    showToast("Generated caption added to the editor. Review it before saving.");
  }

  async function savePost(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const caption = form.caption.trim();
    if (!caption) {
      setFormError("Enter a caption before saving.");
      return;
    }
    const plannedDate = form.planned_at
      ? parseLocalDateTime(form.planned_at)
      : null;
    if (form.planned_at && plannedDate === null) {
      setFormError("Enter a complete, valid planned date and time.");
      return;
    }

    setSaving(true);
    setFormError("");
    try {
      const payload = {
        platform: form.platform,
        caption,
        planned_at: plannedDate?.toISOString() ?? null,
        status: form.status,
      };
      const saved = editingId === null
        ? await apiRequest<ApiSocialPost>("/social-posts", {
            method: "POST",
            body: JSON.stringify(payload),
          })
        : await apiRequest<ApiSocialPost>(`/social-posts/${editingId}`, {
            method: "PUT",
            body: JSON.stringify(payload),
          });
      setPosts((current) => [
        saved,
        ...current.filter((post) => post.id !== saved.id),
      ]);
      setSelectedId(saved.id);
      showToast(editingId === null ? "Social post saved" : "Social post updated");
      resetForm();
      await refreshPosts();
    } catch (error) {
      setFormError(error instanceof Error ? error.message : "Could not save this social post.");
    } finally {
      setSaving(false);
    }
  }

  async function deletePost(post: ApiSocialPost) {
    if (!window.confirm("Delete this social post?")) return;
    setDeletingId(post.id);
    setActionError("");
    try {
      await apiRequest<void>(`/social-posts/${post.id}`, { method: "DELETE" });
      setPosts((current) => current.filter((item) => item.id !== post.id));
      if (selectedId === post.id) {
        setSelectedId(null);
        setSocialPostImages([]);
        setSocialImagesPostId(null);
      }
      if (editingId === post.id) resetForm();
      showToast("Social post deleted");
    } catch (error) {
      setActionError(error instanceof Error ? error.message : "Could not delete this social post.");
    } finally {
      setDeletingId(null);
    }
  }

  function renderSocialPost(post: ApiSocialPost) {
    const isSelected = selectedId === post.id;
    return (
      <article className="social-post-item" key={post.id}>
        <div className="social-post-header">
          <div>
            <span className={`social-post-status ${post.status}`}>{post.status}</span>
            <strong>{post.platform}</strong>
          </div>
          <time>{formatSocialPostDate(post.planned_at)}</time>
        </div>
        <p className="social-post-preview">{post.caption}</p>
        <div className="social-post-actions">
          <button
            className="secondary-button"
            type="button"
            aria-expanded={isSelected}
            onClick={() => setSelectedId(isSelected ? null : post.id)}
          >
            {isSelected ? "Hide details" : "View details"}
          </button>
          <button className="icon-button" type="button" aria-label={`Edit post for ${post.platform}`} onClick={() => editPost(post)}>
            <Pencil size={14} />
          </button>
          <button
            className="icon-button"
            type="button"
            aria-label={`Delete post for ${post.platform}`}
            onClick={() => void deletePost(post)}
            disabled={deletingId === post.id}
          >
            {deletingId === post.id ? <span className="button-spinner" /> : <Trash2 size={14} />}
          </button>
        </div>
        {isSelected && (
          <div className="social-post-details">
            <h3>Post details</h3>
            <p>{post.caption}</p>
            <dl>
              <div><dt>Platform</dt><dd>{post.platform}</dd></div>
              <div><dt>Status</dt><dd>{post.status}</dd></div>
              <div><dt>Planned for</dt><dd>{formatSocialPostDate(post.planned_at)}</dd></div>
              <div><dt>Created</dt><dd>{formatSocialPostDate(post.created_at)}</dd></div>
              <div><dt>Updated</dt><dd>{formatSocialPostDate(post.updated_at)}</dd></div>
            </dl>
            {socialImagesPostId === post.id && socialPostImages.some((image) => image.is_selected) && (
              <div className="social-post-selected-poster">
                <h4>Selected poster</h4>
                {socialPostImages.filter((image) => image.is_selected).map((image) => (
                  <NextImage
                    key={image.id}
                    src={`${API_BASE}/social-posts/${post.id}/images/${image.id}`}
                    alt={`Selected poster for ${post.platform} social post`}
                    width={image.width ?? 1024}
                    height={image.height ?? 768}
                    unoptimized
                  />
                ))}
              </div>
            )}
            <div className="social-post-poster-cta">
              <div>
                <strong>AI poster</strong>
                {socialImagesLoading || socialImagesPostId !== post.id ? (
                  <p>Checking saved posters…</p>
                ) : socialImageError ? (
                  <p>Could not load poster status. Open poster options to retry.</p>
                ) : socialImagesPostId === post.id && socialPostImages.length === 0 ? (
                  <p>No poster yet. Generate one to add a visual to this post.</p>
                ) : (
                  <p>Generate or manage poster options for this post.</p>
                )}
              </div>
              <button
                className="secondary-button"
                type="button"
                onClick={() => editPost(post)}
              >
                <ImagePlus size={14} />Generate Poster
              </button>
            </div>
          </div>
        )}
      </article>
    );
  }

  return (
    <>
      <PageHeading
        title="Social Planner"
        subtitle="Plan and manage social posts for your business."
      />
      <div className="campaign-layout social-planner-layout">
        <form className="card offer-form social-post-form" onSubmit={(event) => void savePost(event)}>
          <div className="card-heading">
            <div>
              <h2>{editingId === null ? "Create a post" : "Edit post"}</h2>
              <p>Save drafts or add a planned date. Posts are not published automatically.</p>
            </div>
            <CalendarDays size={19} />
          </div>
          <label>
            <span>Platform</span>
            <select
              aria-label="Platform"
              value={form.platform}
              onChange={(event) => {
                setForm((current) => ({ ...current, platform: event.target.value }));
                setGeneratedCaption("");
                setGenerationError("");
              }}
            >
              {socialPlatforms.map((platform) => <option key={platform}>{platform}</option>)}
            </select>
          </label>
          <div className="social-caption-generator">
            <label>
              <span>Topic or post idea</span>
              <textarea
                aria-label="Topic or post idea"
                maxLength={4000}
                value={topic}
                onChange={(event) => {
                  setTopic(event.target.value);
                  setGeneratedCaption("");
                  setGenerationError("");
                }}
                placeholder="What should this post be about?"
                rows={2}
              />
            </label>
            <label>
              <span>Tone or style <small>(optional)</small></span>
              <select
                aria-label="Tone or style"
                value={tone}
                onChange={(event) => {
                  setTone(event.target.value as ContentTone | "");
                  setGeneratedCaption("");
                  setGenerationError("");
                }}
              >
                <option value="">Default (Friendly)</option>
                {contentTones.map((option) => <option key={option}>{option}</option>)}
              </select>
            </label>
            <button
              className="secondary-button social-generate-button"
              type="button"
              onClick={() => void generateCaption()}
              disabled={generatingCaption || saving}
            >
              {generatingCaption
                ? <><span className="button-spinner" />Generating…</>
                : <><WandSparkles size={15} />Generate with AI</>}
            </button>
            {generationError && <div className="social-post-error" role="alert">{generationError}</div>}
            {generatedCaption && (
              <div className="social-generated-caption">
                <div>
                  <strong>Generated caption · {form.platform}</strong>
                  <p>{generatedCaption}</p>
                </div>
                <button className="secondary-button" type="button" onClick={applyGeneratedCaption}>
                  {form.caption.trim() ? "Replace caption with generated" : "Use generated caption"}
                </button>
              </div>
            )}
          </div>
          <label>
            <span>Caption</span>
            <textarea
              aria-label="Caption"
              required
              value={form.caption}
              onChange={(event) => setForm((current) => ({ ...current, caption: event.target.value }))}
              placeholder="Write the post caption…"
              rows={5}
            />
          </label>
          {editingId === null && (
            <div className="social-poster-discovery" role="note">
              <ImagePlus size={16} aria-hidden="true" />
              <div>
                <p>Want a visual for your post? Save your caption first, then generate an AI poster for your social media post.</p>
                <span>Poster generation is available after saving the post.</span>
              </div>
            </div>
          )}
          <label>
            <span>Planned date and time <small>(optional)</small></span>
            <input
              aria-label="Planned date and time"
              type="datetime-local"
              value={form.planned_at}
              onChange={(event) => setForm((current) => ({ ...current, planned_at: event.target.value }))}
            />
          </label>
          <label>
            <span>Status</span>
            <select
              aria-label="Status"
              value={form.status}
              onChange={(event) => setForm((current) => ({
                ...current,
                status: event.target.value as SocialPostStatus,
              }))}
            >
              <option value="draft">Draft</option>
              <option value="planned">Planned</option>
            </select>
          </label>
          {editingId !== null && (
            <section className="social-poster-editor" aria-labelledby="social-poster-heading">
              <div>
                <h3 id="social-poster-heading">Optional AI poster</h3>
                <p>Generate a visual with Cloudflare Workers AI, then choose which version to keep with this post.</p>
              </div>
              <label>
                <span>Poster topic <small>(optional; defaults to caption)</small></span>
                <textarea
                  aria-label="Poster topic"
                  maxLength={500}
                  rows={2}
                  value={posterTopic}
                  onChange={(event) => setPosterTopic(event.target.value)}
                  placeholder="Describe the idea or visual subject"
                />
              </label>
              <button
                className="secondary-button"
                type="button"
                onClick={() => void generatePoster()}
                disabled={posterAction !== null || saving || socialImagesLoading || posterContextChanged}
              >
                {posterAction === "generate"
                  ? <><span className="button-spinner" aria-hidden="true" />Generating poster…</>
                  : <><ImagePlus size={15} />{socialPostImages.length ? "Regenerate poster" : "Generate poster"}</>}
              </button>
              {posterContextChanged && <p className="social-poster-hint">Save platform or caption changes before generating a poster.</p>}
              {socialImagesLoading && socialImagesPostId === editingId && (
                <div className="campaign-image-loading" role="status">
                  <span className="button-spinner" aria-hidden="true" />Loading saved posters…
                </div>
              )}
              {socialImageError && <div className="social-post-error" role="alert">{socialImageError}</div>}
              {!socialImagesLoading && socialImagesPostId === editingId && socialPostImages.length === 0 && !socialImageError && (
                <div className="campaign-image-empty">
                  <ImagePlus size={24} aria-hidden="true" />
                  <strong>No poster generated</strong>
                  <span>Text-only posts remain available. Posters are optional and are not published.</span>
                </div>
              )}
              {socialImagesPostId === editingId && socialPostImages.length > 0 && (
                <div className="social-poster-gallery">
                  {socialPostImages.map((image) => (
                    <article className="social-poster-card" key={image.id}>
                      <NextImage
                        src={`${API_BASE}/social-posts/${editingId}/images/${image.id}`}
                        alt={`Generated poster variant ${image.id} for ${form.platform}`}
                        width={image.width ?? 1024}
                        height={image.height ?? 768}
                        loading="lazy"
                        unoptimized
                      />
                      <div className="campaign-image-meta">
                        <span>{image.is_selected ? "Selected poster" : "Generated variant"}</span>
                        <time dateTime={image.created_at}>{new Date(image.created_at).toLocaleString()}</time>
                      </div>
                      <div className="campaign-image-actions">
                        <button
                          className="secondary-button"
                          type="button"
                          onClick={() => void selectPoster(image)}
                          disabled={image.is_selected || posterAction !== null}
                        >
                          {posterAction === `select:${image.id}` ? <span className="button-spinner" aria-hidden="true" /> : <Check size={14} />}
                          {image.is_selected ? "Selected" : "Use this poster"}
                        </button>
                        <button
                          className="secondary-button campaign-image-delete"
                          type="button"
                          onClick={() => void deletePoster(image)}
                          disabled={posterAction !== null}
                          aria-label={`Delete poster ${image.id}`}
                        >
                          {posterAction === `delete:${image.id}` ? <span className="button-spinner" aria-hidden="true" /> : <Trash2 size={14} />}
                          Delete
                        </button>
                      </div>
                    </article>
                  ))}
                </div>
              )}
            </section>
          )}
          {formError && <div className="social-post-error" role="alert">{formError}</div>}
          <div className="social-post-form-actions">
            <button className="primary-button" type="submit" disabled={saving}>
              {saving ? <><span className="button-spinner" />Saving…</> : <><Plus size={16} />{editingId === null ? "Save post" : "Update post"}</>}
            </button>
            {editingId !== null && (
              <button className="secondary-button" type="button" onClick={resetForm} disabled={saving}>
                Cancel edit
              </button>
            )}
          </div>
        </form>

        <section className="card social-posts-card" aria-labelledby="social-posts-heading">
          <div className="card-heading">
            <div>
              <h2 id="social-posts-heading">Your posts</h2>
              <p>Saved planner content for this workspace</p>
            </div>
            <button
              className="secondary-button"
              type="button"
              onClick={() => void refreshPosts()}
              disabled={loading}
            >
              <RefreshCw size={14} />Refresh
            </button>
          </div>
          <div className="social-post-filters" aria-label="Filter social posts">
            <label>
              <span>Platform</span>
              <select
                aria-label="Filter by platform"
                value={filterPlatform}
                onChange={(event) => setFilterPlatform(event.target.value)}
              >
                <option value="">All platforms</option>
                {socialPlatforms.map((platform) => <option key={platform}>{platform}</option>)}
              </select>
            </label>
            <label>
              <span>Status</span>
              <select
                aria-label="Filter by status"
                value={filterStatus}
                onChange={(event) => setFilterStatus(event.target.value as SocialPostStatus | "")}
              >
                <option value="">All statuses</option>
                <option value="draft">Draft</option>
                <option value="planned">Planned</option>
              </select>
            </label>
            <label>
              <span>Start date</span>
              <input
                aria-label="Filter start date"
                type="date"
                value={filterStartDate}
                onChange={(event) => setFilterStartDate(event.target.value)}
              />
            </label>
            <label>
              <span>End date</span>
              <input
                aria-label="Filter end date"
                type="date"
                value={filterEndDate}
                onChange={(event) => setFilterEndDate(event.target.value)}
              />
            </label>
            <button
              className="secondary-button social-filter-reset"
              type="button"
              onClick={() => {
                setFilterPlatform("");
                setFilterStatus("");
                setFilterStartDate("");
                setFilterEndDate("");
              }}
              disabled={!hasActiveFilters}
            >
              Clear filters
            </button>
          </div>
          {loadError && (
            <div className="social-post-error" role="alert">
              <span>{loadError}</span>
              <button className="secondary-button" type="button" onClick={() => void refreshPosts()} disabled={loading}>
                Retry
              </button>
            </div>
          )}
          {actionError && <div className="social-post-error" role="alert">{actionError}</div>}
          {loading && posts.length === 0 && <div className="social-post-state" role="status">Loading posts…</div>}
          {!loading && !loadError && posts.length === 0 && (
            <div className="social-post-state">
              {hasActiveFilters ? "No social posts match these filters." : "No social posts yet. Create a post to start planning."}
            </div>
          )}
          {posts.length > 0 && (
            <div className="social-post-groups">
              {postsWithDate.length > 0 && (
                <section aria-labelledby="dated-posts-heading">
                  <h3 id="dated-posts-heading" className="social-post-group-heading">Posts by planned date</h3>
                  <div className="social-post-list">{postsWithDate.map(renderSocialPost)}</div>
                </section>
              )}
              {postsWithoutDate.length > 0 && (
                <section aria-labelledby="undated-posts-heading">
                  <h3 id="undated-posts-heading" className="social-post-group-heading">Posts without a planned date</h3>
                  <div className="social-post-list">{postsWithoutDate.map(renderSocialPost)}</div>
                </section>
              )}
            </div>
          )}
        </section>
      </div>
    </>
  );
}

const initialCampaignForm: CampaignFormState = {
  campaign_name: "",
  business_or_product: "",
  objective: "Increase awareness",
  target_audience: "",
  occasion: "",
  platform: "Instagram",
  budget: "0",
  tone: "Friendly",
  audience_customer_ids: [],
  audience_lead_ids: [],
};

const campaignPlatforms: CampaignPlatform[] = [
  "Instagram", "Facebook", "LinkedIn", "WhatsApp", "Email", "Website", "X", "TikTok", "Other",
];
const campaignTones: CampaignTone[] = [
  "Professional", "Friendly", "Persuasive", "Playful", "Empathetic", "Authoritative",
];

function isCampaignCreative(value: unknown): value is CampaignCreative {
  if (typeof value !== "object" || value === null) return false;
  const record = value as Record<string, unknown>;
  const isStringArray = (item: unknown) =>
    Array.isArray(item) && item.every((entry) => typeof entry === "string");
  return isStringArray(record.headlines)
    && typeof record.marketing_copy === "string"
    && isStringArray(record.calls_to_action)
    && isStringArray(record.hashtags)
    && typeof record.target_audience_suggestion === "string"
    && typeof record.strategy === "string";
}

function parseCampaignCreative(content: string | null): CampaignCreative | null {
  if (!content) return null;
  try {
    const parsed: unknown = JSON.parse(content);
    return isCampaignCreative(parsed) ? parsed : null;
  } catch {
    return null;
  }
}

export function CampaignsScreen({
  showToast,
  datasetVersionId = null,
}: {
  showToast: (text: string) => void;
  datasetVersionId?: number | null;
}) {
  const [form, setForm] = useState<CampaignFormState>(initialCampaignForm);
  const [audienceCustomers, setAudienceCustomers] = useState<FollowUpCustomer[]>([]);
  const [audienceLeads, setAudienceLeads] = useState<ApiLead[]>([]);
  const [audienceDatasetVersionId, setAudienceDatasetVersionId] = useState<number | null>(null);
  const [audienceError, setAudienceError] = useState("");
  const [campaigns, setCampaigns] = useState<ApiCampaign[]>([]);
  const [selectedCampaign, setSelectedCampaign] = useState<ApiCampaign | null>(null);
  const [creative, setCreative] = useState<CampaignCreative | null>(null);
  const [model, setModel] = useState("");
  const [busy, setBusy] = useState<"generate" | "regenerate" | null>(null);
  const [error, setError] = useState("");
  const [historyError, setHistoryError] = useState("");
  const [historyLoading, setHistoryLoading] = useState(false);
  const [campaignImages, setCampaignImages] = useState<CampaignImage[]>([]);
  const [imageGalleryCampaignId, setImageGalleryCampaignId] = useState<number | null>(null);
  const [imagesLoading, setImagesLoading] = useState(false);
  const [imageError, setImageError] = useState("");
  const [imageNotice, setImageNotice] = useState("");
  const [creativeDirection, setCreativeDirection] = useState("");
  const [imageAction, setImageAction] = useState<string | null>(null);
  const imageRequestIdRef = useRef(0);
  const selectedCampaignIdRef = useRef<number | null>(null);
  const [campaignActionId, setCampaignActionId] = useState<number | null>(null);

  useEffect(() => {
    let cancelled = false;
    selectedCampaignIdRef.current = null;
    if (datasetVersionId === null) return () => {
      cancelled = true;
    };

    Promise.all([
      apiRequest<FollowUpCustomer[]>(
        `/customers?dataset_version_id=${datasetVersionId}&demo=false&limit=500`,
      ),
      apiRequest<ApiLead[]>(
        `/leads?dataset_version_id=${datasetVersionId}&demo=false&limit=500`,
      ),
    ])
      .then(([customers, leads]) => {
        if (cancelled) return;
        setAudienceCustomers(customers.filter((customer) => !customer.is_demo));
        setAudienceLeads(leads.filter((lead) => !lead.is_demo && !lead.is_training_sample));
        setAudienceDatasetVersionId(datasetVersionId);
        setForm((current) => ({
          ...current,
          audience_customer_ids: [],
          audience_lead_ids: [],
        }));
        setAudienceError("");
      })
      .catch((requestError: unknown) => {
        if (!cancelled) {
          setAudienceCustomers([]);
          setAudienceLeads([]);
          setAudienceDatasetVersionId(datasetVersionId);
          setAudienceError(
            requestError instanceof Error
              ? requestError.message
              : "Could not load active-dataset campaign audiences.",
          );
        }
      });

    return () => {
      cancelled = true;
    };
  }, [datasetVersionId]);

  const audienceIsCurrent = audienceDatasetVersionId === datasetVersionId;
  const currentAudienceCustomers = audienceIsCurrent ? audienceCustomers : [];
  const currentAudienceLeads = audienceIsCurrent ? audienceLeads : [];
  const isAudienceLoading = datasetVersionId !== null
    && !audienceIsCurrent;

  const refreshCampaigns = useCallback(async () => {
    setHistoryLoading(true);
    try {
      const datasetQuery = datasetVersionId === null
        ? ""
        : `&dataset_version_id=${datasetVersionId}`;
      setCampaigns(await apiRequest<ApiCampaign[]>(
        `/campaigns?demo=false&limit=100${datasetQuery}`,
      ));
      setHistoryError("");
    } catch (requestError) {
      setHistoryError(
        requestError instanceof Error ? requestError.message : "Could not load campaign history.",
      );
    } finally {
      setHistoryLoading(false);
    }
  }, [datasetVersionId]);

  const refreshCampaignImages = useCallback(async (campaignId: number): Promise<boolean> => {
    if (selectedCampaignIdRef.current !== campaignId) return false;
    const requestId = ++imageRequestIdRef.current;
    setImagesLoading(true);
    setImageError("");
    try {
      const records = await apiRequest<CampaignImage[]>(
        `/campaigns/${campaignId}/images`,
      );
      if (
        requestId !== imageRequestIdRef.current
        || selectedCampaignIdRef.current !== campaignId
      ) return false;
      setCampaignImages(records);
      setImageGalleryCampaignId(campaignId);
      return true;
    } catch (requestError) {
      if (
        requestId === imageRequestIdRef.current
        && selectedCampaignIdRef.current === campaignId
      ) {
        setImageError(campaignImageErrorMessage(
          requestError,
          "Could not load campaign images.",
        ));
      }
      return false;
    } finally {
      if (
        requestId === imageRequestIdRef.current
        && selectedCampaignIdRef.current === campaignId
      ) {
        setImagesLoading(false);
      }
    }
  }, []);

  useEffect(() => {
    const timer = window.setTimeout(() => void refreshCampaigns(), 0);
    return () => window.clearTimeout(timer);
  }, [refreshCampaigns]);

  const selectedCampaignId = selectedCampaign?.id ?? null;
  useEffect(() => {
    if (selectedCampaignId === null) return;
    const timer = window.setTimeout(
      () => void refreshCampaignImages(selectedCampaignId),
      0,
    );
    return () => {
      window.clearTimeout(timer);
      imageRequestIdRef.current += 1;
    };
  }, [selectedCampaignId, refreshCampaignImages]);

  function showCampaign(result: CampaignGenerationResponse) {
    selectedCampaignIdRef.current = result.campaign.id;
    imageRequestIdRef.current += 1;
    setCampaignImages([]);
    setImageGalleryCampaignId(null);
    setImageError("");
    setImageNotice("");
    setCreativeDirection("");
    setSelectedCampaign(result.campaign);
    setCreative(result.generated_content);
    setModel(result.model);
    setCampaigns((current) => [
      result.campaign,
      ...current.filter((campaign) => campaign.id !== result.campaign.id),
    ]);
  }

  function selectCampaign(campaign: ApiCampaign) {
    selectedCampaignIdRef.current = campaign.id;
    imageRequestIdRef.current += 1;
    setCampaignImages([]);
    setImageGalleryCampaignId(null);
    setImageError("");
    setImageNotice("");
    setCreativeDirection("");
    setSelectedCampaign(campaign);
    setCreative(parseCampaignCreative(campaign.content));
    setModel("");
    if (campaign.generation_metadata) {
      const generationMetadata = { ...campaign.generation_metadata };
      delete generationMetadata.performance_metrics;
      setForm({
        ...generationMetadata,
        budget: String(generationMetadata.budget),
        audience_customer_ids: generationMetadata.audience_customer_ids ?? [],
        audience_lead_ids: generationMetadata.audience_lead_ids ?? [],
      });
    }
    setError("");
  }

  async function toggleCampaignStatus(campaign: ApiCampaign) {
    const status = campaign.status === "active" ? "paused" : "active";
    setCampaignActionId(campaign.id);
    try {
      const updated = await apiRequest<ApiCampaign>(`/campaigns/${campaign.id}`, {
        method: "PATCH",
        body: JSON.stringify({ status }),
      });
      setCampaigns((current) => current.map((item) => item.id === campaign.id ? updated : item));
      setSelectedCampaign((current) => current?.id === campaign.id ? updated : current);
      showToast(status === "active" ? "Campaign activated" : "Campaign paused");
    } catch (requestError) {
      showToast(requestError instanceof Error ? requestError.message : "Could not update campaign status");
    } finally {
      setCampaignActionId(null);
    }
  }

  async function deleteCampaign(campaign: ApiCampaign) {
    if (!window.confirm(`Delete ${campaign.name}?`)) return;
    setCampaignActionId(campaign.id);
    try {
      await apiRequest<void>(`/campaigns/${campaign.id}`, { method: "DELETE" });
      setCampaigns((current) => current.filter((item) => item.id !== campaign.id));
      if (selectedCampaignIdRef.current === campaign.id) {
        selectedCampaignIdRef.current = null;
        imageRequestIdRef.current += 1;
        setSelectedCampaign(null);
        setCreative(null);
        setCampaignImages([]);
        setImageGalleryCampaignId(null);
      }
      showToast("Campaign deleted");
    } catch (requestError) {
      showToast(requestError instanceof Error ? requestError.message : "Could not delete campaign");
    } finally {
      setCampaignActionId(null);
    }
  }

  async function generateCampaignImage() {
    const campaignId = selectedCampaign?.id;
    if (campaignId === undefined || campaignId === null) return;
    setImageAction("generate");
    setImageError("");
    setImageNotice("");
    try {
      await apiRequest<CampaignImage>(`/campaigns/${campaignId}/images`, {
        method: "POST",
        body: JSON.stringify({
          creative_direction: creativeDirection.trim() || null,
        }),
      });
      if (selectedCampaignIdRef.current !== campaignId) return;
      const refreshed = await refreshCampaignImages(campaignId);
      if (refreshed && selectedCampaignIdRef.current === campaignId) {
        setImageNotice("Image generated and added to this campaign.");
      }
    } catch (requestError) {
      if (selectedCampaignIdRef.current === campaignId) {
        setImageError(campaignImageErrorMessage(
          requestError,
          "Image generation failed. Please try again.",
        ));
      }
    } finally {
      setImageAction(null);
    }
  }

  async function regenerateCampaignImage(image: CampaignImage) {
    const campaignId = selectedCampaign?.id;
    if (campaignId === undefined || campaignId === null) return;
    setImageAction(`regenerate:${image.id}`);
    setImageError("");
    setImageNotice("");
    try {
      await apiRequest<CampaignImage>(
        `/campaigns/${campaignId}/images/${image.id}/regenerate`,
        {
          method: "POST",
          body: JSON.stringify({
            creative_direction: creativeDirection.trim() || null,
          }),
        },
      );
      if (selectedCampaignIdRef.current !== campaignId) return;
      const refreshed = await refreshCampaignImages(campaignId);
      if (refreshed && selectedCampaignIdRef.current === campaignId) {
        setImageNotice("A new image variant was added. Existing images were kept.");
      }
    } catch (requestError) {
      if (selectedCampaignIdRef.current === campaignId) {
        setImageError(campaignImageErrorMessage(
          requestError,
          "Could not regenerate this campaign image.",
        ));
      }
    } finally {
      setImageAction(null);
    }
  }

  async function downloadCampaignImage(image: CampaignImage) {
    const campaignId = selectedCampaign?.id;
    if (campaignId === undefined || campaignId === null) return;
    setImageAction(`download:${image.id}`);
    setImageError("");
    setImageNotice("");
    try {
      const blob = await apiBinaryRequest(
        `/campaigns/${campaignId}/images/${image.id}/download`,
      );
      if (selectedCampaignIdRef.current !== campaignId) return;
      const extension = image.mime_type === "image/png"
        ? "png"
        : image.mime_type === "image/webp" ? "webp" : "jpg";
      const objectUrl = URL.createObjectURL(blob);
      const link = document.createElement("a");
      link.href = objectUrl;
      link.download = `campaign-image-${image.id}.${extension}`;
      document.body.append(link);
      link.click();
      link.remove();
      window.setTimeout(() => URL.revokeObjectURL(objectUrl), 0);
      setImageNotice("Image download started.");
    } catch (requestError) {
      if (selectedCampaignIdRef.current === campaignId) {
        setImageError(campaignImageErrorMessage(
          requestError,
          "Could not download this campaign image.",
        ));
      }
    } finally {
      setImageAction(null);
    }
  }

  async function deleteCampaignImage(image: CampaignImage) {
    const campaignId = selectedCampaign?.id;
    if (campaignId === undefined || campaignId === null) return;
    if (!window.confirm("Delete this campaign image? This cannot be undone.")) return;
    setImageAction(`delete:${image.id}`);
    setImageError("");
    setImageNotice("");
    try {
      await apiRequest<void>(
        `/campaigns/${campaignId}/images/${image.id}`,
        { method: "DELETE" },
      );
      if (selectedCampaignIdRef.current !== campaignId) return;
      const refreshed = await refreshCampaignImages(campaignId);
      if (refreshed && selectedCampaignIdRef.current === campaignId) {
        setImageNotice("Campaign image deleted.");
      }
    } catch (requestError) {
      if (selectedCampaignIdRef.current === campaignId) {
        setImageError(campaignImageErrorMessage(
          requestError,
          "Could not delete this campaign image.",
        ));
      }
    } finally {
      setImageAction(null);
    }
  }

  async function generate(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const budget = Number(form.budget);
    if (!Number.isFinite(budget) || budget < 0) {
      setError("Enter a valid non-negative campaign budget.");
      return;
    }
    setBusy("generate");
    setError("");
    try {
      const result = await apiRequest<CampaignGenerationResponse>("/campaigns/generate", {
        method: "POST",
        body: JSON.stringify({
          ...form,
          budget,
          ...(datasetVersionId !== null
            ? { dataset_version_id: datasetVersionId }
            : {}),
        }),
        signal: AbortSignal.timeout(90_000),
      });
      showCampaign(result);
      showToast("Campaign draft saved for review");
      await refreshCampaigns();
    } catch (requestError) {
      setError(requestError instanceof Error ? requestError.message : "Campaign generation failed.");
    } finally {
      setBusy(null);
    }
  }

  async function regenerate() {
    if (!selectedCampaign || selectedCampaign.status !== "draft" || selectedCampaign.approved) return;
    setBusy("regenerate");
    setError("");
    try {
      const result = await apiRequest<CampaignGenerationResponse>(
        `/campaigns/${selectedCampaign.id}/regenerate`,
        { method: "POST", signal: AbortSignal.timeout(90_000) },
      );
      showCampaign(result);
      showToast("Campaign draft regenerated for review");
      await refreshCampaigns();
    } catch (requestError) {
      setError(requestError instanceof Error ? requestError.message : "Campaign regeneration failed.");
    } finally {
      setBusy(null);
    }
  }

  async function copyCampaignCopy() {
    if (!creative) return;
    try {
      await navigator.clipboard.writeText(creative.marketing_copy);
      showToast("Campaign copy copied to clipboard");
    } catch {
      setError("Could not access the clipboard. Select and copy the campaign copy manually.");
    }
  }

  const selectedAudienceLabels = selectedCampaign
    ? [
        ...(selectedCampaign.generation_metadata?.audience_customer_ids ?? []).map((id) => {
          const customer = currentAudienceCustomers.find((record) => record.id === id);
          return `Customer: ${customer?.name ?? `#${id}`}`;
        }),
        ...(selectedCampaign.generation_metadata?.audience_lead_ids ?? []).map((id) => {
          const lead = currentAudienceLeads.find((record) => record.id === id);
          return `Lead: ${lead?.name ?? `#${id}`}`;
        }),
      ]
    : [];

  return (
    <>
      <PageHeading title="Campaigns" subtitle="Generate with Groq AI, then review every draft before use." />
      <div className="campaign-layout">
        <form className="card offer-form" onSubmit={(event) => void generate(event)}>
          <div className="card-heading"><div><h2>Campaign brief</h2><p>Generated with Groq and saved as a draft</p></div><WandSparkles size={19} /></div>
          <label><span>Campaign name</span><input required maxLength={160} value={form.campaign_name} onChange={(event) => setForm({ ...form, campaign_name: event.target.value })} placeholder="Spring studio launch" /></label>
          <label><span>Business, product or service</span><input required maxLength={500} value={form.business_or_product} onChange={(event) => setForm({ ...form, business_or_product: event.target.value })} placeholder="What are you promoting? Include verified facts only." /></label>
          <label><span>Marketing objective</span><select value={form.objective} onChange={(event) => setForm({ ...form, objective: event.target.value })}><option>Increase awareness</option><option>Generate leads</option><option>Retain customers</option><option>Promote a product</option><option>Drive engagement</option></select></label>
          <label><span>Target audience</span><input required maxLength={300} value={form.target_audience} onChange={(event) => setForm({ ...form, target_audience: event.target.value })} placeholder="Returning customers in your local area" /></label>
          <fieldset className="campaign-audience-picker">
            <legend>Link active-dataset audience records (optional)</legend>
            {isAudienceLoading && <p>Loading active-dataset leads and customers…</p>}
            {audienceIsCurrent && audienceError && <p className="assistant-error" role="alert">{audienceError}</p>}
            {datasetVersionId === null && (
              <p>No active dataset is available to link campaign audience records.</p>
            )}
            {!isAudienceLoading && datasetVersionId !== null && (
              <div className="campaign-audience-options">
                {currentAudienceCustomers.map((customer) => (
                  <label key={`customer-${customer.id}`}>
                    <input
                      type="checkbox"
                      checked={form.audience_customer_ids.includes(customer.id)}
                      onChange={(event) => setForm((current) => ({
                        ...current,
                        audience_customer_ids: event.target.checked
                          ? [...current.audience_customer_ids, customer.id]
                          : current.audience_customer_ids.filter((id) => id !== customer.id),
                      }))}
                    />
                    Customer · {customer.name}
                  </label>
                ))}
                {currentAudienceLeads.map((lead) => (
                  <label key={`lead-${lead.id}`}>
                    <input
                      type="checkbox"
                      checked={form.audience_lead_ids.includes(lead.id)}
                      onChange={(event) => setForm((current) => ({
                        ...current,
                        audience_lead_ids: event.target.checked
                          ? [...current.audience_lead_ids, lead.id]
                          : current.audience_lead_ids.filter((id) => id !== lead.id),
                      }))}
                    />
                    Lead · {lead.name}
                  </label>
                ))}
                {currentAudienceCustomers.length === 0 && currentAudienceLeads.length === 0 && !(audienceIsCurrent && audienceError) && (
                  <p>No real customers or leads are available in the active dataset.</p>
                )}
              </div>
            )}
          </fieldset>
          <label><span>Occasion</span><input required maxLength={120} value={form.occasion} onChange={(event) => setForm({ ...form, occasion: event.target.value })} placeholder="Season, event or launch moment" /></label>
          <div className="form-row">
            <label><span>Budget (currency not specified)</span><input min="0" step="any" type="number" value={form.budget} onChange={(event) => setForm({ ...form, budget: event.target.value })} /></label>
            <label><span>Platform</span><select value={form.platform} onChange={(event) => setForm({ ...form, platform: event.target.value as CampaignPlatform })}>{campaignPlatforms.map((platform) => <option key={platform}>{platform}</option>)}</select></label>
          </div>
          <label><span>Preferred tone</span><select value={form.tone} onChange={(event) => setForm({ ...form, tone: event.target.value as CampaignTone })}>{campaignTones.map((tone) => <option key={tone}>{tone}</option>)}</select></label>
          <button
            className="primary-button"
            type="submit"
            disabled={busy !== null || isAudienceLoading}
          >
            {busy ? <><span className="button-spinner" />{busy === "regenerate" ? "Regenerating…" : "Generating…"}</> : <><WandSparkles size={16} />Generate campaign</>}
          </button>
        </form>
        <div className="campaign-results">
          <div className="card validation-card">
            <div className="card-heading"><div><h2>Review checklist</h2><p>Campaigns are never published or sent automatically</p></div></div>
            <ValidationItem pass label="Audience brief provided" />
            <ValidationItem pass label="Unsupported offer claims screened" />
            <ValidationItem label="Owner review required before use" />
          </div>
          <div className="card draft-card">
            <div className="card-heading">
              <div><h2>Campaign draft</h2><p>{selectedCampaign ? `${selectedCampaign.platform} · ${selectedCampaign.status} · ${selectedCampaign.approved ? "Approved" : "Review required"}` : "Generated copy and strategy"}</p></div>
              {creative && <button className="secondary-button campaign-copy-button" type="button" onClick={() => void copyCampaignCopy()}><Copy size={14} />Copy marketing copy</button>}
            </div>
            {error && <div className="assistant-error campaign-error" role="alert"><CircleAlert size={16} /><span>{error}</span></div>}
            {selectedCampaign && creative ? (
              <>
                <div className="campaign-draft-body">
                  <section className="campaign-creative-section">
                    <h3>Headline ideas</h3>
                    <ul>{creative.headlines.map((headline) => <li key={headline}>{headline}</li>)}</ul>
                  </section>
                  <section className="campaign-creative-section">
                    <h3>Marketing copy</h3>
                    <p className="campaign-copy-text">{creative.marketing_copy}</p>
                  </section>
                  <section className="campaign-creative-section">
                    <h3>Calls to action</h3>
                    <ul>{creative.calls_to_action.map((callToAction) => <li key={callToAction}>{callToAction}</li>)}</ul>
                  </section>
                  <section className="campaign-creative-section">
                    <h3>Hashtags</h3>
                    <div className="campaign-hashtags">{creative.hashtags.map((hashtag) => <span key={hashtag}>{hashtag}</span>)}</div>
                  </section>
                  <section className="campaign-strategy-grid">
                    <div><h3>Audience suggestion</h3><p>{creative.target_audience_suggestion}</p></div>
                    <div><h3>Strategy</h3><p>{creative.strategy}</p></div>
                  </section>
                  <section className="campaign-creative-section">
                    <h3>Linked audience records</h3>
                    {selectedAudienceLabels.length > 0
                      ? <ul>{selectedAudienceLabels.map((label) => <li key={label}>{label}</li>)}</ul>
                      : <p>No individual records linked; campaign remains a draft.</p>}
                  </section>
                </div>
                <div className="campaign-draft-footer">
                  <span>{model ? `Generated with ${model} · ` : ""}Saved as an unapproved draft</span>
                  <button className="secondary-button" type="button" onClick={() => void regenerate()} disabled={busy !== null || selectedCampaign.status !== "draft" || selectedCampaign.approved}>
                    <RefreshCw size={14} />Regenerate
                  </button>
                </div>
              </>
            ) : selectedCampaign ? (
              <div className="empty-state campaign-no-creative"><Megaphone size={28} /><strong>No structured creative available</strong><span>This saved campaign was not generated by the campaign assistant.</span></div>
            ) : (
              <div className="empty-state campaign-no-creative"><Megaphone size={28} /><strong>No draft selected</strong><span>Complete the brief to create a campaign draft.</span></div>
            )}
          </div>
        </div>
      </div>
      <section className="card campaign-images" aria-labelledby="campaign-images-title">
        <div className="card-heading">
          <div>
            <h2 id="campaign-images-title">Campaign Images</h2>
            <p>
              {selectedCampaign
                ? `Creative variants for ${selectedCampaign.name}`
                : "Select or generate a campaign to create promotional images."}
            </p>
          </div>
          <ImagePlus size={19} aria-hidden="true" />
        </div>
        {selectedCampaign ? (
          <>
            <label className="campaign-image-direction">
              <span>Creative direction (optional)</span>
              <textarea
                value={creativeDirection}
                onChange={(event) => setCreativeDirection(event.target.value)}
                maxLength={600}
                placeholder="For example: warm colors, a lively campus setting, and room for a headline"
                aria-describedby="campaign-image-direction-help"
              />
              <small id="campaign-image-direction-help">
                Describe the visual style or scene. Keep product claims and readable text out of the image.
              </small>
            </label>
            <button
              className="primary-button campaign-image-generate"
              type="button"
              onClick={() => void generateCampaignImage()}
              disabled={imageAction !== null || busy !== null}
            >
              {imageAction === "generate"
                ? <><span className="button-spinner" aria-hidden="true" />Generating image…</>
                : <><ImagePlus size={16} />Generate image</>}
            </button>
            {imageError && <div className="assistant-error campaign-image-error" role="alert"><CircleAlert size={16} /><span>{imageError}</span></div>}
            {imageNotice && <div className="campaign-image-notice" role="status" aria-live="polite"><CheckCircle2 size={16} /><span>{imageNotice}</span></div>}
            {imagesLoading && (
              <div className="campaign-image-loading" role="status">
                <span className="button-spinner" aria-hidden="true" />Loading campaign images…
              </div>
            )}
            {!imagesLoading && imageGalleryCampaignId === selectedCampaign.id && campaignImages.length === 0 && !imageError && (
              <div className="campaign-image-empty">
                <ImagePlus size={27} aria-hidden="true" />
                <strong>No campaign images yet</strong>
                <span>Generate an image to start a gallery of creative variants for this campaign.</span>
              </div>
            )}
            {imageGalleryCampaignId === selectedCampaign.id && campaignImages.length > 0 && (
              <div className="campaign-image-gallery">
                {campaignImages.map((image) => (
                  <article className="campaign-image-card" key={image.id}>
                    <NextImage
                      src={`${API_BASE}/campaigns/${selectedCampaign.id}/images/${image.id}`}
                      alt={`Promotional image variant ${image.id} for ${selectedCampaign.name}`}
                      loading="lazy"
                      width={image.width ?? 1024}
                      height={image.height ?? 768}
                      unoptimized
                    />
                    <div className="campaign-image-meta">
                      <span>
                        {image.width && image.height ? `${image.width} × ${image.height}` : image.mime_type}
                        {" · "}
                        {(image.file_size_bytes / (1024 * 1024)).toFixed(2)} MB
                      </span>
                      <time dateTime={image.created_at}>
                        {new Date(image.created_at).toLocaleString()}
                      </time>
                    </div>
                    <div className="campaign-image-actions">
                      <button
                        className="secondary-button"
                        type="button"
                        onClick={() => void downloadCampaignImage(image)}
                        disabled={imageAction !== null}
                        aria-label={`Download image ${image.id}`}
                      >
                        {imageAction === `download:${image.id}` ? <span className="button-spinner" aria-hidden="true" /> : <Download size={14} />}
                        Download
                      </button>
                      <button
                        className="secondary-button"
                        type="button"
                        onClick={() => void regenerateCampaignImage(image)}
                        disabled={imageAction !== null}
                        aria-label={`Regenerate image ${image.id}`}
                      >
                        {imageAction === `regenerate:${image.id}` ? <span className="button-spinner" aria-hidden="true" /> : <RefreshCw size={14} />}
                        Regenerate
                      </button>
                      <button
                        className="secondary-button campaign-image-delete"
                        type="button"
                        onClick={() => void deleteCampaignImage(image)}
                        disabled={imageAction !== null}
                        aria-label={`Delete image ${image.id}`}
                      >
                        <Trash2 size={14} />Delete
                      </button>
                    </div>
                  </article>
                ))}
              </div>
            )}
          </>
        ) : (
          <div className="campaign-image-empty">
            <ImagePlus size={27} aria-hidden="true" />
            <strong>Select a campaign first</strong>
            <span>Campaign images are saved and displayed with their campaign.</span>
          </div>
        )}
      </section>
      <div className="card campaign-history">
        <div className="card-heading"><div><h2>Campaign history</h2><p>Saved campaigns in this workspace</p></div><button className="secondary-button campaign-history-refresh" type="button" onClick={() => void refreshCampaigns()} disabled={historyLoading}><RefreshCw size={14} />Refresh</button></div>
        {historyError && <div className="assistant-history-error" role="alert">{historyError}<button type="button" onClick={() => void refreshCampaigns()}>Retry</button></div>}
        {historyLoading && campaigns.length === 0 && <div className="assistant-empty"><span className="button-spinner" />Loading campaigns…</div>}
        {!historyLoading && campaigns.length === 0 && !historyError && <div className="assistant-history-empty">Generated campaign drafts will appear here.</div>}
        <div className="campaign-history-list">
          {campaigns.map((campaign) => (
            <div className="campaign-history-row" key={campaign.id}>
              <button className={`campaign-history-entry ${selectedCampaign?.id === campaign.id ? "selected" : ""}`} type="button" onClick={() => selectCampaign(campaign)}>
                <span className="campaign-history-entry-main">
                  <strong>{campaign.name}</strong>
                  <small>{campaign.platform} · {campaign.objective} · Budget {campaign.budget}</small>
                  {campaign.performance_metrics && (
                    <small>
                      Reach {campaign.performance_metrics.reach} · Clicks {campaign.performance_metrics.clicks}
                      {" · "}Conversions {campaign.performance_metrics.conversions}
                    </small>
                  )}
                </span>
                <span className={`campaign-status-badge ${campaign.approved ? "approved" : "pending"}`}>{campaign.approved ? "Approved" : campaign.status === "draft" ? "Needs review" : campaign.status}</span>
              </button>
              <div className="campaign-history-actions">
                <button
                  className="secondary-button"
                  type="button"
                  disabled={campaignActionId === campaign.id}
                  aria-label={`${campaign.status === "active" ? "Pause" : "Activate"} campaign ${campaign.name}`}
                  onClick={() => void toggleCampaignStatus(campaign)}
                >
                  {campaign.status === "active" ? "Pause" : "Activate"}
                </button>
                <button
                  className="secondary-button"
                  type="button"
                  disabled={campaignActionId === campaign.id}
                  aria-label={`Delete campaign ${campaign.name}`}
                  onClick={() => void deleteCampaign(campaign)}
                >
                  Delete
                </button>
              </div>
            </div>
          ))}
        </div>
      </div>
    </>
  );
}

function ValidationItem({ label, pass = false }: { label: string; pass?: boolean }) {
  return <div className={`validation-item ${pass ? "pass" : "fix"}`}>{pass ? <CheckCircle2 size={17} /> : <CircleAlert size={17} />}<span>{label}</span><b>{pass ? "Pass" : "Fix"}</b></div>;
}

const contentTasks: { value: ContentTask; label: string }[] = [
  { value: "data_question", label: "Ask about my business data" },
  { value: "social_caption", label: "Social media caption" },
  { value: "promotional_content", label: "Promotional content" },
  { value: "product_description", label: "Product description" },
  { value: "marketing_email", label: "Marketing email" },
  { value: "seasonal_content", label: "Festival or seasonal content" },
  { value: "business_announcement", label: "Business announcement" },
  { value: "hashtags_ideas", label: "Hashtags and content ideas" },
];

const assistantSuggestions: { task: ContentTask; prompt: string }[] = [
  { task: "social_caption", prompt: "Write a social caption introducing our business to new customers." },
  { task: "marketing_email", prompt: "Draft a warm email announcing our latest service to existing customers." },
  { task: "seasonal_content", prompt: "Suggest a seasonal message that feels relevant to our local audience." },
  { task: "hashtags_ideas", prompt: "Suggest content ideas and relevant hashtags for our next week of posts." },
];

const contentPlatforms: ContentPlatform[] = [
  "Instagram", "Facebook", "LinkedIn", "X", "WhatsApp", "Email", "Website", "Other",
];
const contentTones: ContentTone[] = [
  "Professional", "Friendly", "Persuasive", "Playful", "Empathetic", "Authoritative",
];

export function AssistantScreen({
  showToast,
  datasetVersionId = null,
}: {
  showToast: (text: string) => void;
  datasetVersionId?: number | null;
}) {
  const [threads, setThreads] = useState<AssistantThread[]>([]);
  const [threadSearch, setThreadSearch] = useState("");
  const [threadListLoading, setThreadListLoading] = useState(false);
  const [threadHasMore, setThreadHasMore] = useState(false);
  const [messages, setMessages] = useState<AssistantMessageRecord[]>([]);
  const [conversationId, setConversationId] = useState<string | null>(null);
  const activeConversationIdRef = useRef<string | null>(null);
  const displayedConversationIdRef = useRef<string | null>(null);
  const conversationViewVersionRef = useRef(0);
  const historyRequestIdRef = useRef(0);
  const threadListRequestIdRef = useRef(0);
  const generationInProgressRef = useRef(false);
  const [historyLoading, setHistoryLoading] = useState(false);
  const [historyError, setHistoryError] = useState("");
  const [aiProvider, setAIProvider] = useState<AIProviderStatus | null>(null);
  const [prompt, setPrompt] = useState("");
  const [task, setTask] = useState<ContentTask>("social_caption");
  const [platform, setPlatform] = useState<ContentPlatform>("Instagram");
  const [tone, setTone] = useState<ContentTone>("Friendly");
  const [businessType, setBusinessType] = useState("");
  const [product, setProduct] = useState("");
  const [productDetails, setProductDetails] = useState("");
  const [targetAudience, setTargetAudience] = useState("");
  const [objective, setObjective] = useState("");
  const [generating, setGenerating] = useState(false);
  const [error, setError] = useState("");
  const [edited, setEdited] = useState<Record<number, string>>({});
  const [savingEdit, setSavingEdit] = useState<number | null>(null);

  const fetchThreads = useCallback(async (
    search: string,
    offset: number,
    append: boolean,
  ) => {
    const requestId = ++threadListRequestIdRef.current;
    const params = new URLSearchParams({
      limit: String(ASSISTANT_THREAD_PAGE_SIZE),
      offset: String(offset),
    });
    if (search.trim()) params.set("search", search.trim());
    if (datasetVersionId !== null) {
      params.set("dataset_version_id", String(datasetVersionId));
    }
    setThreadListLoading(true);
    try {
      const page = await apiRequest<AssistantThreadPage>(
        `/assistant/conversations?${params.toString()}`,
      );
      if (requestId !== threadListRequestIdRef.current) return;
      setThreads((current) => {
        if (!append) return page.items;
        const merged = [...current];
        const positions = new Map(merged.map((thread, index) => [thread.conversation_id, index]));
        for (const thread of page.items) {
          const existingIndex = positions.get(thread.conversation_id);
          if (existingIndex === undefined) {
            positions.set(thread.conversation_id, merged.length);
            merged.push(thread);
          } else {
            merged[existingIndex] = thread;
          }
        }
        return merged;
      });
      setThreadHasMore(page.has_more);
      setHistoryError("");
    } catch (requestError) {
      if (requestId === threadListRequestIdRef.current) {
        setHistoryError(requestError instanceof Error ? requestError.message : "Could not load conversation history");
      }
    } finally {
      if (requestId === threadListRequestIdRef.current) setThreadListLoading(false);
    }
  }, [datasetVersionId]);

  useEffect(() => {
    const timer = window.setTimeout(() => {
      void fetchThreads(threadSearch, 0, false);
    }, threadSearch ? 250 : 0);
    return () => window.clearTimeout(timer);
  }, [fetchThreads, threadSearch]);

  useEffect(() => {
    void apiRequest<AIProviderStatus>("/follow-ups/groq/status")
      .then(setAIProvider)
      .catch((requestError: unknown) => setAIProvider({
        available: false,
        provider: "groq",
        model: "",
        message: requestError instanceof Error ? requestError.message : "Could not check Groq status.",
      }));
  }, []);

  const refreshThreads = useCallback(
    () => fetchThreads(threadSearch, 0, false),
    [fetchThreads, threadSearch],
  );

  function updateThreadSearch(value: string) {
    threadListRequestIdRef.current += 1;
    setThreadListLoading(true);
    setThreads([]);
    setThreadHasMore(false);
    setHistoryError("");
    setThreadSearch(value);
  }

  const loadConversation = useCallback(async (id: string) => {
    const requestId = ++historyRequestIdRef.current;
    activeConversationIdRef.current = id;
    conversationViewVersionRef.current += 1;
    setHistoryLoading(true);
    setError("");
    try {
      const datasetQuery = datasetVersionId === null
        ? ""
        : `?dataset_version_id=${datasetVersionId}`;
      const history = await apiRequest<AssistantMessageRecord[]>(
        `/assistant/conversations/${id}${datasetQuery}`,
      );
      if (requestId !== historyRequestIdRef.current || activeConversationIdRef.current !== id) return;
      displayedConversationIdRef.current = id;
      setConversationId(id);
      setMessages(history);
      setEdited({});
      const latestUser = [...history].reverse().find((item) => item.role === "user");
      const context = latestUser?.generation_metadata;
      if (context) {
        setTask(context.task);
        setPlatform(context.platform);
        setTone(context.tone);
        setBusinessType(context.business_type ?? "");
        setProduct(context.product ?? "");
        setProductDetails(context.product_details ?? "");
        setTargetAudience(context.target_audience ?? "");
        setObjective(context.objective ?? "");
      }
    } catch (requestError) {
      if (requestId === historyRequestIdRef.current && activeConversationIdRef.current === id) {
        activeConversationIdRef.current = displayedConversationIdRef.current;
        conversationViewVersionRef.current += 1;
        setError(requestError instanceof Error ? requestError.message : "Could not load this conversation");
      }
    } finally {
      if (requestId === historyRequestIdRef.current) setHistoryLoading(false);
    }
  }, [datasetVersionId]);

  function newConversation() {
    historyRequestIdRef.current += 1;
    activeConversationIdRef.current = null;
    displayedConversationIdRef.current = null;
    conversationViewVersionRef.current += 1;
    setHistoryLoading(false);
    setConversationId(null);
    setMessages([]);
    setPrompt("");
    setError("");
    setEdited({});
  }

  function applySuggestion(suggestion: { task: ContentTask; prompt: string }) {
    setTask(suggestion.task);
    setPrompt(suggestion.prompt);
  }

  function generationPayload(messageText: string, targetConversationId: string | null) {
    return {
      ...(targetConversationId ? { conversation_id: targetConversationId } : {}),
      ...(datasetVersionId ? { dataset_version_id: datasetVersionId } : {}),
      prompt: messageText,
      task,
      platform,
      tone,
      ...(businessType.trim() ? { business_type: businessType.trim() } : {}),
      ...(product.trim() ? { product: product.trim() } : {}),
      ...(productDetails.trim() ? { product_details: productDetails.trim() } : {}),
      ...(targetAudience.trim() ? { target_audience: targetAudience.trim() } : {}),
      ...(objective.trim() ? { objective: objective.trim() } : {}),
    };
  }

  async function sendMessage() {
    if (
      generating
      || generationInProgressRef.current
      || historyLoading
      || activeConversationIdRef.current !== displayedConversationIdRef.current
    ) {
      return;
    }
    const cleanPrompt = prompt.trim();
    if (!cleanPrompt) {
      setError(task === "data_question"
        ? "Enter a question about a lead or customer."
        : "Enter a content brief before generating.");
      return;
    }
    let requestConversationId = activeConversationIdRef.current;
    const requestViewVersion = conversationViewVersionRef.current;
    const isRequestCurrent = () => requestConversationId === null
      ? activeConversationIdRef.current === null
        && conversationViewVersionRef.current === requestViewVersion
      : activeConversationIdRef.current === requestConversationId;
    generationInProgressRef.current = true;
    setGenerating(true);
    setError("");
    const requestBody = generationPayload(cleanPrompt, requestConversationId);
    setPrompt("");
    try {
      const result = await apiRequest<GeneratedContentResponse>("/assistant/generate", {
        method: "POST",
        body: JSON.stringify(requestBody),
        signal: AbortSignal.timeout(60_000),
      });
      if (requestConversationId !== null && result.conversation_id !== requestConversationId) {
        throw new Error("Generation returned a different conversation.");
      }
      if (isRequestCurrent()) {
        if (requestConversationId === null) {
          requestConversationId = result.conversation_id;
          activeConversationIdRef.current = result.conversation_id;
          displayedConversationIdRef.current = result.conversation_id;
          setConversationId(result.conversation_id);
          setMessages([result.user_message, result.assistant_message]);
          setEdited({});
        } else {
          await loadConversation(requestConversationId);
        }
      }
      await refreshThreads();
    } catch (requestError) {
      if (requestError instanceof ApiRequestError && requestError.conversationId) {
        const failedConversationId = requestError.conversationId;
        if (
          isRequestCurrent()
          && (requestConversationId === null || requestConversationId === failedConversationId)
        ) {
          if (requestConversationId === null) {
            requestConversationId = failedConversationId;
            activeConversationIdRef.current = failedConversationId;
            displayedConversationIdRef.current = failedConversationId;
            setConversationId(failedConversationId);
          }
          await loadConversation(failedConversationId);
          if (activeConversationIdRef.current === failedConversationId) {
            setError(requestError.message);
          }
        } else {
          await refreshThreads();
          if (isRequestCurrent()) setError(requestError.message);
        }
      } else if (isRequestCurrent()) {
        setPrompt((current) => current || cleanPrompt);
        setError(requestError instanceof Error ? requestError.message : "Content generation failed.");
      }
    } finally {
      generationInProgressRef.current = false;
      setGenerating(false);
    }
  }

  async function regenerate() {
    if (
      generating
      || generationInProgressRef.current
      || historyLoading
      || activeConversationIdRef.current === null
      || activeConversationIdRef.current !== displayedConversationIdRef.current
    ) return;
    const targetConversationId = activeConversationIdRef.current;
    generationInProgressRef.current = true;
    setGenerating(true);
    setError("");
    try {
      const result = await apiRequest<{
        conversation_id: string;
        assistant_message: AssistantMessageRecord;
      }>(
        `/assistant/conversations/${targetConversationId}/regenerate`,
        { method: "POST", signal: AbortSignal.timeout(60_000) },
      );
      if (result.conversation_id !== targetConversationId) {
        throw new Error("Regeneration returned a different conversation.");
      }
      if (activeConversationIdRef.current === targetConversationId) {
        await loadConversation(targetConversationId);
      }
      await refreshThreads();
    } catch (requestError) {
      if (activeConversationIdRef.current === targetConversationId) {
        setError(requestError instanceof Error ? requestError.message : "Regeneration failed.");
      } else {
        await refreshThreads();
      }
    } finally {
      generationInProgressRef.current = false;
      setGenerating(false);
    }
  }

  async function copyContent(message: AssistantMessageRecord) {
    const content = edited[message.id] ?? message.content;
    try {
      await navigator.clipboard.writeText(content);
      showToast("Content copied to clipboard");
    } catch {
      setError("Could not access the clipboard. Select and copy the draft manually.");
    }
  }

  async function saveEditedContent(message: AssistantMessageRecord) {
    const content = edited[message.id];
    if (content === undefined || content === message.content) return;
    setSavingEdit(message.id);
    try {
      await apiRequest<AssistantMessageRecord>(`/conversations/${message.id}`, {
        method: "PATCH",
        body: JSON.stringify({ content }),
      });
      setMessages((current) => current.map((item) => item.id === message.id ? { ...item, content } : item));
      setEdited((current) => {
        const next = { ...current };
        delete next[message.id];
        return next;
      });
      showToast("Edited content saved");
    } catch (requestError) {
      setError(requestError instanceof Error ? requestError.message : "Could not save edited content");
    } finally {
      setSavingEdit(null);
    }
  }

  const latestAssistantId = [...messages].reverse().find((item) => item.role === "assistant")?.id;

  return (
    <>
      <PageHeading
        title={task === "data_question" ? "Business Data Assistant" : "Content Assistant"}
        subtitle={task === "data_question"
          ? "Ask Groq about source-backed leads, customers, transactions, campaigns, and follow-ups."
          : "Create thoughtful marketing content with Groq AI."}
        badge="Groq AI"
      />
      <div className="assistant-settings card">
        <div className="assistant-settings-heading">
          <div><h2>{task === "data_question" ? "Business data question" : "Content brief"}</h2><p>{task === "data_question"
            ? "Answers use matching records from the active dataset; missing facts are reported as unavailable."
            : "Only add verified business details; unsupported prices and policies are rejected."}</p></div>
          <WandSparkles size={19} />
        </div>
        <div className="assistant-settings-grid">
          <label>Content task<select value={task} onChange={(event) => setTask(event.target.value as ContentTask)}>{contentTasks.map((item) => <option key={item.value} value={item.value}>{item.label}</option>)}</select></label>
          <label>Platform<select value={platform} onChange={(event) => setPlatform(event.target.value as ContentPlatform)}>{contentPlatforms.map((item) => <option key={item} value={item}>{item}</option>)}</select></label>
          <label>Tone<select value={tone} onChange={(event) => setTone(event.target.value as ContentTone)}>{contentTones.map((item) => <option key={item} value={item}>{item}</option>)}</select></label>
          <label>Business type<input value={businessType} onChange={(event) => setBusinessType(event.target.value)} maxLength={160} placeholder="e.g. Local fitness studio" /></label>
          <label>Product or service<input value={product} onChange={(event) => setProduct(event.target.value)} maxLength={200} placeholder="Name of your product or service" /></label>
          <label>Target audience<input value={targetAudience} onChange={(event) => setTargetAudience(event.target.value)} maxLength={300} placeholder="Who should this speak to?" /></label>
          <label className="assistant-details-field">Verified product/business details<textarea value={productDetails} onChange={(event) => setProductDetails(event.target.value)} maxLength={2000} placeholder="Verified features or facts only. Leave prices, discounts, stock and policies out unless confirmed." /></label>
          <label>Objective<input value={objective} onChange={(event) => setObjective(event.target.value)} maxLength={500} placeholder="What should this content achieve?" /></label>
        </div>
        <div className={`assistant-provider-status ${aiProvider?.available ? "available" : "unavailable"}`} role="status" aria-live="polite">
          <i />
          <span>{aiProvider?.message ?? "Checking the configured Groq model…"}</span>
        </div>
      </div>

      <div className="assistant-layout">
        <div className="card chat-panel">
          <div className="chat-header">
            <div className="assistant-avatar"><Bot size={20} /></div>
            <div><strong>BizzGrowth Content Assistant</strong><span>{aiProvider?.available ? `Groq model · ${aiProvider.model}` : "Groq unavailable · no demo responses"}</span></div>
            <button className="secondary-button assistant-new-chat" type="button" onClick={newConversation}><Plus size={14} />New chat</button>
          </div>
          <div className="chat-messages" aria-live="polite">
            {historyLoading && <div className="assistant-empty"><span className="button-spinner" />Loading conversation…</div>}
            {!historyLoading && messages.length === 0 && (
              <div className="assistant-welcome">
                <div className="assistant-welcome-icon"><Sparkles size={22} /></div>
                <h2>What would you like to create?</h2>
                <p>Choose a content task, add the facts that matter, and ask Groq AI to draft it.</p>
                <div className="assistant-welcome-prompts">
                  {assistantSuggestions.map((suggestion) => (
                    <button key={suggestion.task} type="button" onClick={() => applySuggestion(suggestion)}>
                      <span>{contentTasks.find((item) => item.value === suggestion.task)?.label}</span>
                      <small>{suggestion.prompt}</small>
                      <ArrowRight size={15} />
                    </button>
                  ))}
                </div>
              </div>
            )}
            {messages.map((item) => (
              <div className={`assistant-message-wrap ${item.role}`} key={item.id}>
                <div className={`chat-message ${item.role}`}>
                  <div className="assistant-message-label">
                    <strong>{item.role === "user" ? "You" : item.is_ai_generated ? "Groq AI" : "Assistant"}</strong>
                    {item.generation_metadata && <span>{contentTasks.find((option) => option.value === item.generation_metadata?.task)?.label} · {item.generation_metadata.platform}</span>}
                  </div>
                  {item.role === "assistant" ? (
                    <>
                      <textarea
                        aria-label="Editable generated content"
                        value={edited[item.id] ?? item.content}
                        onChange={(event) => setEdited((current) => ({ ...current, [item.id]: event.target.value }))}
                        rows={Math.min(10, Math.max(3, (edited[item.id] ?? item.content).split("\n").length + 1))}
                      />
                      <div className="assistant-message-actions">
                        {edited[item.id] !== undefined && edited[item.id] !== item.content && (
                          <button type="button" onClick={() => void saveEditedContent(item)} disabled={savingEdit === item.id}>
                            {savingEdit === item.id ? <span className="button-spinner" /> : <Check size={14} />}
                            {savingEdit === item.id ? "Saving…" : "Save edits"}
                          </button>
                        )}
                        <button type="button" onClick={() => void copyContent(item)}><Copy size={14} />Copy</button>
                        {item.id === latestAssistantId && (
                          <button type="button" onClick={() => void regenerate()} disabled={generating || historyLoading}>
                            <RefreshCw size={14} />Regenerate
                          </button>
                        )}
                      </div>
                    </>
                  ) : <p>{item.content}</p>}
                </div>
              </div>
            ))}
            {generating && <div className="assistant-message-wrap assistant"><div className="chat-message assistant typing"><i /><i /><i /><span>Generating with Groq AI…</span></div></div>}
            {error && (
              <div className="assistant-error" role="alert">
                <CircleAlert size={16} />
                <span>{error}</span>
                {conversationId && messages.some((item) => item.role === "user") && <button type="button" onClick={() => void regenerate()} disabled={generating || historyLoading}><RefreshCw size={13} />Retry</button>}
              </div>
            )}
          </div>
          <div className="assistant-compose">
            <label className="sr-only" htmlFor="assistant-prompt">
              {task === "data_question" ? "Business data question" : "Content brief"}
            </label>
            <textarea
              id="assistant-prompt"
              value={prompt}
              onChange={(event) => setPrompt(event.target.value)}
              onKeyDown={(event) => { if (event.key === "Enter" && (event.ctrlKey || event.metaKey)) void sendMessage(); }}
              maxLength={4000}
              placeholder={task === "data_question"
                ? "Ask about a lead or customer by name or email… (Ctrl+Enter to ask)"
                : "Describe the content you need… (Ctrl+Enter to generate)"}
              rows={2}
            />
            <button className="primary-button" type="button" onClick={() => void sendMessage()} disabled={generating || historyLoading} aria-label={task === "data_question" ? "Ask about data" : "Generate content"}>
              {generating ? <span className="button-spinner" /> : <Send size={16} />}
              {generating ? "Working…" : task === "data_question" ? "Ask" : "Generate"}
            </button>
          </div>
        </div>

        <aside className="assistant-side">
          <div className="card assistant-history-card">
            <div className="card-heading"><div><h2>Conversation history</h2><p>Saved to this workspace</p></div><History size={18} /></div>
            <label className="assistant-history-search">
              <Search size={14} aria-hidden="true" />
              <input
                type="search"
                value={threadSearch}
                onChange={(event) => updateThreadSearch(event.target.value)}
                placeholder="Search title or messages"
                aria-label="Search conversation history"
              />
            </label>
            {historyError && <div className="assistant-history-error" role="alert">{historyError}<button type="button" onClick={() => void refreshThreads()}>Retry</button></div>}
            {!historyError && threadListLoading && threads.length === 0 && <div className="assistant-history-empty"><span className="button-spinner" />Loading conversations…</div>}
            {!historyError && !threadListLoading && threads.length === 0 && <div className="assistant-history-empty">{threadSearch ? "No matching conversations found." : "Your saved conversations will appear here."}</div>}
            <div className="assistant-history-list">
              {threads.map((thread) => (
                <button
                  type="button"
                  className={thread.conversation_id === conversationId ? "active" : ""}
                  key={thread.conversation_id}
                  onClick={() => void loadConversation(thread.conversation_id)}
                  title={thread.title}
                >
                  <strong>{thread.title}</strong>
                  <span>{thread.message_count} messages · {new Intl.DateTimeFormat(undefined, { dateStyle: "medium", timeStyle: "short" }).format(new Date(thread.updated_at))}</span>
                  <small>{thread.last_message}</small>
                </button>
              ))}
            </div>
            {threadListLoading && threads.length > 0 && <div className="assistant-history-loading">Loading conversations…</div>}
            {threadHasMore && <button
              className="assistant-history-load-more"
              type="button"
              onClick={() => void fetchThreads(threadSearch, threads.length, true)}
              disabled={threadListLoading}
            >
              {threadListLoading ? "Loading…" : "Load more"}
            </button>}
          </div>
          <div className="card assistant-safety-card">
            <div className="card-heading"><div><h2>Content safety</h2><p>Keep claims grounded</p></div><CheckCircle2 size={18} /></div>
            <p>AI drafts use your brief and verified details. Unsupported prices, discounts, cashback, stock, and policy claims are rejected. Review every draft before publishing.</p>
          </div>
        </aside>
      </div>
    </>
  );
}

export function DataScreen({
  showToast,
  modelStatus,
  training,
  onTrain,
  onImportSuccess,
  datasetVersionId = null,
  onDatasetContextChange,
}: {
  showToast: (text: string) => void;
  modelStatus: ModelStatus | null;
  training: boolean;
  onTrain: (datasetVersionId?: number) => Promise<boolean>;
  onImportSuccess?: (datasetId: number, datasetVersionId: number) => void;
  datasetVersionId?: number | null;
  onDatasetContextChange?: (datasetId: number, datasetVersionId: number) => void;
}) {
  type ImportPreview = {
    batch_id: number;
    idempotency_key: string;
    category: "leads" | "customers" | "products" | "transactions" | "campaigns" | "follow_ups" | "business_dataset";
    detected_category: "leads" | "customers" | "products" | "transactions" | "campaigns" | "follow_ups" | "business_dataset";
    original_name: string;
    file_format: "csv" | "xlsx";
    sheet_name: string | null;
    mapped_columns: Record<string, string>;
    unmapped_columns: string[];
    missing_required_columns: string[];
    valid_row_count: number;
    invalid_row_count: number;
    duplicate_row_count: number;
    expected_effects: { create: number; reject: number; duplicate: number };
    rows: Array<{
      source_row_number: number;
      raw: Record<string, unknown>;
      normalized: Record<string, unknown> | null;
      errors: string[];
      warnings: string[];
      transformations: string[];
      duplicate_kind: string | null;
    }>;
  };

  const [category, setCategory] = useState<
    "leads" | "customers" | "products" | "transactions" | "campaigns" | "follow_ups" | "business_dataset"
  >("leads");
  const [appendToActive, setAppendToActive] = useState(false);
  const [selectedFile, setSelectedFile] = useState<File | null>(null);
  const [preview, setPreview] = useState<ImportPreview | null>(null);
  const [previewLoading, setPreviewLoading] = useState(false);
  const [importLoading, setImportLoading] = useState(false);
  const [mappingLoading, setMappingLoading] = useState(false);
  const [mappingDraft, setMappingDraft] = useState<Record<string, string>>({});
  const [importError, setImportError] = useState("");
  const [importNotice, setImportNotice] = useState("");
  const [datasetsLoading, setDatasetsLoading] = useState(true);
  const [datasetsError, setDatasetsError] = useState("");
  const [datasets, setDatasets] = useState<Array<{
    id: number;
    name: string;
    description: string | null;
    is_active: boolean;
    is_demo: boolean;
    version_count: number;
  }>>([]);
  const [selectedDatasetId, setSelectedDatasetId] = useState<number | null>(null);
  const [datasetDetail, setDatasetDetail] = useState<{
    id: number;
    name: string;
    description: string | null;
    is_active: boolean;
    versions: Array<{
      id: number;
      version_number: number;
      status: string;
      is_active: boolean;
      import_batch_count: number;
      uploaded_file_count: number;
      source_row_count: number;
    }>;
  } | null>(null);
  const [eda, setEda] = useState<{
    status: "available" | "insufficient_data";
    source_row_count: number;
    tables: Array<{
      table: string;
      row_count: number;
      sample_count: number;
      column_types: Record<string, string>;
      missing_values_in_sample: Record<string, number>;
      distributions: Record<string, Array<{ value: string; count: number }>>;
      duplicate_counts: Record<string, number>;
      numeric_summaries: Record<string, { min: number; max: number; average: number }>;
    }>;
    unavailable: string[];
  } | null>(null);
  const [edaError, setEdaError] = useState("");
  const [workflows, setWorkflows] = useState<Array<{
    id: number;
    dataset_version_id: number | null;
    name: string;
    status: string;
    target_column: string | null;
    feature_columns: string[];
    model_type: string | null;
    evaluation: Record<string, unknown> | null;
    artifact_status: string;
  }>>([]);
  const [workflowError, setWorkflowError] = useState("");
  const [datasetHistory, setDatasetHistory] = useState<Array<{
    id: number;
    dataset_version_id: number | null;
    action: string;
    details: Record<string, unknown>;
    created_at: string;
  }>>([]);
  const [lifecycleError, setLifecycleError] = useState("");
  const [sampleDataCounts, setSampleDataCounts] = useState<Record<string, number> | null>(null);
  const [removingSampleData, setRemovingSampleData] = useState(false);
  const [sampleDataError, setSampleDataError] = useState("");
  const sampleRecordCount = sampleDataCounts
    ? Object.entries(sampleDataCounts)
      .filter(([key]) => key !== "datasets")
      .reduce((sum, [, count]) => sum + count, 0)
    : 0;

  const loadDatasets = useCallback(async () => {
    setDatasetsLoading(true);
    setDatasetsError("");
    try {
      const records = await apiRequest<Array<{
        id: number;
        name: string;
        description: string | null;
        is_active: boolean;
        is_demo: boolean;
        version_count: number;
      }>>("/datasets");
      setDatasets(records);
      setSelectedDatasetId((currentId) => (
        currentId === null && records.length > 0 ? records[0].id : currentId
      ));
      return records;
    } catch (error: unknown) {
      setDatasetsError(error instanceof Error ? error.message : "Could not load datasets.");
      return [];
    } finally {
      setDatasetsLoading(false);
    }
  }, []);

  const loadDatasetDetails = useCallback(async (datasetId: number) => {
    setEdaError("");
    setWorkflowError("");
    setLifecycleError("");
    try {
      const [detail, edaResult, workflowResult, historyResult] = await Promise.all([
        apiRequest<typeof datasetDetail>(`/datasets/${datasetId}`),
        apiRequest<typeof eda>(`/datasets/${datasetId}/eda`).catch((error: unknown) => {
          if (error instanceof ApiRequestError && error.status === 404) return null;
          throw error;
        }),
        apiRequest<typeof workflows>("/ml/workflows"),
        apiRequest<typeof datasetHistory>(`/datasets/${datasetId}/history`),
      ]);
      setDatasetDetail(detail);
      setEda(edaResult);
      setWorkflows(workflowResult);
      setDatasetHistory(historyResult);
    } catch (error: unknown) {
      setEdaError(error instanceof Error ? error.message : "Could not load dataset analytics.");
    }
  }, []);

  useEffect(() => {
    const timer = window.setTimeout(() => void loadDatasets(), 0);
    return () => window.clearTimeout(timer);
  }, [loadDatasets]);

  const loadSampleDataStatus = useCallback(async () => {
    try {
      const status = await apiRequest<{ counts: Record<string, number> }>("/seed/status");
      setSampleDataCounts(status.counts);
    } catch {
      setSampleDataCounts(null);
    }
  }, []);

  useEffect(() => {
    const timer = window.setTimeout(() => void loadSampleDataStatus(), 0);
    return () => window.clearTimeout(timer);
  }, [loadSampleDataStatus]);

  async function removeSampleData() {
    if (!window.confirm("Remove all records marked as sample data, including their demo datasets? This cannot be undone.")) return;
    setRemovingSampleData(true);
    setSampleDataError("");
    try {
      const result = await apiRequest<{ deleted_counts: Record<string, number> }>("/seed/sample-data", {
        method: "DELETE",
      });
      const deleted = Object.values(result.deleted_counts).reduce((sum, count) => sum + count, 0);
      showToast(`Removed ${deleted} sample records`);
      await loadDatasets();
      await loadSampleDataStatus();
      setSelectedDatasetId(null);
      setDatasetDetail(null);
    } catch (error: unknown) {
      setSampleDataError(error instanceof Error ? error.message : "Could not remove sample data.");
    } finally {
      setRemovingSampleData(false);
    }
  }

  useEffect(() => {
    if (selectedDatasetId === null) return;
    const timer = window.setTimeout(
      () => void loadDatasetDetails(selectedDatasetId),
      0,
    );
    return () => window.clearTimeout(timer);
  }, [loadDatasetDetails, selectedDatasetId]);

  async function previewFile(file: File) {
    setPreview(null);
    setImportNotice("");
    setImportError("");
    setPreviewLoading(true);
    try {
      const content = await file.arrayBuffer();
      const idempotency = globalThis.crypto?.randomUUID?.()
        ?? `${Date.now()}-${Math.random().toString(36).slice(2)}`;
      const response = await fetch(
        `${API_BASE}/imports/preview?filename=${encodeURIComponent(file.name)}&category=${category}&dataset_name=${encodeURIComponent("Imported Dataset")}&append_to_active=${appendToActive}`,
        {
          method: "POST",
          credentials: "include",
          headers: {
            "Content-Type": file.name.toLowerCase().endsWith(".xlsx")
              ? "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
              : "text/csv",
            "X-Idempotency-Key": idempotency,
          },
          body: content,
          signal: AbortSignal.timeout(30_000),
        },
      );
      if (response.status === 401) {
        window.dispatchEvent(new Event(SESSION_EXPIRED_EVENT));
      }
      const body: unknown = await response.json().catch(() => null);
      if (!response.ok) {
        const detail = typeof body === "object" && body !== null && "detail" in body
          ? String((body as { detail: unknown }).detail)
          : "Could not preview this file.";
        throw new Error(detail);
      }
      const importPreview = body as ImportPreview;
      setPreview(importPreview);
      setMappingDraft(importPreview.mapped_columns);
      setSelectedFile(file);
      showToast("Import preview is ready");
    } catch (error: unknown) {
      setImportError(error instanceof Error ? error.message : "Could not preview this file.");
    } finally {
      setPreviewLoading(false);
    }
  }

  async function confirmImport() {
    if (!preview) return;
    setImportLoading(true);
    setImportError("");
    setImportNotice("");
    try {
      const response = await fetch(
        `${API_BASE}/imports/${preview.batch_id}/confirm`,
        {
          method: "POST",
          credentials: "include",
          headers: { "X-Idempotency-Key": preview.idempotency_key },
          signal: AbortSignal.timeout(30_000),
        },
      );
      if (response.status === 401) {
        window.dispatchEvent(new Event(SESSION_EXPIRED_EVENT));
      }
      const body: unknown = await response.json().catch(() => null);
      if (!response.ok) {
        const detail = typeof body === "object" && body !== null && "detail" in body
          ? String((body as { detail: unknown }).detail)
          : "Could not complete the import.";
        throw new Error(detail);
      }
      const summary = body as {
        imported_count: number;
        rejected_count?: number;
        duplicate_count?: number;
        failed_count?: number;
      };
      setImportNotice(
        `Import completed: ${summary.imported_count} imported, ${summary.rejected_count ?? 0} rejected, ${summary.duplicate_count ?? 0} duplicates, ${summary.failed_count ?? 0} failed`,
      );
      showToast("Import completed");
      setPreview(null);
      setSelectedFile(null);
      const confirmBody = body as {
        dataset_id?: number | null;
        dataset_version_id?: number | null;
      };
      await loadDatasets();
      if (confirmBody.dataset_id != null) {
        setSelectedDatasetId(confirmBody.dataset_id);
        await loadDatasetDetails(confirmBody.dataset_id);
      } else if (selectedDatasetId !== null) {
        await loadDatasetDetails(selectedDatasetId);
      }
      if (
        confirmBody.dataset_id != null
        && confirmBody.dataset_version_id != null
      ) {
        onImportSuccess?.(confirmBody.dataset_id, confirmBody.dataset_version_id);
        onDatasetContextChange?.(confirmBody.dataset_id, confirmBody.dataset_version_id);
      }
    } catch (error: unknown) {
      setImportError(error instanceof Error ? error.message : "Could not complete the import.");
    } finally {
      setImportLoading(false);
    }
  }

  async function applyColumnMapping() {
    if (!preview) return;
    setMappingLoading(true);
    setImportError("");
    try {
      const updated = await apiRequest<ImportPreview>(`/imports/${preview.batch_id}/mapping`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ mapped_columns: mappingDraft }),
      });
      setPreview(updated);
      setMappingDraft(updated.mapped_columns);
    } catch (error: unknown) {
      setImportError(error instanceof Error ? error.message : "Could not apply the column mapping.");
    } finally {
      setMappingLoading(false);
    }
  }

  return (
    <>
      <PageHeading title="Data" subtitle="Import records, manage model settings and business rules." />
      <div className="data-grid">
        <div className="card import-card">
          <div className="card-heading"><div><h2>CSV/XLSX import</h2><p>Preview only; explicit confirmation required</p></div><Upload size={19} /></div>
          <label className="filter-field">
            <span>Business category</span>
            <select value={category} onChange={(event) => {
              const nextCategory = event.target.value as
                | "leads" | "customers" | "products" | "transactions"
                | "campaigns" | "follow_ups" | "business_dataset";
              setCategory(nextCategory);
              if (nextCategory === "business_dataset") setAppendToActive(false);
            }}>
              <option value="leads">Leads</option>
              <option value="customers">Customers</option>
              <option value="products">Products</option>
              <option value="transactions">Transactions</option>
              <option value="campaigns">Campaigns</option>
              <option value="follow_ups">Follow-ups</option>
              <option value="business_dataset">Complete business dataset (all record types)</option>
            </select>
          </label>
          <label className="model-data-note">
            <input
              type="checkbox"
              checked={appendToActive}
              onChange={(event) => setAppendToActive(event.target.checked)}
              disabled={datasetVersionId === null}
            />
            Append to the active dataset version
          </label>
          {datasetVersionId === null && (
            <p className="import-error" role="status">No active dataset version is available to append to.</p>
          )}
          <label className="upload-area">
            <Upload size={28} />
            <strong>Choose a CSV or XLSX file</strong>
            <span>Or drag and drop it here</span>
            <input
              type="file"
              aria-label="Choose a CSV or XLSX file"
              accept=".csv,.xlsx,text/csv,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
              onChange={(event) => {
                const file = event.target.files?.[0];
                if (file) void previewFile(file);
              }}
            />
          </label>
          <div className="model-data-note">
            <strong>Optional five lead sample</strong>
            <span> Import these only when you choose a file below: </span>
            <a href="/samples/sample-leads.csv" download>CSV</a>
            {" · "}
            <a href="/samples/sample-leads.xlsx" download>XLSX</a>
          </div>
          {previewLoading && <p className="model-data-note">Parsing and previewing file…</p>}
          {selectedFile && !previewLoading && <p className="model-data-note">Selected: {selectedFile.name}</p>}
          {importError && <p className="import-error" role="alert">{importError}</p>}
          {importNotice && <p className="model-data-note">{importNotice}</p>}
          {preview && (
            <div className="import-preview">
              <h3>Preview summary</h3>
              <p>{preview.original_name} · {preview.file_format.toUpperCase()} · {preview.detected_category}</p>
              <dl>
                <div><dt>Valid</dt><dd>{preview.valid_row_count}</dd></div>
                <div><dt>Invalid</dt><dd>{preview.invalid_row_count}</dd></div>
                <div><dt>Duplicates</dt><dd>{preview.duplicate_row_count}</dd></div>
              </dl>
              <p className="model-data-note">
                Column mapping detected: {Object.entries(preview.mapped_columns)
                  .map(([target, source]) => `${source} → ${target}`).join(", ") || "No recognized columns"}
              </p>
              {preview.category !== "business_dataset" && (
                <div className="import-column-mapping" aria-label="Import column mapping">
                  <h4>Map source columns</h4>
                  {[...new Set([...Object.keys(mappingDraft), ...preview.missing_required_columns])].map((field) => {
                    const sourceColumns = Object.keys(preview.rows[0]?.raw ?? {});
                    return (
                      <label className="filter-field" key={field}>
                        <span>{field}</span>
                        <select
                          aria-label={`Column for ${field}`}
                          value={mappingDraft[field] ?? ""}
                          onChange={(event) => setMappingDraft((current) => ({
                            ...current,
                            [field]: event.target.value,
                          }))}
                        >
                          <option value="">Unmapped</option>
                          {sourceColumns.map((column) => <option key={column} value={column}>{column}</option>)}
                        </select>
                      </label>
                    );
                  })}
                  <button
                    type="button"
                    className="secondary-button"
                    onClick={() => void applyColumnMapping()}
                    disabled={mappingLoading}
                  >
                    {mappingLoading ? "Validating mapping…" : "Apply column mapping"}
                  </button>
                </div>
              )}
              {preview.missing_required_columns.length > 0 && (
                <p className="import-error">Missing required columns: {preview.missing_required_columns.join(", ")}</p>
              )}
              {(preview.invalid_row_count > 0 || preview.duplicate_row_count > 0) && (
                <p className="model-data-note" role="status">
                  Confirm will import {preview.expected_effects.create} valid row{preview.expected_effects.create === 1 ? "" : "s"} and skip {preview.invalid_row_count} invalid row{preview.invalid_row_count === 1 ? "" : "s"} and {preview.duplicate_row_count} duplicate{preview.duplicate_row_count === 1 ? "" : "s"}.
                </p>
              )}
              <div className="import-preview-rows">
                {preview.rows.slice(0, 10).map((row) => (
                  <div className="import-preview-row" key={row.source_row_number}>
                    <strong>Row {row.source_row_number}</strong>
                    {row.errors.map((error) => <span className="import-error" key={error}>{error}</span>)}
                    {row.warnings.map((warning) => <span key={warning}>{warning}</span>)}
                    {row.transformations.map((transformation) => <span key={transformation}>{transformation}</span>)}
                    {row.normalized && <span>{JSON.stringify(row.normalized)}</span>}
                  </div>
                ))}
              </div>
              <button
                className="primary-button"
                type="button"
                onClick={() => void confirmImport()}
                disabled={importLoading || preview.expected_effects.create === 0}
              >
                {importLoading ? "Importing…" : "Confirm import"}
              </button>
            </div>
          )}
        </div>
        <div className="card dataset-card">
          <div className="card-heading"><div><h2>Datasets</h2><p>Active versions and imported provenance</p></div><Database size={19} /></div>
          <section className="dataset-lifecycle" aria-label="Sample data controls">
            <strong>Sample data</strong>
            <p className="model-data-note">Marked sample records are excluded from business analytics.</p>
            <button
              className="secondary-button"
              type="button"
              onClick={() => void removeSampleData()}
              disabled={removingSampleData || !sampleDataCounts || !Object.values(sampleDataCounts).some((count) => count > 0)}
            >
              {removingSampleData ? "Removing…" : "Remove Sample Data"}
            </button>
          {sampleDataCounts && <span className="model-data-note">{sampleRecordCount} marked sample records</span>}
            {sampleDataError && <p className="import-error" role="alert">{sampleDataError}</p>}
          </section>
          {datasetsLoading && <p className="model-data-note">Loading datasets…</p>}
          {datasetsError && <p className="import-error" role="alert">{datasetsError}</p>}
          {!datasetsLoading && !datasetsError && datasets.length === 0 && (
            <p className="model-data-note">No imported datasets are available.</p>
          )}
          {datasets.length > 0 && (
            <label className="filter-field">
              <span>Dataset</span>
              <select
                value={selectedDatasetId ?? ""}
                onChange={(event) => setSelectedDatasetId(event.target.value ? Number(event.target.value) : null)}
              >
                {datasets.map((dataset) => (
                  <option key={dataset.id} value={dataset.id}>
                    {dataset.name}{dataset.is_demo ? " · Demo" : ""}{dataset.is_active ? " · Active" : ""}
                  </option>
                ))}
              </select>
            </label>
          )}
          {datasetDetail && (
            <>
              <form
                className="dataset-lifecycle"
                onSubmit={(event) => {
                  event.preventDefault();
                  const form = new FormData(event.currentTarget);
                  void (async () => {
                    setLifecycleError("");
                    try {
                      await apiRequest(`/datasets/${datasetDetail.id}`, {
                        method: "PATCH",
                        body: JSON.stringify({
                          name: String(form.get("dataset_name") || "").trim(),
                          description: String(form.get("dataset_description") || "").trim() || null,
                        }),
                      });
                      await loadDatasets();
                      await loadDatasetDetails(datasetDetail.id);
                      showToast("Dataset updated");
                    } catch (error: unknown) {
                      setLifecycleError(error instanceof Error ? error.message : "Could not update dataset.");
                    }
                  })();
                }}
              >
                <label className="filter-field">
                  <span>Dataset name</span>
                  <input name="dataset_name" defaultValue={datasetDetail.name} required maxLength={160} />
                </label>
                <label className="filter-field">
                  <span>Description</span>
                  <input name="dataset_description" defaultValue={datasetDetail.description ?? ""} maxLength={10000} />
                </label>
                <button className="secondary-button" type="submit">Update dataset</button>
              </form>
              <div className="dataset-lifecycle-actions">
                {datasetDetail.is_active ? (
                  <button
                    type="button"
                    className="secondary-button"
                    onClick={() => {
                      void (async () => {
                        setLifecycleError("");
                        try {
                          await apiRequest(`/datasets/${datasetDetail.id}/archive`, { method: "POST" });
                          await loadDatasets();
                          await loadDatasetDetails(datasetDetail.id);
                          showToast("Dataset archived");
                        } catch (error: unknown) {
                          setLifecycleError(error instanceof Error ? error.message : "Could not archive dataset.");
                        }
                      })();
                    }}
                  >
                    Archive dataset
                  </button>
                ) : (
                  <button
                    type="button"
                    className="secondary-button"
                    onClick={() => {
                      void (async () => {
                        setLifecycleError("");
                        try {
                          await apiRequest(`/datasets/${datasetDetail.id}/restore`, { method: "POST" });
                          await loadDatasets();
                          await loadDatasetDetails(datasetDetail.id);
                          showToast("Dataset restored");
                        } catch (error: unknown) {
                          setLifecycleError(error instanceof Error ? error.message : "Could not restore dataset.");
                        }
                      })();
                    }}
                  >
                    Restore dataset
                  </button>
                )}
              </div>
              {lifecycleError && <p className="import-error" role="alert">{lifecycleError}</p>}
              {datasetHistory.length > 0 && (
                <div className="dataset-history">
                  <strong>Dataset history</strong>
                  {datasetHistory.slice(0, 10).map((record) => (
                    <p key={record.id}>{record.action}</p>
                  ))}
                </div>
              )}
              <div className="dataset-version-list">
                {datasetDetail.versions.map((version) => (
                  <button
                    type="button"
                    className={`dataset-version ${version.is_active ? "active" : ""}`}
                    key={version.id}
                    onClick={async () => {
                      setImportError("");
                      try {
                        await apiRequest(`/datasets/${datasetDetail.id}/versions/${version.id}/activate`, { method: "POST" });
                        await loadDatasets();
                        await loadDatasetDetails(datasetDetail.id);
                        onDatasetContextChange?.(datasetDetail.id, version.id);
                        showToast("Dataset version activated");
                      } catch (error: unknown) {
                        setImportError(error instanceof Error ? error.message : "Could not activate dataset version.");
                      }
                    }}
                    disabled={version.status !== "ready"}
                  >
                    <strong>Version {version.version_number}</strong>
                    <span>{version.status} · {version.source_row_count} source rows</span>
                  </button>
                ))}
              </div>
              {eda && (
                <div className="dataset-eda">
                  <strong>EDA status: {eda.status}</strong>
                  {eda.tables.map((table) => (
                    <p key={table.table}>
                      {table.table}: {table.row_count} rows · {table.sample_count} sampled
                    </p>
                  ))}
                  {eda.unavailable.length > 0 && (
                    <p>Unavailable: {eda.unavailable.join(", ")}</p>
                  )}
                </div>
              )}
              {edaError && <p className="import-error" role="alert">{edaError}</p>}
              {workflows.length > 0 && (
                <div className="dataset-workflows">
                  {workflows.map((workflow) => (
                    <p key={workflow.id}>{workflow.name}: {workflow.status}</p>
                  ))}
                </div>
              )}
              {workflowError && <p className="import-error" role="alert">{workflowError}</p>}
            </>
          )}
        </div>
        <div className="card model-card">
          <div className="card-heading"><div><h2>Model training</h2><p>Scikit-learn conversion classifier</p></div><BarChart3 size={19} /></div>
          <div className="model-status"><span>Lead scoring model</span><b>{modelStatus?.model_ready ? "Ready" : "Needs data"}</b></div>
          {modelStatus?.sample_counts && (
            <p className="model-data-note">
              {modelStatus.sample_counts.total} labeled outcomes · {modelStatus.sample_counts.converted} converted · {modelStatus.sample_counts.lost} lost
            </p>
          )}
          {modelStatus?.evaluation && (
            <div className="evaluation-metrics">
              <span>Accuracy <b>{Math.round(modelStatus.evaluation.accuracy * 100)}%</b></span>
              <span>ROC-AUC <b>{Math.round(modelStatus.evaluation.roc_auc * 100)}%</b></span>
            </div>
          )}
          {modelStatus?.message && !modelStatus.model_ready && <p className="model-data-note">{modelStatus.message}</p>}
          <button
            className="primary-button"
            onClick={() => {
              const activeVersion = datasetDetail?.versions.find((version) => version.is_active);
              void (async () => {
                const trained = await onTrain(activeVersion?.id);
                if (!trained) return;
                await loadDatasets();
                if (selectedDatasetId !== null) {
                  await loadDatasetDetails(selectedDatasetId);
                }
              })();
            }}
            disabled={training || (selectedDatasetId !== null && datasetDetail?.id !== selectedDatasetId)}
          >
            {training ? "Training..." : "Train and evaluate"}
          </button>
        </div>
        <div className="card rules-card">
          <div className="card-heading"><div><h2>Business rules</h2><p>Automation guardrails</p></div><BriefcaseBusiness size={19} /></div>
          <label className="toggle-row"><div><strong>Require offer approval</strong><span>Prevent campaigns without review</span></div><input type="checkbox" defaultChecked /><i /></label>
          <label className="toggle-row"><div><strong>Outbound messages</strong><span>Send only after explicit approval</span></div><input type="checkbox" /><i /></label>
        </div>
      </div>
    </>
  );
}

function LoginScreen({
  onLogin,
  theme,
  onTheme,
}: {
  onLogin: (user: AuthenticatedUser) => void;
  theme: "light" | "dark";
  onTheme: () => void;
}) {
  type AuthField = "displayName" | "email" | "password" | "confirmPassword" | "otp";
  type AuthFieldErrors = Partial<Record<AuthField, string>>;
  const [mode, setMode] = useState<"login" | "register">("register");
  const [registrationStep, setRegistrationStep] = useState<"email" | "otp" | "details">("email");
  const [displayName, setDisplayName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [fieldErrors, setFieldErrors] = useState<AuthFieldErrors>({});
  const [formError, setFormError] = useState("");
  const [retryMode, setRetryMode] = useState<"request" | "session" | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [passwordVisible, setPasswordVisible] = useState(false);
  const [confirmationVisible, setConfirmationVisible] = useState(false);
  const [otp, setOtp] = useState("");
  const [resendSeconds, setResendSeconds] = useState(0);
  const submissionLock = useRef(false);
  const registrationVerified = useRef(false);

  useEffect(() => {
    if (resendSeconds <= 0) return;
    const timer = window.setTimeout(() => setResendSeconds((seconds) => Math.max(0, seconds - 1)), 1000);
    return () => window.clearTimeout(timer);
  }, [resendSeconds]);

  function validate(): AuthFieldErrors {
    const errors: AuthFieldErrors = {};
    if (mode === "register" && registrationStep === "details" && !displayName.trim()) {
      errors.displayName = "Enter your full name.";
    }
    if (mode === "register" && registrationStep === "email") {
      if (!email.trim()) errors.email = "Enter your email address.";
      else if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email.trim())) {
        errors.email = "Enter a valid email address.";
      }
      return errors;
    }
    if (mode === "register" && registrationStep === "otp") {
      if (!/^\d{6}$/.test(otp)) errors.otp = "Enter the 6-digit code from your email.";
      return errors;
    }
    if ((mode === "login" || registrationStep === "email") && !email.trim()) {
      errors.email = "Enter your email address.";
    } else if ((mode === "login" || registrationStep === "email") && !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email.trim())) {
      errors.email = "Enter a valid email address.";
    }
    if ((mode === "login" || registrationStep === "details") && !password) {
      errors.password = "Enter your password.";
    } else if (mode === "register" && registrationStep === "details" && password.length < 8) {
      errors.password = "Use at least 8 characters.";
    } else if ((mode === "login" || registrationStep === "details") && password.length > 128) {
      errors.password = "Password must be 128 characters or fewer.";
    }
    if (mode === "register" && registrationStep === "details") {
      if (!confirmPassword) {
        errors.confirmPassword = "Confirm your password.";
      } else if (confirmPassword !== password) {
        errors.confirmPassword = "Passwords do not match.";
      }
    }
    return errors;
  }

  function getAuthError(error: unknown): string {
    if (error instanceof ApiRequestError) {
      if (error.status === 401) return "The email or password you entered is incorrect.";
      if (error.status === 409) return "An account with this email already exists. Sign in instead.";
      if (error.status === 422) return error.message;
      if (error.status === 429) return error.message || "Too many attempts. Please wait and try again.";
      if (error.status === 503) return error.message || "The service is starting. Please try again shortly.";
      if (error.status >= 500) return error.message || "The service is temporarily unavailable.";
      return error.message;
    }
    if (error instanceof TypeError) {
      return "We couldn’t connect to BizzGrowthAI. Check your connection and try again.";
    }
    const errorName = typeof error === "object" && error !== null && "name" in error
      && typeof error.name === "string"
      ? error.name
      : error instanceof Error
        ? error.name
        : "";
    if (["TimeoutError", "AbortError"].includes(errorName)) {
      return "Session verification timed out. Check your connection and try again.";
    }
    if (error instanceof Error) return error.message;
    return "Something went wrong. Please try again.";
  }

  function isRetryable(error: unknown): boolean {
    return error instanceof TypeError
      || (error instanceof ApiRequestError && error.status >= 500);
  }

  async function verifySession(recoverWithCredentials: boolean) {
    try {
      const user = await apiRequest<AuthenticatedUser>("/auth/me", {
        signal: AbortSignal.timeout(SESSION_VERIFICATION_TIMEOUT_MS),
      });
      onLogin(user);
    } catch (error) {
      if (
        recoverWithCredentials
        && error instanceof ApiRequestError
        && error.status === 401
      ) {
        await apiRequest("/auth/login", {
          method: "POST",
          body: JSON.stringify({ email: email.trim(), password }),
        });
        const user = await apiRequest<AuthenticatedUser>("/auth/me", {
          signal: AbortSignal.timeout(SESSION_VERIFICATION_TIMEOUT_MS),
        });
        onLogin(user);
        return;
      }
      throw error;
    }
  }

  async function startRegistration() {
    const result = await apiRequest<{ resend_after_seconds: number }>("/auth/register", {
      method: "POST",
      body: JSON.stringify({ email: email.trim() }),
    });
    setOtp("");
    setRegistrationStep("otp");
    setResendSeconds(result.resend_after_seconds || 60);
  }

  async function verifyRegistration() {
    await apiRequest("/auth/register/verify", {
      method: "POST",
      body: JSON.stringify({ email: email.trim(), otp }),
    });
    setRegistrationStep("details");
    setOtp("");
    setFieldErrors({});
  }

  async function completeRegistration() {
    await apiRequest("/auth/register/complete", {
      method: "POST",
      body: JSON.stringify({ display_name: displayName.trim(), password }),
    });
    registrationVerified.current = true;
    await verifySession(false);
  }

  async function submitAuth() {
    if (submissionLock.current) return;
    const errors = validate();
    setFieldErrors(errors);
    setFormError("");
    setRetryMode(null);
    if (Object.keys(errors).length > 0) {
      const firstInvalidField = Object.keys(errors)[0];
      document.getElementById(`auth-${firstInvalidField}`)?.focus();
      return;
    }

    submissionLock.current = true;
    setSubmitting(true);
    try {
      if (mode === "register") {
        if (registrationStep === "email") await startRegistration();
        else if (registrationStep === "otp") await verifyRegistration();
        else await completeRegistration();
      } else {
        await apiRequest("/auth/login", {
          method: "POST",
          body: JSON.stringify({ email: email.trim(), password }),
        });
        await verifySession(false);
      }
    } catch (error: unknown) {
      setFormError(getAuthError(error));
      setRetryMode(registrationVerified.current ? "session" : isRetryable(error) ? "request" : null);
    } finally {
      submissionLock.current = false;
      setSubmitting(false);
    }
  }

  async function retryAuth() {
    if (submissionLock.current) return;
    submissionLock.current = true;
    setSubmitting(true);
    setFormError("");
    const previousRetryMode = retryMode;
    setRetryMode(null);
    try {
      if (previousRetryMode === "session") {
        await verifySession(true);
      } else {
        await submitAuthRetry();
      }
    } catch (error: unknown) {
      setFormError(getAuthError(error));
      setRetryMode(
        previousRetryMode === "session" || isRetryable(error)
          ? previousRetryMode ?? "request"
          : null,
      );
    } finally {
      submissionLock.current = false;
      setSubmitting(false);
    }
  }

  async function submitAuthRetry() {
    if (mode === "register") {
      if (registrationVerified.current) {
        await verifySession(true);
        return;
      }
      if (registrationStep === "email") await startRegistration();
      else if (registrationStep === "otp") await verifyRegistration();
      else await completeRegistration();
      return;
    }
    await apiRequest("/auth/login", {
      method: "POST",
      body: JSON.stringify({ email: email.trim(), password }),
    });
    await verifySession(false);
  }

  function switchMode(nextMode: "login" | "register") {
    setMode(nextMode);
    setPassword("");
    setConfirmPassword("");
    setFieldErrors({});
    setFormError("");
    setRetryMode(null);
    setPasswordVisible(false);
    setConfirmationVisible(false);
    setRegistrationStep("email");
    registrationVerified.current = false;
    setOtp("");
    setResendSeconds(0);
  }

  async function resendRegistrationCode() {
    if (submitting || resendSeconds > 0) return;
    setSubmitting(true);
    setFormError("");
    try {
      const result = await apiRequest<{ resend_after_seconds: number }>("/auth/register/resend", {
        method: "POST",
        body: JSON.stringify({ email: email.trim() }),
      });
      setResendSeconds(result.resend_after_seconds || 60);
    } catch (error) {
      setFormError(getAuthError(error));
    } finally {
      setSubmitting(false);
    }
  }

  function fieldError(field: AuthField) {
    return fieldErrors[field] ? (
      <span className="auth-field-error" id={`auth-${field}-error`}>
        {fieldErrors[field]}
      </span>
    ) : null;
  }

  return (
    <main className="auth-page">
      <button className="login-theme icon-button" onClick={onTheme} aria-label="Toggle theme">
        {theme === "light" ? <Moon size={18} /> : <Sun size={18} />}
      </button>
      <div className="auth-layout">
        <section className="auth-story" aria-label="About BizzGrowthAI">
          <Brand />
          <div className="auth-story-copy">
            <span className="auth-eyebrow">YOUR BUSINESS, MOVING FORWARD</span>
            <h2>Make your next move your best one.</h2>
            <p>One clear view of your customers, leads, and opportunities to grow.</p>
          </div>
          <div className="auth-benefits">
            <div className="auth-benefit">
              <span><TrendingUp size={18} /></span>
              <div><strong>See the whole picture</strong><small>Bring business insights into one workspace.</small></div>
            </div>
            <div className="auth-benefit">
              <span><Target size={18} /></span>
              <div><strong>Focus on what matters</strong><small>Keep leads and follow-ups moving forward.</small></div>
            </div>
            <div className="auth-benefit">
              <span><LockKeyhole size={18} /></span>
              <div><strong>Your workspace stays yours</strong><small>Private, secure account-based access.</small></div>
            </div>
          </div>
          <p className="auth-story-footer">Smarter business. Intelligent growth.</p>
        </section>
        <section className="auth-panel" aria-labelledby="auth-title">
          <form
            className="auth-card"
            noValidate
            onSubmit={(event) => {
              event.preventDefault();
              void submitAuth();
            }}
          >
            <div className="auth-heading" key={mode}>
              <span className="auth-heading-mark" aria-hidden="true">
                {mode === "register" ? <Sparkles size={18} /> : <LockKeyhole size={18} />}
              </span>
              <h1 id="auth-title">
                {mode === "login" ? "Welcome Back!" : registrationStep === "otp" ? "Verify your email" : registrationStep === "details" ? "Create your account" : "New Here?"}
              </h1>
              <p>
                {mode === "login"
                  ? "Sign in to continue growing your business."
                  : registrationStep === "otp"
                    ? `Enter the 6-digit code we sent to ${email.trim()}.`
                    : registrationStep === "details"
                      ? `Email verified for ${email.trim()}. Choose your account details to continue.`
                      : "Enter your email to receive a verification code."}
              </p>
            </div>

            {mode === "register" && registrationStep === "details" && (
              <div className="auth-field">
                <label htmlFor="auth-displayName">Full Name</label>
                <div className={`auth-input-wrap ${fieldErrors.displayName ? "has-error" : ""}`}>
                  <UserRound size={17} aria-hidden="true" />
                  <input
                    autoComplete="name"
                    id="auth-displayName"
                    name="display_name"
                    value={displayName}
                    disabled={submitting}
                    onChange={(event) => {
                      setDisplayName(event.target.value);
                      setFieldErrors((current) => ({ ...current, displayName: undefined }));
                    }}
                    maxLength={160}
                    aria-invalid={Boolean(fieldErrors.displayName)}
                    aria-describedby={fieldErrors.displayName ? "auth-displayName-error" : undefined}
                    required
                  />
                </div>
                {fieldError("displayName")}
              </div>
            )}

            {(mode === "login" || registrationStep === "email") && <div className="auth-field">
              <label htmlFor="auth-email">Email Address</label>
              <div className={`auth-input-wrap ${fieldErrors.email ? "has-error" : ""}`}>
                <Mail size={17} aria-hidden="true" />
                <input
                  autoComplete="email"
                  id="auth-email"
                  name="email"
                  type="email"
                  inputMode="email"
                  value={email}
                  disabled={submitting}
                  onChange={(event) => {
                    setEmail(event.target.value);
                    setFieldErrors((current) => ({ ...current, email: undefined }));
                  }}
                  aria-invalid={Boolean(fieldErrors.email)}
                  aria-describedby={fieldErrors.email ? "auth-email-error" : undefined}
                  required
                />
              </div>
              {fieldError("email")}
            </div>}

            {(mode === "login" || registrationStep === "details") && <div className="auth-field">
              <label htmlFor="auth-password">Password</label>
              <div className={`auth-input-wrap ${fieldErrors.password ? "has-error" : ""}`}>
                <LockKeyhole size={17} aria-hidden="true" />
                <input
                  autoComplete={mode === "register" ? "new-password" : "current-password"}
                  id="auth-password"
                  name="password"
                  type={passwordVisible ? "text" : "password"}
                  value={password}
                  disabled={submitting}
                  onChange={(event) => {
                    setPassword(event.target.value);
                    setFieldErrors((current) => ({
                      ...current,
                      password: undefined,
                      confirmPassword: undefined,
                    }));
                  }}
                  maxLength={128}
                  aria-invalid={Boolean(fieldErrors.password)}
                  aria-describedby={fieldErrors.password ? "auth-password-error" : undefined}
                  required
                />
                <button
                  className="auth-visibility"
                  type="button"
                  aria-label={passwordVisible ? "Hide password" : "Show password"}
                  aria-pressed={passwordVisible}
                  disabled={submitting}
                  onClick={() => setPasswordVisible((visible) => !visible)}
                >
                  {passwordVisible ? <EyeOff size={17} /> : <Eye size={17} />}
                </button>
              </div>
              {fieldError("password")}
              {mode === "register" && !fieldErrors.password && (
                <small className="auth-field-hint">Use at least 8 characters.</small>
              )}
            </div>}

            {mode === "register" && registrationStep === "details" && (
              <div className="auth-field">
                <label htmlFor="auth-confirmPassword">Confirm Password</label>
                <div className={`auth-input-wrap ${fieldErrors.confirmPassword ? "has-error" : ""}`}>
                  <LockKeyhole size={17} aria-hidden="true" />
                  <input
                    autoComplete="new-password"
                    id="auth-confirmPassword"
                    name="confirm_password"
                    type={confirmationVisible ? "text" : "password"}
                    value={confirmPassword}
                    disabled={submitting}
                    onChange={(event) => {
                      setConfirmPassword(event.target.value);
                      setFieldErrors((current) => ({ ...current, confirmPassword: undefined }));
                    }}
                    maxLength={128}
                    aria-invalid={Boolean(fieldErrors.confirmPassword)}
                    aria-describedby={fieldErrors.confirmPassword ? "auth-confirmPassword-error" : undefined}
                    required
                  />
                  <button
                    className="auth-visibility"
                    type="button"
                    aria-label={confirmationVisible ? "Hide confirmation password" : "Show confirmation password"}
                    aria-pressed={confirmationVisible}
                    disabled={submitting}
                    onClick={() => setConfirmationVisible((visible) => !visible)}
                  >
                    {confirmationVisible ? <EyeOff size={17} /> : <Eye size={17} />}
                  </button>
                </div>
                {fieldError("confirmPassword")}
              </div>
            )}

            {mode === "register" && registrationStep === "otp" && (
              <div className="auth-field">
                <label htmlFor="auth-otp">6-digit verification code</label>
                <div className={`auth-input-wrap auth-otp-wrap ${fieldErrors.otp ? "has-error" : ""}`}>
                  <Mail size={17} aria-hidden="true" />
                  <input
                    autoComplete="one-time-code"
                    id="auth-otp"
                    name="otp"
                    type="text"
                    inputMode="numeric"
                    pattern="[0-9]{6}"
                    maxLength={6}
                    value={otp}
                    disabled={submitting}
                    onChange={(event) => {
                      setOtp(event.target.value.replace(/\D/g, "").slice(0, 6));
                      setFieldErrors((current) => ({ ...current, otp: undefined }));
                    }}
                    aria-invalid={Boolean(fieldErrors.otp)}
                    aria-describedby={fieldErrors.otp ? "auth-otp-error" : undefined}
                    required
                  />
                </div>
                {fieldError("otp")}
                <small className="auth-field-hint">The code expires in 5 minutes.</small>
                <button
                  className="auth-retry auth-resend"
                  type="button"
                  onClick={() => void resendRegistrationCode()}
                  disabled={submitting || resendSeconds > 0}
                >
                  {resendSeconds > 0 ? `Resend code in ${resendSeconds}s` : "Resend code"}
                </button>
                <button
                  className="auth-retry auth-back"
                  type="button"
                  onClick={() => {
                    setRegistrationStep("email");
                    setFormError("");
                    setOtp("");
                  }}
                  disabled={submitting}
                >
                  Change registration details
                </button>
              </div>
            )}

            {formError && (
              <div className="auth-form-error" role="alert" aria-live="assertive">
                <CircleAlert size={17} aria-hidden="true" />
                <span>{formError}</span>
              </div>
            )}
            <button className="primary-button auth-submit" type="submit" disabled={submitting}>
              {submitting
                ? <><span className="button-spinner" aria-hidden="true" />{mode === "login" ? "Signing in…" : registrationStep === "email" ? "Sending code…" : registrationStep === "otp" ? "Verifying…" : "Creating account…"}</>
                : <>{mode === "login" ? "Login" : registrationStep === "email" ? "Send verification code" : registrationStep === "otp" ? "Verify email" : "Create account"}<ArrowRight size={17} aria-hidden="true" /></>}
            </button>
            {retryMode && (
              <button
                className="auth-retry"
                type="button"
                onClick={() => void retryAuth()}
                disabled={submitting}
              >
                Retry
              </button>
            )}
            <p className="auth-switch">
              {mode === "register" ? "Already have an account?" : "New to BizzGrowthAI?"}
              {" "}
              <button
                type="button"
                onClick={() => switchMode(mode === "register" ? "login" : "register")}
                disabled={submitting}
              >
                {mode === "register" ? "Sign in" : "Create an account"}
              </button>
            </p>
            <div className="auth-secure-note">
              <LockKeyhole size={13} aria-hidden="true" />
              <span>Your password is never returned by the API.</span>
            </div>
          </form>
        </section>
      </div>
    </main>
  );
}

function LeadEditDialog({
  lead,
  onClose,
  onSave,
}: {
  lead: Lead;
  onClose: () => void;
  onSave: (event: React.FormEvent<HTMLFormElement>, leadId: number) => Promise<void>;
}) {
  return (
    <div className="dialog-backdrop" role="presentation" onMouseDown={(event) => event.target === event.currentTarget && onClose()}>
      <form className="lead-edit-dialog" role="dialog" aria-modal="true" aria-labelledby="edit-lead-title" onSubmit={(event) => void onSave(event, lead.id)}>
        <div className="dialog-heading">
          <div><h2 id="edit-lead-title">Edit lead</h2><p>Update contact and engagement details.</p></div>
          <button type="button" className="icon-button" onClick={onClose} aria-label="Close edit form"><X size={17} /></button>
        </div>
        <label><span>Name</span><input name="name" defaultValue={lead.name} required maxLength={120} /></label>
        <label><span>Email</span><input name="email" type="email" defaultValue={lead.email} required maxLength={255} /></label>
        <label><span>Source</span><input name="source" defaultValue={lead.source} required maxLength={80} /></label>
        <label><span>Engagement score</span><input name="engagement_score" type="number" min="0" max="100" defaultValue={lead.engagementScore} required /></label>
        <div className="dialog-actions"><button type="button" className="secondary-button" onClick={onClose}>Cancel</button><button type="submit" className="primary-button">Save changes</button></div>
      </form>
    </div>
  );
}
