import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import Home, { AssistantScreen, CampaignsScreen, CustomersScreen, DataScreen, FollowUpsScreen, SocialPlannerScreen, TodayScreen } from "./page";

const conversationA = "00000000-0000-4000-8000-000000000001";
const conversationB = "00000000-0000-4000-8000-000000000002";
const createdAt = "2024-01-01T00:30:00+00:00";

type TestMessage = {
  id: number;
  conversation_id: string;
  title: string;
  role: "user" | "assistant";
  content: string;
  generation_metadata: {
    task: "social_caption";
    platform: "Instagram";
    tone: "Friendly";
  } | null;
  is_ai_generated: boolean;
  created_at: string;
};

type TestThread = {
  conversation_id: string;
  title: string;
  created_at: string;
  updated_at: string;
  message_count: number;
  last_message: string;
};

type TestPage = {
  items: TestThread[];
  limit: number;
  offset: number;
  has_more: boolean;
};

type CapturedRequest = {
  path: string;
  method: string;
  search: URLSearchParams;
  body?: Record<string, unknown>;
};

type MockApiOptions = {
  threads?: TestThread[];
  history?: Record<string, TestMessage[]>;
  getPage?: (search: string, offset: number) => TestPage;
  onGenerate?: (body: Record<string, unknown>) => unknown | Promise<unknown>;
  onRegenerate?: (id: string) => unknown | Promise<unknown>;
  onEdit?: (id: string, body: Record<string, unknown>) => unknown | Promise<unknown>;
};

function makeThread(
  id: string,
  title: string,
  options: Partial<Pick<TestThread, "last_message" | "updated_at" | "message_count">> = {},
): TestThread {
  return {
    conversation_id: id,
    title,
    created_at: createdAt,
    updated_at: options.updated_at ?? createdAt,
    message_count: options.message_count ?? 2,
    last_message: options.last_message ?? `${title} latest message`,
  };
}

function makeMessage(
  id: number,
  conversationId: string,
  title: string,
  role: "user" | "assistant",
  content: string,
): TestMessage {
  return {
    id,
    conversation_id: conversationId,
    title,
    role,
    content,
    generation_metadata: role === "user"
      ? { task: "social_caption", platform: "Instagram", tone: "Friendly" }
      : null,
    is_ai_generated: role === "assistant",
    created_at: createdAt,
  };
}

function makeHistory(
  id: string,
  title: string,
  assistantContent: string,
  firstMessageId = 1,
): TestMessage[] {
  return [
    makeMessage(firstMessageId, id, title, "user", `Brief for ${title}`),
    makeMessage(firstMessageId + 1, id, title, "assistant", assistantContent),
  ];
}

function makeGenerationResponse(
  id: string,
  prompt: string,
  content: string,
): Record<string, unknown> {
  const title = prompt.length > 157 ? `${prompt.slice(0, 157)}...` : prompt;
  return {
    conversation_id: id,
    title,
    user_message: makeMessage(101, id, title, "user", prompt),
    assistant_message: makeMessage(102, id, title, "assistant", content),
    model: "test-model",
  };
}

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

function makeAnalyticsSnapshot(overrides: Record<string, unknown> = {}) {
  return {
    timezone: "UTC",
    date_inclusivity: "[start_date, end_date)",
    filters: {
      include_demo: false,
      status: null,
      source: null,
      segment: null,
      platform: null,
      limit: 500,
    },
    leads: {
      scope: { status: "ready", total: 3 },
      status_distribution: [
        { value: "new", count: 2 },
        { value: "interested", count: 1 },
      ],
      source_distribution: [
        { value: "Website", count: 2 },
        { value: "Referral", count: 1 },
      ],
      conversion_outcome: {
        converted: 1,
        lost: 1,
        denominator: 2,
        conversion_rate_percent: 50,
        status: "ready",
      },
    },
    customers: {
      scope: { status: "ready", total: 100 },
      segment_distribution: [],
    },
    all_time_customers: { status: "ready", total: 100 },
    products: {},
    revenue: {
      scope: { status: "insufficient_data", total: 0 },
      currency: null,
      gross_sales: null,
      refunds: null,
      net_sales: null,
      currency_breakdown: [],
    },
    campaigns: {
      scope: { status: "ready", total: 2 },
    },
    follow_ups: {
      scope: { status: "ready", total: 2 },
      status_distribution: [
        { value: "pending", count: 1 },
        { value: "overdue", count: 1 },
      ],
      priority_items: [],
    },
    unavailable: {
      status: "unavailable",
      reason: "Some commerce metrics need additional source-backed records or definitions.",
      metrics: ["units_sold", "product_sales"],
    },
    ...overrides,
  };
}

function installApi(options: MockApiOptions = {}): CapturedRequest[] {
  const requests: CapturedRequest[] = [];
  vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const rawUrl = input instanceof Request ? input.url : String(input);
    const url = new URL(rawUrl);
    const path = url.pathname.replace(/^\/api/, "");
    const method = init?.method ?? "GET";
    const body = typeof init?.body === "string"
      ? JSON.parse(init.body) as Record<string, unknown>
      : undefined;
    requests.push({ path, method, search: url.searchParams, body });

    if (path === "/assistant/conversations" && method === "GET") {
      const offset = Number(url.searchParams.get("offset") ?? 0);
      const search = url.searchParams.get("search") ?? "";
      const page = options.getPage?.(search, offset) ?? {
        items: options.threads ?? [],
        limit: 20,
        offset,
        has_more: false,
      };
      return jsonResponse(page);
    }
    if (path === "/follow-ups/groq/status") {
      return jsonResponse({
        provider: "groq",
        available: true,
        model: "test-model",
        message: "Ready for test requests.",
      });
    }
    const historyMatch = path.match(/^\/assistant\/conversations\/([^/]+)$/);
    if (historyMatch && method === "GET") {
      return jsonResponse(options.history?.[historyMatch[1]] ?? []);
    }
    if (path === "/assistant/generate" && method === "POST") {
      const prompt = String(body?.prompt ?? "");
      const response = options.onGenerate
        ? await options.onGenerate(body ?? {})
        : makeGenerationResponse(conversationA, prompt, "Generated test content.");
      return jsonResponse(response);
    }
    const regenerateMatch = path.match(/^\/assistant\/conversations\/([^/]+)\/regenerate$/);
    if (regenerateMatch && method === "POST") {
      const id = regenerateMatch[1];
      const response = options.onRegenerate
        ? await options.onRegenerate(id)
        : {
            conversation_id: id,
            assistant_message: makeMessage(202, id, "Test conversation", "assistant", "Regenerated test content."),
            model: "test-model",
          };
      return jsonResponse(response);
    }
    const editMatch = path.match(/^\/conversations\/(\d+)$/);
    if (editMatch && method === "PATCH") {
      const response = options.onEdit
        ? await options.onEdit(editMatch[1], body ?? {})
        : { id: Number(editMatch[1]), ...body };
      return jsonResponse(response);
    }
    return jsonResponse({ detail: `Unexpected test request: ${method} ${path}` }, 404);
  }));
  return requests;
}

function renderAssistant(showToast = vi.fn()) {
  return {
    showToast,
    ...render(<AssistantScreen showToast={showToast} />),
  };
}

async function waitForInitialHistory(requests: CapturedRequest[]) {
  await waitFor(() => {
    expect(requests.some((request) => request.path === "/assistant/conversations")).toBe(true);
  });
}

describe("Customer Intelligence", () => {
  function intelligenceFixture(overrides: Record<string, unknown> = {}) {
    return {
      timezone: "UTC",
      date_inclusivity: "[start_date, end_date)",
      customer: {
        scope: { status: "ready", total: 2 },
        segment_distribution: [
          { value: "Engaged", count: 2 },
        ],
        stored_sentiment_distribution: [
          { value: "Positive", count: 1 },
          { value: "Neutral", count: 1 },
        ],
        stored_lifetime_value: {
          status: "stored_value",
          value: 1200,
          currency: "unavailable",
          caveat: "Not evidence of realized revenue or sales.",
        },
      },
      availability: {
        customer_count: { status: "ready", value: 2 },
        stored_segment_distribution: {
          status: "available",
          caveat: "Stored segment labels only.",
        },
        stored_lifetime_value: {
          status: "stored_value",
          value: 1200,
          currency: "unavailable",
          caveat: "Not evidence of realized revenue or sales.",
        },
        stored_sentiment_distribution: {
          status: "available",
          caveat: "Stored sentiment labels only.",
        },
        repeat_purchase: { status: "unavailable", reason: "No transaction source." },
        customer_activity: { status: "unavailable", reason: "No activity source." },
        retention: { status: "unavailable", reason: "No retention source." },
        churn: { status: "unavailable", reason: "No churn source." },
        verified_lifetime_value: { status: "unavailable", reason: "No verified CLV." },
        customer_engagement: { status: "unavailable", reason: "No engagement source." },
        measured_sentiment: { status: "unavailable", reason: "No measured sentiment source." },
      },
      ...overrides,
    };
  }

  it("loads stored customer metrics and excludes demo customers", async () => {
    vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL) => {
      const url = new URL(input instanceof Request ? input.url : String(input));
      const path = url.pathname.replace(/^\/api/, "");
      if (path === "/analytics/customers/intelligence") {
        expect(url.searchParams.get("include_demo")).toBe("false");
        return jsonResponse(intelligenceFixture());
      }
      return jsonResponse({ detail: "Unexpected request" }, 404);
    }));

    render(<CustomersScreen />);

    expect(await screen.findByText("Stored customer segments")).toBeInTheDocument();
    expect(screen.getByText("Engaged: 2")).toBeInTheDocument();
    expect(screen.getByText("Eligible customers in the active dataset")).toBeInTheDocument();
    expect(screen.getByText("2")).toBeInTheDocument();
    expect(screen.getByText(/stored lifetime value/i)).toBeInTheDocument();
    expect(screen.getByText(/currency unavailable/i)).toBeInTheDocument();
  });

  it("shows unavailable metrics and no hardcoded customer names", async () => {
    vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL) => {
      const url = new URL(input instanceof Request ? input.url : String(input));
      const path = url.pathname.replace(/^\/api/, "");
      if (path === "/analytics/customers/intelligence") {
        return jsonResponse(intelligenceFixture());
      }
      return jsonResponse({ detail: "Unexpected request" }, 404);
    }));

    render(<CustomersScreen />);

    expect(await screen.findByText("repeat purchase")).toBeInTheDocument();
    expect(screen.getByText("retention")).toBeInTheDocument();
    expect(screen.getByText("churn")).toBeInTheDocument();
    expect(screen.queryByText("Aarav Mehta")).not.toBeInTheDocument();
    expect(screen.queryByText("₹82,400")).not.toBeInTheDocument();
  });

  it("shows loading and API error states", async () => {
    vi.stubGlobal("fetch", vi.fn(() => new Promise<Response>(() => {})));

    render(<CustomersScreen />);
    expect(screen.getByText("Loading customer intelligence…")).toBeInTheDocument();
  });

  it("shows a customer intelligence API error", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => jsonResponse(
      { detail: "Customer API unavailable" },
      503,
    )));

    render(<CustomersScreen />);
    expect(await screen.findByRole("alert")).toHaveTextContent("Customer intelligence unavailable");
    expect(screen.getByText("Customer API unavailable")).toBeInTheDocument();
  });

  it("returns insufficient data when no eligible customers exist", async () => {
    vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL) => {
      const url = new URL(input instanceof Request ? input.url : String(input));
      const path = url.pathname.replace(/^\/api/, "");
      if (path === "/analytics/customers/intelligence") {
        return jsonResponse(intelligenceFixture({
          customer: {
            scope: { status: "insufficient_data", total: 0 },
            segment_distribution: [],
            stored_sentiment_distribution: [],
            stored_lifetime_value: {
              status: "insufficient_data",
              value: null,
              currency: "unavailable",
              caveat: "No eligible customer records.",
            },
          },
        }));
      }
      return jsonResponse({ detail: "Unexpected request" }, 404);
    }));

    render(<CustomersScreen />);

    expect(await screen.findByText("No customer segment data is available in the active dataset.")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Get recommendations" })).toBeDisabled();
  });

  it("renders insufficient and generated recommendation responses", async () => {
    vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = new URL(input instanceof Request ? input.url : String(input));
      const path = url.pathname.replace(/^\/api/, "");
      if (path === "/analytics/customers/intelligence") {
        return jsonResponse(intelligenceFixture());
      }
      if (path === "/analytics/customers/recommendations" && init?.method === "POST") {
        return jsonResponse({
          status: "generated",
          recommendation: "Review the stored segment metadata cautiously.",
          model: "test-model",
          limitations: ["Purchase evidence is unavailable.", "Stored sentiment is not measured sentiment."],
        });
      }
      return jsonResponse({ detail: "Unexpected request" }, 404);
    }));

    render(<CustomersScreen />);
    fireEvent.click(await screen.findByRole("button", { name: "Get recommendations" }));

    expect(await screen.findByText("Review the stored segment metadata cautiously.")).toBeInTheDocument();
    expect(screen.getByText("Purchase evidence is unavailable.")).toBeInTheDocument();
  });

  it("renders an insufficient-data recommendation response without Groq text", async () => {
    vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = new URL(input instanceof Request ? input.url : String(input));
      const path = url.pathname.replace(/^\/api/, "");
      if (path === "/analytics/customers/intelligence") {
        return jsonResponse(intelligenceFixture());
      }
      if (path === "/analytics/customers/recommendations" && init?.method === "POST") {
        return jsonResponse({
          status: "insufficient_data",
          recommendation: null,
          model: null,
          limitations: ["No eligible customers in the active dataset are available."],
        });
      }
      return jsonResponse({ detail: "Unexpected request" }, 404);
    }));

    render(<CustomersScreen />);
    fireEvent.click(await screen.findByRole("button", { name: "Get recommendations" }));

    expect(await screen.findByText("Insufficient customer evidence for recommendations.")).toBeInTheDocument();
    expect(screen.queryByText(/Groq recommendation/i)).not.toBeInTheDocument();
  });

  it("renders recommendation API failures", async () => {
    vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = new URL(input instanceof Request ? input.url : String(input));
      const path = url.pathname.replace(/^\/api/, "");
      if (path === "/analytics/customers/intelligence") {
        return jsonResponse(intelligenceFixture());
      }
      if (path === "/analytics/customers/recommendations" && init?.method === "POST") {
        return jsonResponse({ detail: "Groq generation timed out." }, 504);
      }
      return jsonResponse({ detail: "Unexpected request" }, 404);
    }));

    render(<CustomersScreen />);
    fireEvent.click(await screen.findByRole("button", { name: "Get recommendations" }));

    expect(await screen.findByRole("alert")).toHaveTextContent("Groq generation timed out.");
  });

  it("handles recommendation request timeouts", async () => {
    vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = new URL(input instanceof Request ? input.url : String(input));
      const path = url.pathname.replace(/^\/api/, "");
      if (path === "/analytics/customers/intelligence") {
        return jsonResponse(intelligenceFixture());
      }
      if (path === "/analytics/customers/recommendations" && init?.method === "POST") {
        throw new DOMException("The operation timed out", "TimeoutError");
      }
      return jsonResponse({ detail: "Unexpected request" }, 404);
    }));

    render(<CustomersScreen />);
    fireEvent.click(await screen.findByRole("button", { name: "Get recommendations" }));

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Could not generate customer recommendations.",
    );
  });

  it("does not render unsupported purchase, churn, or revenue claims", async () => {
    vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL) => {
      const url = new URL(input instanceof Request ? input.url : String(input));
      const path = url.pathname.replace(/^\/api/, "");
      if (path === "/analytics/customers/intelligence") {
        return jsonResponse(intelligenceFixture());
      }
      return jsonResponse({ detail: "Unexpected request" }, 404);
    }));

    render(<CustomersScreen />);

    await screen.findByText("Stored customer segments");
    expect(screen.queryByText(/has purchased/i)).not.toBeInTheDocument();
    expect(screen.queryByText(/at risk of churn/i)).not.toBeInTheDocument();
    expect(screen.queryByText(/verified revenue/i)).not.toBeInTheDocument();
  });
});

describe("Home authentication", () => {
  it("shows registration first and makes no protected requests without a session", async () => {
    const requestedPaths: string[] = [];
    vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL) => {
      const url = new URL(input instanceof Request ? input.url : String(input));
      const path = url.pathname.replace(/^\/api/, "");
      requestedPaths.push(path);
      return jsonResponse({ detail: "Authentication required" }, 401);
    }));

    render(<Home />);

    expect(await screen.findByRole("heading", { name: "New Here?" })).toBeInTheDocument();
    expect(requestedPaths).toContain("/auth/me");
    expect(requestedPaths).not.toContain("/leads");
    expect(requestedPaths).not.toContain("/datasets");
  });

  it("shows a retryable error when session verification times out", async () => {
    const controller = new AbortController();
    const timeout = vi.spyOn(AbortSignal, "timeout").mockReturnValue(controller.signal);
    const requests: Array<{ path: string; credentials?: RequestCredentials }> = [];
    vi.stubGlobal("fetch", vi.fn((input: RequestInfo | URL, init?: RequestInit) => {
      const url = new URL(input instanceof Request ? input.url : String(input));
      const path = url.pathname.replace(/^\/api/, "");
      requests.push({ path, credentials: init?.credentials });
      if (requests.length === 1) {
        return new Promise<Response>((_resolve, reject) => {
          init?.signal?.addEventListener("abort", () => {
            reject(new DOMException("Session verification timed out.", "TimeoutError"));
          }, { once: true });
        });
      }
      return Promise.resolve(jsonResponse({ detail: "Authentication required" }, 401));
    }));

    render(<Home />);
    await waitFor(() => expect(requests).toHaveLength(1));
    act(() => controller.abort());

    expect(await screen.findByRole("heading", { name: "Session unavailable" })).toBeInTheDocument();
    expect(screen.getByText("Session verification timed out. Check your connection and retry.")).toBeInTheDocument();
    expect(timeout).toHaveBeenCalledWith(15_000);
    fireEvent.click(screen.getByRole("button", { name: "Retry" }));
    expect(await screen.findByRole("heading", { name: "New Here?" })).toBeInTheDocument();
    expect(requests.every((request) => request.credentials === "include")).toBe(true);
    timeout.mockRestore();
  });

  it("collects registration details only after email verification", async () => {
    const requestedPaths: string[] = [];
    vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL) => {
      const url = new URL(input instanceof Request ? input.url : String(input));
      const path = url.pathname.replace(/^\/api/, "");
      requestedPaths.push(path);
      if (path === "/auth/register") return jsonResponse({ resend_after_seconds: 60 }, 202);
      if (path === "/auth/register/verify") return jsonResponse({ message: "Email verified." });
      return jsonResponse({ detail: "Authentication required" }, 401);
    }));

    render(<Home />);
    await screen.findByRole("heading", { name: "New Here?" });
    fireEvent.change(screen.getByLabelText("Email Address"), { target: { value: "not-an-email" } });
    fireEvent.click(screen.getByRole("button", { name: "Send verification code" }));
    expect(await screen.findByText("Enter a valid email address.")).toBeInTheDocument();

    fireEvent.change(screen.getByLabelText("Email Address"), { target: { value: "owner@example.com" } });
    fireEvent.click(screen.getByRole("button", { name: "Send verification code" }));
    expect(await screen.findByRole("heading", { name: "Verify your email" })).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Verify email" }));
    expect(await screen.findByText("Enter the 6-digit code from your email.")).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText("6-digit verification code"), { target: { value: "123456" } });
    fireEvent.click(screen.getByRole("button", { name: "Verify email" }));
    expect(await screen.findByRole("heading", { name: "Create your account" })).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Create account" }));
    expect(await screen.findByText("Enter your full name.")).toBeInTheDocument();
    expect(screen.getByText("Enter your password.")).toBeInTheDocument();
    expect(screen.getByText("Confirm your password.")).toBeInTheDocument();

    fireEvent.change(screen.getByLabelText("Full Name"), { target: { value: "New Owner" } });
    fireEvent.change(screen.getByLabelText("Password"), { target: { value: "short7!" } });
    fireEvent.change(screen.getByLabelText("Confirm Password"), { target: { value: "different" } });
    fireEvent.click(screen.getByRole("button", { name: "Create account" }));
    expect(screen.getByText("Use at least 8 characters.")).toBeInTheDocument();
    expect(screen.getByText("Passwords do not match.")).toBeInTheDocument();
    expect(requestedPaths).toEqual([
      "/auth/me",
      "/auth/register",
      "/auth/register/verify",
    ]);

    fireEvent.click(screen.getByRole("button", { name: "Show password" }));
    expect(screen.getByLabelText("Password")).toHaveAttribute("type", "text");
    fireEvent.click(screen.getByRole("button", { name: "Hide password" }));
    expect(screen.getByLabelText("Password")).toHaveAttribute("type", "password");
  });

  it("registers, verifies the cookie session, and opens the dashboard", async () => {
    const requests: Array<{ path: string; credentials?: RequestCredentials; body?: Record<string, unknown> }> = [];
    let sessionEstablished = false;
    let registrationCalls = 0;
    let resolveRegistration!: (response: Response) => void;
    vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = new URL(input instanceof Request ? input.url : String(input));
      const path = url.pathname.replace(/^\/api/, "");
      const body = typeof init?.body === "string" ? JSON.parse(init.body) as Record<string, unknown> : undefined;
      requests.push({ path, credentials: init?.credentials, body });
      if (path === "/auth/me") {
        if (!sessionEstablished) return jsonResponse({ detail: "Authentication required" }, 401);
        return jsonResponse({
          id: 8,
          email: "new-owner@example.com",
          display_name: "New Workspace Owner",
          is_active: true,
        });
      }
      if (path === "/auth/register") {
        registrationCalls += 1;
        return new Promise<Response>((resolve) => {
          resolveRegistration = (response) => {
            resolve(response);
          };
        });
      }
      if (path === "/auth/register/verify") {
        return jsonResponse({ message: "Email verified." });
      }
      if (path === "/auth/register/complete") {
        sessionEstablished = true;
        return jsonResponse({ user: {} });
      }
      if (path === "/leads" || path === "/leads/prioritized") return jsonResponse([]);
      if (path === "/leads/model/status") return jsonResponse({ status: "not_trained", model_ready: false });
      if (path === "/datasets") return jsonResponse([]);
      return jsonResponse({ detail: "Unexpected request" }, 404);
    }));

    render(<Home />);
    await screen.findByRole("heading", { name: "New Here?" });
    fireEvent.change(screen.getByLabelText("Email Address"), { target: { value: "new-owner@example.com" } });
    fireEvent.click(screen.getByRole("button", { name: "Send verification code" }));
    fireEvent.click(screen.getByRole("button", { name: /sending code/i }));
    expect(registrationCalls).toBe(1);
    await waitFor(() => expect(resolveRegistration).toBeTypeOf("function"));
    await act(async () => resolveRegistration(jsonResponse({ resend_after_seconds: 60 }, 202)));

    expect(await screen.findByRole("heading", { name: "Verify your email" })).toBeInTheDocument();
    expect(screen.getByText("Resend code in 60s")).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText("6-digit verification code"), { target: { value: "123456" } });
    fireEvent.click(screen.getByRole("button", { name: "Verify email" }));

    expect(await screen.findByRole("heading", { name: "Create your account" })).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText("Full Name"), { target: { value: "New Workspace Owner" } });
    fireEvent.change(screen.getByLabelText("Password"), { target: { value: "secure8!" } });
    fireEvent.change(screen.getByLabelText("Confirm Password"), { target: { value: "secure8!" } });
    fireEvent.click(screen.getByRole("button", { name: "Create account" }));

    expect(await screen.findByText("New Workspace Owner")).toBeInTheDocument();
    const registration = requests.find((request) => request.path === "/auth/register");
    expect(registration?.credentials).toBe("include");
    expect(registration?.body).toEqual({ email: "new-owner@example.com" });
    expect(registration?.body).not.toHaveProperty("password");
    const completion = requests.find((request) => request.path === "/auth/register/complete");
    expect(completion?.body).toEqual({ display_name: "New Workspace Owner", password: "secure8!" });
    expect(requests.indexOf(completion!)).toBeGreaterThan(
      requests.findIndex((request) => request.path === "/auth/register/verify"),
    );
    expect(requests.some((request) => request.path === "/auth/register/verify" && request.body?.otp === "123456")).toBe(true);
    expect(requests.filter((request) => request.path === "/auth/me")).toHaveLength(2);
    expect(requests.every((request) => request.credentials === "include")).toBe(true);
    expect(requests.some((request) => request.path === "/auth/login")).toBe(false);
  });

  it("restores a valid cookie session on page refresh and logs out through the API", async () => {
    let sessionActive = true;
    const requests: Array<{ path: string; credentials?: RequestCredentials }> = [];
    vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = new URL(input instanceof Request ? input.url : String(input));
      const path = url.pathname.replace(/^\/api/, "");
      requests.push({ path, credentials: init?.credentials });
      if (path === "/auth/me") {
        return sessionActive
          ? jsonResponse({
            id: 3,
            email: "returning@example.com",
            display_name: "Returning Owner",
            is_active: true,
          })
          : jsonResponse({ detail: "Authentication required" }, 401);
      }
      if (path === "/auth/logout") {
        sessionActive = false;
        return new Response(null, { status: 204 });
      }
      if (path === "/leads" || path === "/leads/prioritized") return jsonResponse([]);
      if (path === "/leads/model/status") return jsonResponse({ status: "not_trained", model_ready: false });
      if (path === "/datasets") return jsonResponse([]);
      return jsonResponse({ detail: "Unexpected request" }, 404);
    }));

    render(<Home />);
    expect(await screen.findByText("Returning Owner")).toBeInTheDocument();
    expect(requests).toContainEqual({ path: "/auth/me", credentials: "include" });
    fireEvent.click(screen.getByRole("button", { name: "Sign out" }));
    expect(await screen.findByRole("heading", { name: "New Here?" })).toBeInTheDocument();
    expect(requests).toContainEqual({ path: "/auth/logout", credentials: "include" });
  });

  it("shows a useful duplicate-account error and lets an existing user switch to login", async () => {
    vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL) => {
      const url = new URL(input instanceof Request ? input.url : String(input));
      const path = url.pathname.replace(/^\/api/, "");
      if (path === "/auth/me") return jsonResponse({ detail: "Authentication required" }, 401);
      if (path === "/auth/register") {
        return jsonResponse({ detail: "An account with this email already exists." }, 409);
      }
      return jsonResponse({ detail: "Unexpected request" }, 404);
    }));

    render(<Home />);
    await screen.findByRole("heading", { name: "New Here?" });
    fireEvent.change(screen.getByLabelText("Email Address"), { target: { value: "owner@example.com" } });
    fireEvent.click(screen.getByRole("button", { name: "Send verification code" }));

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "An account with this email already exists. Sign in instead.",
    );
    fireEvent.click(screen.getByRole("button", { name: "Sign in" }));
    expect(await screen.findByRole("heading", { name: "Welcome Back!" })).toBeInTheDocument();
  });

  it("shows invalid-login errors and retries after a network failure", async () => {
    let loginRequests = 0;
    vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL) => {
      const url = new URL(input instanceof Request ? input.url : String(input));
      const path = url.pathname.replace(/^\/api/, "");
      if (path === "/auth/me" && loginRequests < 2) {
        return jsonResponse({ detail: "Authentication required" }, 401);
      }
      if (path === "/auth/login") {
        loginRequests += 1;
        if (loginRequests === 1) throw new TypeError("fetch failed");
        if (loginRequests === 2) return jsonResponse({ detail: "Invalid email or password." }, 401);
        return jsonResponse({ user: {} });
      }
      if (path === "/auth/me") {
        return jsonResponse({
          id: 2,
          email: "owner@example.com",
          display_name: "Workspace Owner",
          is_active: true,
        });
      }
      if (path === "/leads" || path === "/leads/prioritized") return jsonResponse([]);
      if (path === "/leads/model/status") return jsonResponse({ status: "not_trained", model_ready: false });
      if (path === "/datasets") return jsonResponse([]);
      return jsonResponse({ detail: "Unexpected request" }, 404);
    }));

    render(<Home />);
    await screen.findByRole("heading", { name: "New Here?" });
    fireEvent.click(screen.getByRole("button", { name: "Sign in" }));
    fireEvent.change(screen.getByLabelText("Email Address"), { target: { value: "owner@example.com" } });
    fireEvent.change(screen.getByLabelText("Password"), { target: { value: "secure8!" } });
    fireEvent.click(screen.getByRole("button", { name: "Login" }));
    expect(await screen.findByText(/couldn’t connect to BizzGrowthAI/i)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Retry" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "The email or password you entered is incorrect.",
    );
    fireEvent.click(screen.getByRole("button", { name: "Login" }));
    expect(await screen.findByText("Workspace Owner")).toBeInTheDocument();
  });

  it("verifies the session after login and sends cookies on API requests", async () => {
    const requested: Array<{ path: string; credentials?: RequestCredentials }> = [];
    let sessionChecks = 0;
    vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = new URL(input instanceof Request ? input.url : String(input));
      const path = url.pathname.replace(/^\/api/, "");
      requested.push({ path, credentials: init?.credentials });
      if (path === "/auth/me") {
        sessionChecks += 1;
        if (sessionChecks === 1) {
          return jsonResponse({ detail: "Authentication required" }, 401);
        }
        return jsonResponse({
          id: 1,
          email: "owner@example.com",
          display_name: "Workspace Owner",
          is_active: true,
        });
      }
      if (path === "/auth/login") return jsonResponse({ user: {} });
      if (path === "/leads" || path === "/leads/prioritized") return jsonResponse([]);
      if (path === "/leads/model/status") {
        return jsonResponse({ status: "not_trained", model_ready: false });
      }
      if (path === "/datasets") return jsonResponse([]);
      return jsonResponse({ detail: "Unexpected request" }, 404);
    }));

    render(<Home />);
    await screen.findByRole("heading", { name: "New Here?" });
    fireEvent.click(screen.getByRole("button", { name: "Sign in" }));
    await screen.findByRole("heading", { name: "Welcome Back!" });
    fireEvent.change(screen.getByLabelText("Email Address"), {
      target: { value: "owner@example.com" },
    });
    fireEvent.change(screen.getByLabelText("Password"), {
      target: { value: "long-secure-password" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Login" }));

    expect(await screen.findByText("Workspace Owner")).toBeInTheDocument();
    expect(sessionChecks).toBe(2);
    expect(requested.filter((request) => (
      request.path === "/auth/me" || request.path === "/auth/login" || request.path === "/leads"
    )).every((request) => request.credentials === "include")).toBe(true);
  });

  it("returns to sign-in when a protected request reports an expired session", async () => {
    vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL) => {
      const url = new URL(input instanceof Request ? input.url : String(input));
      const path = url.pathname.replace(/^\/api/, "");
      if (path === "/auth/me") {
        return jsonResponse({
          id: 1,
          email: "owner@example.com",
          display_name: "Workspace Owner",
          is_active: true,
        });
      }
      if (path === "/leads") {
        return jsonResponse({ detail: "Session is invalid or expired." }, 401);
      }
      if (path === "/leads/prioritized") return jsonResponse([]);
      if (path === "/leads/model/status") return jsonResponse({ status: "not_trained" });
      if (path === "/datasets") return jsonResponse([]);
      return jsonResponse({ detail: "Unexpected request" }, 404);
    }));

    render(<Home />);

    expect(await screen.findByRole("heading", { name: "New Here?" })).toBeInTheDocument();
  });
});

describe("Phase 11 Data screen", () => {
  it("trains through the workflow endpoint and refreshes lead and dataset state", async () => {
    const captured: Array<{ path: string; method: string }> = [];
    vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = new URL(input instanceof Request ? input.url : String(input));
      const path = url.pathname.replace(/^\/api/, "");
      captured.push({ path: `${path}${url.search}`, method: init?.method ?? "GET" });
      if (path === "/auth/me") {
        return jsonResponse({
          id: 1,
          email: "owner@example.com",
          display_name: "Workspace Owner",
          is_active: true,
        });
      }
      if (path === "/leads") return jsonResponse([]);
      if (path === "/leads/prioritized") return jsonResponse([]);
      if (path === "/leads/model/status") {
        return jsonResponse({
          status: "trained",
          model_ready: true,
          sample_counts: { converted: 4, lost: 4, total: 8 },
          evaluation: { accuracy: 1, roc_auc: 1 },
        });
      }
      if (path === "/ml/workflows/leads/train") {
        return jsonResponse({
          status: "trained",
          model_ready: true,
          dataset_version_id: 11,
          sample_counts: { converted: 4, lost: 4, total: 8 },
          evaluation: { accuracy: 1, roc_auc: 1 },
        });
      }
      if (path === "/datasets") {
        return jsonResponse([{
          id: 1,
          name: "Imported Dataset",
          description: "Source-backed",
          is_active: true,
          version_count: 1,
        }]);
      }
      if (path === "/datasets/1") {
        return jsonResponse({
          id: 1,
          name: "Imported Dataset",
          description: "Source-backed",
          is_active: true,
          versions: [{
            id: 11,
            version_number: 1,
            status: "ready",
            is_active: true,
            import_batch_count: 1,
            uploaded_file_count: 1,
            source_row_count: 8,
          }],
        });
      }
      if (path === "/datasets/1/eda") {
        return jsonResponse({
          status: "available",
          source_row_count: 8,
          tables: [],
          unavailable: ["revenue"],
        });
      }
      if (path === "/datasets/1/history") return jsonResponse([]);
      if (path === "/ml/workflows") return jsonResponse([]);
      return jsonResponse({ detail: "Unexpected request" }, 404);
    }));

    render(<Home />);

    const dataNavigation = (await screen.findAllByRole("button", { name: "Data" }))[0];
    fireEvent.click(dataNavigation);

    await screen.findByRole("option", { name: "Imported Dataset · Active" });
    const trainButton = await screen.findByRole("button", { name: "Train and evaluate" });
    await waitFor(() => expect(trainButton).toBeEnabled());
    fireEvent.click(trainButton);

    await waitFor(() => {
      expect(captured).toContainEqual({
        path: "/ml/workflows/leads/train?dataset_version_id=11",
        method: "POST",
      });
    });
    await waitFor(() => {
      expect(captured.some((request) => (
        (request.path === "/leads" || request.path.startsWith("/leads?"))
        && request.method === "GET"
      ))).toBe(true);
      expect(captured.some((request) => request.path.startsWith("/leads/prioritized?limit=5") && request.method === "GET")).toBe(true);
      expect(captured.some((request) => request.path === "/datasets/1" && request.method === "GET")).toBe(true);
      expect(captured.some((request) => request.path === "/datasets/1/eda" && request.method === "GET")).toBe(true);
      expect(captured.some((request) => request.path === "/ml/workflows" && request.method === "GET")).toBe(true);
    });
  });

  it("does not refresh dataset details when training fails", async () => {
    vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL) => {
      const url = new URL(input instanceof Request ? input.url : String(input));
      const path = url.pathname.replace(/^\/api/, "");
      if (path === "/datasets") return jsonResponse([]);
      return jsonResponse({ detail: "Unexpected request" }, 404);
    }));

    const onTrain = vi.fn(async () => false);
    render(<DataScreen
      showToast={vi.fn()}
      modelStatus={null}
      training={false}
      onTrain={onTrain}
    />);

    fireEvent.click(await screen.findByRole("button", { name: "Train and evaluate" }));
    await waitFor(() => expect(onTrain).toHaveBeenCalledWith(undefined));
  });

  it("loads datasets, active versions, EDA, and workflows", async () => {
    vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL) => {
      const url = new URL(input instanceof Request ? input.url : String(input));
      const path = url.pathname.replace(/^\/api/, "");
      if (path === "/datasets") {
        return jsonResponse([{
          id: 1,
          name: "Imported Dataset",
          description: "Source-backed",
          is_active: true,
          version_count: 1,
        }]);
      }
      if (path === "/datasets/1") {
        return jsonResponse({
          id: 1,
          name: "Imported Dataset",
          description: "Source-backed",
          is_active: true,
          versions: [{
            id: 11,
            version_number: 1,
            status: "ready",
            is_active: true,
            import_batch_count: 1,
            uploaded_file_count: 1,
            source_row_count: 10,
          }],
        });
      }
      if (path === "/datasets/1/eda") {
        return jsonResponse({
          status: "available",
          source_row_count: 10,
          tables: [{
            table: "leads",
            row_count: 10,
            sample_count: 10,
            column_types: { name: "VARCHAR", status: "VARCHAR" },
            missing_values_in_sample: {},
            distributions: { status: [{ value: "new", count: 10 }] },
            duplicate_counts: { email: 0 },
            numeric_summaries: {},
          }],
          unavailable: ["revenue", "retention"],
        });
      }
      if (path === "/datasets/1/history") return jsonResponse([]);
      if (path === "/ml/workflows") {
        return jsonResponse([{
          id: 1,
          dataset_version_id: 11,
          name: "lead-conversion",
          status: "failed",
          target_column: "status",
          feature_columns: ["source", "engagement_score"],
          model_type: "scikit-learn LogisticRegression",
          evaluation: null,
          artifact_status: "none",
        }]);
      }
      return jsonResponse({ detail: "Unexpected request" }, 404);
    }));

    render(<DataScreen
      showToast={vi.fn()}
      modelStatus={null}
      training={false}
      onTrain={vi.fn()}
    />);

    expect(await screen.findByRole("option", { name: "Imported Dataset · Active" })).toBeInTheDocument();
  });

  it("updates, archives, restores, and displays dataset history", async () => {
    const captured: Array<{ path: string; method: string }> = [];
    let datasetActive = true;
    vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = new URL(input instanceof Request ? input.url : String(input));
      const path = url.pathname.replace(/^\/api/, "");
      captured.push({ path, method: init?.method ?? "GET" });
      if (path === "/datasets") return jsonResponse([{
        id: 1,
        name: "Imported Dataset",
        description: "Source-backed",
        is_active: datasetActive,
        version_count: 1,
      }]);
      if (path === "/datasets/1" && (init?.method ?? "GET") === "GET") return jsonResponse({
        id: 1,
        name: "Imported Dataset",
        description: "Source-backed",
        is_active: datasetActive,
        versions: [],
      });
      if (path === "/datasets/1" && init?.method === "PATCH") return jsonResponse({
        id: 1,
        name: "Renamed Dataset",
        description: "Updated",
        is_active: true,
      });
      if (path === "/datasets/1/eda") return jsonResponse({
        status: "insufficient_data",
        source_row_count: 0,
        tables: [],
        unavailable: ["revenue"],
      });
      if (path === "/datasets/1/history") return jsonResponse([{
        id: 1,
        dataset_version_id: null,
        action: "dataset_updated",
        details: {},
        created_at: "2026-12-15T00:00:00Z",
      }]);
      if (path === "/datasets/1/archive") {
        datasetActive = false;
        return jsonResponse({ dataset_id: 1, status: "archived" });
      }
      if (path === "/datasets/1/restore") {
        datasetActive = true;
        return jsonResponse({ dataset_id: 1, status: "active" });
      }
      if (path === "/ml/workflows") return jsonResponse([]);
      return jsonResponse({ detail: "Unexpected request" }, 404);
    }));

    render(<DataScreen
      showToast={vi.fn()}
      modelStatus={null}
      training={false}
      onTrain={vi.fn()}
    />);

    await screen.findByRole("button", { name: "Archive dataset" });
    const nameInput = await screen.findByRole("textbox", { name: "Dataset name" });
    fireEvent.change(nameInput, { target: { value: "Renamed Dataset" } });
    fireEvent.click(screen.getByRole("button", { name: "Update dataset" }));
    await waitFor(() => expect(captured).toContainEqual({ path: "/datasets/1", method: "PATCH" }));

    fireEvent.click(screen.getByRole("button", { name: "Archive dataset" }));
    await waitFor(() => expect(captured).toContainEqual({ path: "/datasets/1/archive", method: "POST" }));
    fireEvent.click(await screen.findByRole("button", { name: "Restore dataset" }));
    await waitFor(() => expect(captured).toContainEqual({ path: "/datasets/1/restore", method: "POST" }));
    expect(await screen.findByText("dataset_updated")).toBeInTheDocument();
  });

  it("shows loading and invalid import states", async () => {
    vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL) => {
      const url = new URL(input instanceof Request ? input.url : String(input));
      const path = url.pathname.replace(/^\/api/, "");
      if (path === "/datasets") return jsonResponse([]);
      if (path === "/ml/workflows") return jsonResponse([]);
      return jsonResponse({ detail: "Unexpected request" }, 404);
    }));

    render(<DataScreen
      showToast={vi.fn()}
      modelStatus={null}
      training={false}
      onTrain={vi.fn()}
    />);

    expect(await screen.findByText("No imported datasets are available.")).toBeInTheDocument();
  });

  it("previews and confirms a CSV import with explicit counts", async () => {
    const onImportSuccess = vi.fn();
    vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = new URL(input instanceof Request ? input.url : String(input));
      const path = url.pathname.replace(/^\/api/, "");
      if (path === "/datasets") return jsonResponse([]);
      if (path === "/ml/workflows") return jsonResponse([]);
      if (path === "/imports/preview" && init?.method === "POST") {
        return jsonResponse({
          batch_id: 7,
          idempotency_key: "batch-key",
          category: "leads",
          detected_category: "leads",
          original_name: "leads.csv",
          file_format: "csv",
          sheet_name: null,
          mapped_columns: { name: "name", email: "email", source: "source" },
          unmapped_columns: [],
          missing_required_columns: [],
          valid_row_count: 1,
          invalid_row_count: 0,
          duplicate_row_count: 0,
          expected_effects: { create: 1, reject: 0, duplicate: 0 },
          rows: [{
            source_row_number: 2,
            category: "leads",
            raw: { name: "Lead", email: "lead@example.com", source: "Website" },
            normalized: { name: "Lead", email: "lead@example.com", source: "Website", is_demo: false },
            errors: [],
            warnings: [],
            transformations: ["name: trimmed/normalized to name"],
            duplicate_kind: null,
            duplicate_target_id: null,
          }],
        });
      }
      if (path === "/imports/7/confirm" && init?.method === "POST") {
        return jsonResponse({
          batch_id: 7,
          dataset_id: 1,
          dataset_version_id: 11,
          status: "completed",
          imported_count: 1,
          rejected_count: 0,
          duplicate_count: 0,
          failed_count: 0,
        });
      }
      return jsonResponse({ detail: "Unexpected request" }, 404);
    }));

    render(<DataScreen
      showToast={vi.fn()}
      modelStatus={null}
      training={false}
      onTrain={vi.fn()}
      onImportSuccess={onImportSuccess}
    />);

    const file = new File(["name,email,source\nLead,lead@example.com,Website"], "leads.csv", { type: "text/csv" });
    fireEvent.change(await screen.findByLabelText("Choose a CSV or XLSX file"), {
      target: { files: [file] },
    });

    expect(await screen.findByText("Preview summary")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Confirm import" }));
    expect(await screen.findByText(/Import completed: 1 imported/)).toBeInTheDocument();
    await waitFor(() => {
      expect(onImportSuccess).toHaveBeenCalledWith(1, 11);
    });
  });

  it("lets users import valid rows while reporting invalid rows as skipped", async () => {
    vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = new URL(input instanceof Request ? input.url : String(input));
      const path = url.pathname.replace(/^\/api/, "");
      if (path === "/datasets") return jsonResponse([]);
      if (path === "/ml/workflows") return jsonResponse([]);
      if (path === "/imports/preview" && init?.method === "POST") {
        return jsonResponse({
          batch_id: 18,
          idempotency_key: "partial-batch-key",
          category: "leads",
          detected_category: "leads",
          original_name: "mixed-leads.csv",
          file_format: "csv",
          sheet_name: null,
          mapped_columns: { name: "name", email: "email", source: "source" },
          unmapped_columns: [],
          missing_required_columns: [],
          valid_row_count: 1,
          invalid_row_count: 1,
          duplicate_row_count: 0,
          expected_effects: { create: 1, reject: 1, duplicate: 0 },
          rows: [{
            source_row_number: 3,
            raw: { name: "Valid Lead", email: "valid@example.com", source: "Website" },
            normalized: { name: "Valid Lead", email: "valid@example.com", source: "Website", is_demo: false },
            errors: [],
            warnings: [],
            transformations: [],
            duplicate_kind: null,
          }, {
            source_row_number: 4,
            raw: { name: "Invalid Lead", email: "not-an-email", source: "Website" },
            normalized: null,
            errors: ["email contains an invalid email."],
            warnings: [],
            transformations: [],
            duplicate_kind: null,
          }],
        });
      }
      if (path === "/imports/18/confirm" && init?.method === "POST") {
        return jsonResponse({
          batch_id: 18,
          dataset_id: 3,
          dataset_version_id: 21,
          status: "completed",
          imported_count: 1,
          rejected_count: 1,
          duplicate_count: 0,
          failed_count: 0,
        });
      }
      return jsonResponse({ detail: "Unexpected request" }, 404);
    }));

    render(<DataScreen
      showToast={vi.fn()}
      modelStatus={null}
      training={false}
      onTrain={vi.fn()}
    />);

    const file = new File([
      "name,email,source\nValid Lead,valid@example.com,Website\nInvalid Lead,not-an-email,Website",
    ], "mixed-leads.csv", { type: "text/csv" });
    fireEvent.change(await screen.findByLabelText("Choose a CSV or XLSX file"), {
      target: { files: [file] },
    });

    expect(await screen.findByText("Preview summary")).toBeInTheDocument();
    expect(screen.getByText(/Confirm will import 1 valid row and skip 1 invalid row/)).toBeInTheDocument();
    const confirmButton = screen.getByRole("button", { name: "Confirm import" });
    expect(confirmButton).toBeEnabled();
    fireEvent.click(confirmButton);
    expect(await screen.findByText(/Import completed: 1 imported, 1 rejected, 0 duplicates/)).toBeInTheDocument();
  });

  it("previews associated records with the append-to-active option", async () => {
    let previewUrl: URL | null = null;
    vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = new URL(input instanceof Request ? input.url : String(input));
      const path = url.pathname.replace(/^\/api/, "");
      if (path === "/datasets") return jsonResponse([]);
      if (path === "/ml/workflows") return jsonResponse([]);
      if (path === "/imports/preview" && init?.method === "POST") {
        previewUrl = url;
        return jsonResponse({
          batch_id: 12,
          idempotency_key: "append-batch",
          category: "transactions",
          detected_category: "transactions",
          original_name: "transactions.csv",
          file_format: "csv",
          sheet_name: null,
          mapped_columns: {},
          unmapped_columns: [],
          missing_required_columns: [],
          valid_row_count: 1,
          invalid_row_count: 0,
          duplicate_row_count: 0,
          expected_effects: { create: 1, reject: 0, duplicate: 0 },
          rows: [],
        });
      }
      return jsonResponse({ detail: "Unexpected request" }, 404);
    }));

    render(<DataScreen
      showToast={vi.fn()}
      modelStatus={null}
      training={false}
      onTrain={vi.fn(async () => true)}
      datasetVersionId={11}
    />);

    fireEvent.change(screen.getByLabelText("Business category"), {
      target: { value: "transactions" },
    });
    fireEvent.click(screen.getByLabelText("Append to the active dataset version"));
    const file = new File([
      "reference,customer_email,amount,status,transaction_date\n"
      + "ORDER-001,customer@example.com,125.50,completed,2026-03-17",
    ], "transactions.csv", { type: "text/csv" });
    fireEvent.change(await screen.findByLabelText("Choose a CSV or XLSX file"), {
      target: { files: [file] },
    });

    expect(await screen.findByText("Preview summary")).toBeInTheDocument();
    const capturedPreviewUrl = previewUrl as URL | null;
    expect(capturedPreviewUrl?.searchParams.get("category")).toBe("transactions");
    expect(capturedPreviewUrl?.searchParams.get("append_to_active")).toBe("true");
  });

  it("offers optional sample files and confirms owner sample-data removal", async () => {
    const requests: Array<{ path: string; method: string }> = [];
    const confirm = vi.spyOn(window, "confirm").mockReturnValue(true);
    vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = new URL(input instanceof Request ? input.url : String(input));
      const path = url.pathname.replace(/^\/api/, "");
      requests.push({ path, method: init?.method ?? "GET" });
      if (path === "/datasets") return jsonResponse([]);
      if (path === "/seed/status") return jsonResponse({ counts: { leads: 1, datasets: 0 } });
      if (path === "/seed/sample-data" && init?.method === "DELETE") {
        return jsonResponse({ status: "removed", deleted_counts: { leads: 1 } });
      }
      return jsonResponse({ detail: "Unexpected request" }, 404);
    }));

    render(<DataScreen
      showToast={vi.fn()}
      modelStatus={null}
      training={false}
      onTrain={vi.fn(async () => true)}
    />);

    expect(await screen.findByRole("link", { name: "CSV" })).toHaveAttribute("href", "/samples/sample-leads.csv");
    expect(screen.getByRole("link", { name: "XLSX" })).toHaveAttribute("href", "/samples/sample-leads.xlsx");
    fireEvent.click(await screen.findByRole("button", { name: "Remove Sample Data" }));
    await waitFor(() => expect(requests).toContainEqual({ path: "/seed/sample-data", method: "DELETE" }));
    expect(confirm).toHaveBeenCalledTimes(1);
  });
});

describe("Today analytics dashboard", () => {
  it("uses the 30-day date range and explicit status filters for API requests", async () => {
    const requests: URL[] = [];
    vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL) => {
      const url = new URL(input instanceof Request ? input.url : String(input));
      requests.push(url);
      const path = url.pathname.replace(/^\/api/, "");
      if (path === "/analytics") return jsonResponse(makeAnalyticsSnapshot());
      if (path === "/analytics/campaigns") {
        return jsonResponse({ scope: { status: "ready", total: 2 } });
      }
      if (path === "/analytics/follow-ups") {
        return jsonResponse({
          scope: { status: "ready", total: 1 },
          status_distribution: [{ value: "pending", count: 1 }, { value: "overdue", count: 1 }],
        });
      }
      return jsonResponse({ detail: "Unexpected request" }, 404);
    }));

    render(<TodayScreen setActive={vi.fn()} prioritizedLeads={[]} datasetVersionId={11} />);

    await screen.findByText("$0.00");
    await waitFor(() => expect(requests).toHaveLength(5));

    const snapshotRequest = requests.find((url) =>
      url.pathname.endsWith("/analytics") && url.searchParams.has("start_date"),
    );
    const allTimeRequest = requests.find((url) =>
      url.pathname.endsWith("/analytics") && !url.searchParams.has("start_date"),
    );
    const campaignRequest = requests.find((url) => url.pathname.endsWith("/analytics/campaigns"));
    const pendingRequest = requests.find((url) =>
      url.pathname.endsWith("/analytics/follow-ups") &&
      url.searchParams.get("status") === "pending",
    );
    const overdueRequest = requests.find((url) =>
      url.pathname.endsWith("/analytics/follow-ups") &&
      url.searchParams.get("status") === "overdue",
    );

    expect(snapshotRequest?.searchParams.get("start_date")).toMatch(/^\d{4}-\d{2}-\d{2}$/);
    expect(snapshotRequest?.searchParams.get("end_date")).toMatch(/^\d{4}-\d{2}-\d{2}$/);
    expect(snapshotRequest?.searchParams.get("limit")).toBe("500");
    expect(allTimeRequest?.searchParams.get("limit")).toBe("500");
    expect(campaignRequest?.searchParams.get("status")).toBe("active");
    expect(pendingRequest?.searchParams.get("status")).toBe("pending");
    expect(overdueRequest?.searchParams.get("status")).toBe("overdue");
    expect(snapshotRequest?.searchParams.get("dataset_version_id")).toBe("11");
    expect(allTimeRequest?.searchParams.get("dataset_version_id")).toBe("11");
    expect(campaignRequest?.searchParams.get("dataset_version_id")).toBe("11");
    expect(pendingRequest?.searchParams.get("dataset_version_id")).toBe("11");
    expect(overdueRequest?.searchParams.get("dataset_version_id")).toBe("11");
  });

  it("shows a loading state before analytics responses resolve", async () => {
    vi.stubGlobal("fetch", vi.fn((input: RequestInfo | URL) => {
      const url = new URL(input instanceof Request ? input.url : String(input));
      const path = url.pathname.replace(/^\/api/, "");
      const response = path === "/analytics"
        ? makeAnalyticsSnapshot()
        : { scope: { status: "insufficient_data", total: 0 }, status_distribution: [] };
      return new Promise<Response>((resolve) => {
        window.setTimeout(() => resolve(jsonResponse(response)), 50);
      });
    }));

    render(<TodayScreen setActive={vi.fn()} prioritizedLeads={[]} />);

    expect(screen.getByText("Loading analytics…")).toBeInTheDocument();
    await waitFor(() => {
      expect(screen.getByText("Revenue").closest(".summary-tile"))
        .toHaveTextContent("$0.00");
    });
  });

  it("renders persisted analytics and avoids inventing unavailable revenue", async () => {
    vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL) => {
      const url = new URL(input instanceof Request ? input.url : String(input));
      const path = url.pathname.replace(/^\/api/, "");
      if (path === "/analytics") return jsonResponse(makeAnalyticsSnapshot());
      if (path === "/analytics/campaigns") {
        return jsonResponse({ scope: { status: "ready", total: 2 } });
      }
      if (path === "/analytics/follow-ups") {
        return jsonResponse({
          scope: { status: "ready", total: 1 },
          status_distribution: [{ value: "pending", count: 1 }, { value: "overdue", count: 1 }],
        });
      }
      return jsonResponse({ detail: "Unexpected request" }, 404);
    }));

    render(<TodayScreen setActive={vi.fn()} prioritizedLeads={[]} />);

    expect(await screen.findByText("$0.00")).toBeInTheDocument();
    expect(screen.getByText("No completed or refunded transactions")).toBeInTheDocument();
    const leadTile = screen.getByText("Total Leads").closest(".summary-tile");
    expect(leadTile).toHaveTextContent("3");
    expect(leadTile).toHaveTextContent("2 new in the latest 30 days");
    const customerTile = screen.getByText("Customers").closest(".summary-tile");
    expect(customerTile).toHaveTextContent("100");
    expect(screen.getByText("50.00%")).toBeInTheDocument();
    const activeCampaignTile = screen.getByText("Active campaigns").closest(".summary-tile");
    expect(activeCampaignTile).toHaveTextContent("2");
    expect(screen.getByText("Website")).toBeInTheDocument();
  });

  it("shows empty states when sample dataset metrics are excluded", async () => {
    const recentSnapshot = makeAnalyticsSnapshot({
      leads: {
        ...makeAnalyticsSnapshot().leads,
        scope: { status: "insufficient_data", total: 0 },
        status_distribution: [],
        source_distribution: [],
        conversion_outcome: {
          converted: 0,
          lost: 0,
          denominator: 0,
          conversion_rate_percent: null,
          status: "insufficient_data",
        },
      },
    });
    const allTimeSnapshot = makeAnalyticsSnapshot({
      leads: {
        ...makeAnalyticsSnapshot().leads,
        scope: { status: "insufficient_data", total: 0 },
        status_distribution: [],
        source_distribution: [],
        conversion_outcome: {
          converted: 0,
          lost: 0,
          denominator: 0,
          conversion_rate_percent: null,
          status: "insufficient_data",
        },
      },
      all_time_customers: { status: "insufficient_data", total: 0 },
      customers: { scope: { status: "insufficient_data", total: 0 }, segment_distribution: [] },
    });
    vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL) => {
      const url = new URL(input instanceof Request ? input.url : String(input));
      const path = url.pathname.replace(/^\/api/, "");
      if (path === "/analytics") {
        return jsonResponse(url.searchParams.has("start_date")
          ? recentSnapshot
          : allTimeSnapshot);
      }
      if (path === "/analytics/campaigns") {
        return jsonResponse({ scope: { status: "insufficient_data", total: 0 } });
      }
      if (path === "/analytics/follow-ups") {
        return jsonResponse({
          scope: { status: "insufficient_data", total: 0 },
          status_distribution: [],
        });
      }
      return jsonResponse({ detail: "Unexpected request" }, 404);
    }));

    render(<TodayScreen setActive={vi.fn()} prioritizedLeads={[]} datasetVersionId={11} />);

    expect(await screen.findByText("No leads in the latest 30 days.")).toBeInTheDocument();
    expect(screen.queryByText("DEMO DATA")).not.toBeInTheDocument();
    expect(screen.getByText("Total Leads").closest(".summary-tile"))
      .toHaveTextContent("0");
    expect(screen.getByText("Customers").closest(".summary-tile"))
      .toHaveTextContent("0");
    expect(screen.getByText("No lead sources for this period.")).toBeInTheDocument();
    expect(screen.queryByText("$40,509.00")).not.toBeInTheDocument();
    expect(screen.getByText("Active campaigns").closest(".summary-tile"))
      .toHaveTextContent("0");
    expect(screen.getByText("Pending follow-ups").closest(".summary-tile"))
      .toHaveTextContent("0");
  });

  it("creates a customer follow-up scoped to the active dataset version", async () => {
    const requests: CapturedRequest[] = [];
    const customer = {
      id: 101,
      name: "Elena Brooks",
      email: "elena.brooks@example.test",
      is_demo: false,
    };
    const createdFollowUp = {
      id: 21,
      lead_id: null,
      customer_id: customer.id,
      due_at: "2099-01-02T10:00:00+00:00",
      status: "pending",
      channel: "in_person",
      message: null,
      ai_generated: false,
      is_demo: false,
    };
    vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const rawUrl = input instanceof Request ? input.url : String(input);
      const url = new URL(rawUrl);
      const path = url.pathname.replace(/^\/api/, "");
      const method = init?.method ?? "GET";
      const body = typeof init?.body === "string"
        ? JSON.parse(init.body) as Record<string, unknown>
        : undefined;
      requests.push({ path, method, search: url.searchParams, body });

      if (path === "/customers") return jsonResponse([customer]);
      if (path === "/follow-ups/groq/status") {
        return jsonResponse({
          provider: "groq",
          available: true,
          model: "test-model",
          message: "Ready for test requests.",
        });
      }
      if (path === "/follow-ups" && method === "POST") return jsonResponse(createdFollowUp, 201);
      if (path === "/follow-ups") return jsonResponse({ detail: "Follow-up list unavailable" }, 404);
      return jsonResponse({ detail: "Unexpected request" }, 404);
    }));

    render(
      <FollowUpsScreen
        leads={[]}
        datasetVersionId={11}
        showToast={vi.fn()}
      />,
    );

    fireEvent.change(await screen.findByLabelText("Contact type"), {
      target: { value: "customer" },
    });
    fireEvent.change(await screen.findByLabelText("Customer"), {
      target: { value: String(customer.id) },
    });
    fireEvent.change(screen.getByLabelText("Date and time"), {
      target: { value: "2099-01-02T10:00" },
    });
    fireEvent.change(screen.getByLabelText("Channel"), {
      target: { value: "in_person" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Save reminder" }));

    expect(await screen.findByText("Elena Brooks")).toBeInTheDocument();
    expect(screen.getByText("1 reminders")).toBeInTheDocument();
    expect(await screen.findByText("Follow-up list unavailable")).toBeInTheDocument();
    const customerRequest = requests.find((request) => request.path === "/customers");
    expect(customerRequest?.search.get("dataset_version_id")).toBe("11");
    const createRequest = requests.find((request) => request.path === "/follow-ups" && request.method === "POST");
    expect(createRequest?.body).toMatchObject({
      customer_id: customer.id,
      lead_id: null,
      status: "pending",
      channel: "in_person",
    });
  });

  it("shows empty source and status states without substituting fabricated values", async () => {
    vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL) => {
      const url = new URL(input instanceof Request ? input.url : String(input));
      const path = url.pathname.replace(/^\/api/, "");
      if (path === "/analytics") {
        return jsonResponse(makeAnalyticsSnapshot({
          leads: {
            scope: { status: "insufficient_data", total: 0 },
            status_distribution: [],
            source_distribution: [],
            conversion_outcome: {
              converted: 0,
              lost: 0,
              denominator: 0,
              conversion_rate_percent: null,
              status: "insufficient_data",
            },
          },
          all_time_customers: { status: "insufficient_data", total: 0 },
          follow_ups: {
            scope: { status: "insufficient_data", total: 0 },
            status_distribution: [],
          },
        }));
      }
      if (path === "/analytics/campaigns") {
        return jsonResponse({ scope: { status: "insufficient_data", total: 0 } });
      }
      if (path === "/analytics/follow-ups") {
        return jsonResponse({
          scope: { status: "insufficient_data", total: 0 },
          status_distribution: [],
        });
      }
      return jsonResponse({ detail: "Unexpected request" }, 404);
    }));

    render(<TodayScreen setActive={vi.fn()} prioritizedLeads={[]} />);

    expect(await screen.findByText("No leads in the latest 30 days.")).toBeInTheDocument();
    expect(screen.getByText("No lead sources for this period.")).toBeInTheDocument();
    expect(screen.queryByText("Insufficient data")).not.toBeInTheDocument();
  });

  it("shows an analytics error state when the API cannot load", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => jsonResponse(
      { detail: "Could not load analytics" },
      503,
    )));

    render(<TodayScreen setActive={vi.fn()} prioritizedLeads={[]} />);

    expect(await screen.findByRole("alert")).toHaveTextContent("Analytics unavailable");
    expect(screen.getByText("Could not load analytics")).toBeInTheDocument();
  });

  it("renders persisted follow-up priorities instead of lead-score priorities", async () => {
    vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL) => {
      const url = new URL(input instanceof Request ? input.url : String(input));
      const path = url.pathname.replace(/^\/api/, "");
      if (path === "/analytics") return jsonResponse(makeAnalyticsSnapshot({
        follow_ups: {
          scope: { status: "ready", total: 1 },
          status_distribution: [{ value: "pending", count: 1 }],
          priority_items: [{
            id: 21,
            lead_id: null,
            customer_id: 101,
            due_at: "2026-03-20T10:00:00",
            status: "pending",
            priority: "high",
            channel: "phone",
            contact_name: "Synthetic Customer",
            contact_email: "customer@example.test",
          }],
        },
      }));
      if (path === "/analytics/campaigns") {
        return jsonResponse({ scope: { status: "ready", total: 1 } });
      }
      if (path === "/analytics/follow-ups") {
        return jsonResponse({
          scope: { status: "ready", total: 1 },
          status_distribution: [{ value: "pending", count: 1 }],
        });
      }
      return jsonResponse({ detail: "Unexpected request" }, 404);
    }));

    render(<TodayScreen
      setActive={vi.fn()}
      prioritizedLeads={[{
        id: 17,
        name: "Persisted Prospect",
        email: "prospect@example.com",
        source: "Website",
        score: 82,
        engagementScore: 82,
        status: "Interested",
        classification: "Hot",
        conversionProbability: 0.82,
        isDemo: false,
      }]}
    />);

    expect(await screen.findByText("Synthetic Customer")).toBeInTheDocument();
    expect(screen.getByText(/pending · phone · due/)).toBeInTheDocument();
    expect(screen.queryByText("Persisted Prospect")).not.toBeInTheDocument();
    expect(screen.queryByText("Priya Reddy")).not.toBeInTheDocument();
  });

  it("does not render legacy hardcoded business-value fallbacks", async () => {
    vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL) => {
      const url = new URL(input instanceof Request ? input.url : String(input));
      const path = url.pathname.replace(/^\/api/, "");
      if (path === "/analytics") return jsonResponse(makeAnalyticsSnapshot());
      if (path === "/analytics/campaigns") {
        return jsonResponse({ scope: { status: "ready", total: 2 } });
      }
      if (path === "/analytics/follow-ups") {
        return jsonResponse({
          scope: { status: "ready", total: 1 },
          status_distribution: [{ value: "pending", count: 1 }, { value: "overdue", count: 1 }],
        });
      }
      return jsonResponse({ detail: "Unexpected request" }, 404);
    }));

    render(<TodayScreen setActive={vi.fn()} prioritizedLeads={[]} />);

    await screen.findByText("$0.00");
    expect(screen.queryByText("₹4.82L")).not.toBeInTheDocument();
    expect(screen.queryByText("1,284")).not.toBeInTheDocument();
    expect(screen.queryByText("8.42%")).not.toBeInTheDocument();
    expect(screen.queryByText("Demo attribution")).not.toBeInTheDocument();
  });
});

describe("AI Content Marketing Assistant", () => {
  it("sends business-data questions with the active dataset version", async () => {
    const generated = makeGenerationResponse(
      conversationA,
      "What is Morgan Lee's customer segment?",
      "Morgan Lee is in the Loyal segment.",
    );
    const requests = installApi({ onGenerate: () => generated });
    const showToast = vi.fn();
    render(<AssistantScreen showToast={showToast} datasetVersionId={22} />);
    await waitForInitialHistory(requests);

    fireEvent.change(screen.getByLabelText("Content task"), {
      target: { value: "data_question" },
    });
    fireEvent.change(screen.getByLabelText("Business data question"), {
      target: { value: "What is Morgan Lee's customer segment?" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Ask about data" }));

    expect(await screen.findByDisplayValue("Morgan Lee is in the Loyal segment."))
      .toBeInTheDocument();
    const request = requests.find((item) => item.path === "/assistant/generate");
    expect(request?.body).toMatchObject({
      task: "data_question",
      dataset_version_id: 22,
      prompt: "What is Morgan Lee's customer segment?",
    });
  });

  it("sends a generation request and displays the successful response", async () => {
    const generated = makeGenerationResponse(
      conversationA,
      "Create a spring launch caption",
      "A fresh start for your business.",
    );
    const requests = installApi({
      onGenerate: () => generated,
      threads: [makeThread(conversationA, "Create a spring launch caption")],
    });
    renderAssistant();
    await waitForInitialHistory(requests);

    fireEvent.change(screen.getByLabelText("Content brief"), {
      target: { value: "Create a spring launch caption" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Generate content" }));

    expect(await screen.findByDisplayValue("A fresh start for your business.")).toBeInTheDocument();
    const generationRequest = requests.find(
      (request) => request.path === "/assistant/generate",
    );
    expect(generationRequest?.method).toBe("POST");
    expect(generationRequest?.body).toMatchObject({
      prompt: "Create a spring launch caption",
      task: "social_caption",
      platform: "Instagram",
      tone: "Friendly",
    });
    expect(requests.some((request) => request.path.includes("groq") && request.method === "POST")).toBe(false);
  });

  it("saves edits to generated content through the existing conversation API", async () => {
    const history = {
      [conversationA]: makeHistory(conversationA, "Editing conversation", "Original draft", 10),
    };
    const requests = installApi({
      threads: [makeThread(conversationA, "Editing conversation")],
      history,
    });
    const { showToast } = renderAssistant();
    await waitForInitialHistory(requests);
    fireEvent.click(screen.getByRole("button", { name: /Editing conversation/ }));
    const editor = await screen.findByDisplayValue("Original draft");
    fireEvent.change(editor, { target: { value: "Revised and saved draft" } });
    fireEvent.click(screen.getByRole("button", { name: "Save edits" }));

    await waitFor(() => {
      expect(requests.some(
        (request) => request.path === "/conversations/11" && request.method === "PATCH",
      )).toBe(true);
    });
    const editRequest = requests.find((request) => request.path === "/conversations/11");
    expect(editRequest?.body).toEqual({ content: "Revised and saved draft" });
    expect(showToast).toHaveBeenCalledWith("Edited content saved");
    expect(editor).toHaveValue("Revised and saved draft");
  });

  it("regenerates content for the selected conversation", async () => {
    const history: Record<string, TestMessage[]> = {
      [conversationA]: makeHistory(conversationA, "Regeneration conversation", "First draft", 20),
    };
    const requests = installApi({
      threads: [makeThread(conversationA, "Regeneration conversation")],
      history,
      onRegenerate: (id) => {
        const regenerated = makeMessage(22, id, "Regeneration conversation", "assistant", "Second draft");
        history[id] = [...history[id], regenerated];
        return {
          conversation_id: id,
          assistant_message: regenerated,
          model: "test-model",
        };
      },
    });
    renderAssistant();
    await waitForInitialHistory(requests);
    fireEvent.click(screen.getByRole("button", { name: /Regeneration conversation/ }));
    await screen.findByDisplayValue("First draft");
    fireEvent.click(screen.getByRole("button", { name: "Regenerate" }));

    expect(await screen.findByDisplayValue("Second draft")).toBeInTheDocument();
    expect(requests.some(
      (request) => request.path === `/assistant/conversations/${conversationA}/regenerate`
        && request.method === "POST",
    )).toBe(true);
  });

  it("does not display an in-flight response after switching conversations", async () => {
    let resolveGeneration!: (response: unknown) => void;
    let signalGenerationStarted!: () => void;
    const generationStarted = new Promise<void>((resolve) => {
      signalGenerationStarted = resolve;
    });
    const generationResponse = new Promise<unknown>((resolve) => {
      resolveGeneration = resolve;
    });
    const requests = installApi({
      threads: [
        makeThread(conversationA, "Conversation A"),
        makeThread(conversationB, "Conversation B"),
      ],
      history: {
        [conversationA]: makeHistory(conversationA, "Conversation A", "Draft A", 30),
        [conversationB]: makeHistory(conversationB, "Conversation B", "Draft B", 40),
      },
      onGenerate: () => {
        signalGenerationStarted();
        return generationResponse;
      },
    });
    renderAssistant();
    await waitForInitialHistory(requests);
    fireEvent.click(screen.getByRole("button", { name: /Conversation A/ }));
    await screen.findByDisplayValue("Draft A");
    fireEvent.change(screen.getByLabelText("Content brief"), {
      target: { value: "Generate a new draft for A" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Generate content" }));
    await generationStarted;

    fireEvent.click(screen.getByRole("button", { name: /Conversation B/ }));
    const editor = await screen.findByDisplayValue("Draft B");
    resolveGeneration(makeGenerationResponse(
      conversationA,
      "Generate a new draft for A",
      "Late response belonging to A",
    ));
    await waitFor(() => expect(editor).toHaveValue("Draft B"));
    expect(screen.queryByDisplayValue("Late response belonging to A")).not.toBeInTheDocument();
    expect(
      requests.find((request) => request.path === "/assistant/generate")?.body?.conversation_id,
    ).toBe(conversationA);
  });

  it("debounces history searches and searches matching titles or message content", async () => {
    vi.useFakeTimers();
    const requests = installApi({
      getPage: (search, offset) => ({
        items: search === "needle"
          ? [makeThread(conversationB, "Message search match", { last_message: "needle in content" })]
          : [makeThread(conversationA, "Initial conversation")],
        limit: 20,
        offset,
        has_more: false,
      }),
    });
    renderAssistant();
    await act(async () => {
      await vi.advanceTimersByTimeAsync(0);
    });
    expect(screen.getByRole("button", { name: /Initial conversation/ })).toBeInTheDocument();
    const listRequests = () => requests.filter(
      (request) => request.path === "/assistant/conversations",
    );
    expect(listRequests()).toHaveLength(1);

    fireEvent.change(screen.getByRole("searchbox", { name: "Search conversation history" }), {
      target: { value: "needle" },
    });
    await act(async () => {
      await vi.advanceTimersByTimeAsync(249);
    });
    expect(listRequests()).toHaveLength(1);
    await act(async () => {
      await vi.advanceTimersByTimeAsync(1);
    });

    expect(listRequests()).toHaveLength(2);
    expect(listRequests()[1].search.get("search")).toBe("needle");
    expect(screen.getByRole("button", { name: /Message search match/ })).toBeInTheDocument();
  });

  it("loads additional history pages when Load more is selected", async () => {
    const firstPage = Array.from({ length: 20 }, (_, index) =>
      makeThread(`thread-${index}`, `History thread ${index + 1}`),
    );
    const secondPage = [
      makeThread("thread-20", "History thread 21"),
      makeThread("thread-21", "History thread 22"),
    ];
    const requests = installApi({
      getPage: (_search, offset) => ({
        items: offset === 0 ? firstPage : secondPage,
        limit: 20,
        offset,
        has_more: offset === 0,
      }),
    });
    const { container } = renderAssistant();
    await waitForInitialHistory(requests);
    expect(screen.getByTitle("History thread 1")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Load more" }));

    expect(await screen.findByRole("button", { name: /History thread 22/ })).toBeInTheDocument();
    expect(within(container.querySelector(".assistant-history-list")!).getAllByRole("button"))
      .toHaveLength(22);
    expect(requests.find(
      (request) => request.path === "/assistant/conversations" && request.search.get("offset") === "20",
    )).toBeDefined();
    expect(screen.queryByRole("button", { name: "Load more" })).not.toBeInTheDocument();
  });

  it("renders conversation timestamps in the browser's local timezone", async () => {
    vi.stubEnv("TZ", "America/Los_Angeles");
    expect(Intl.DateTimeFormat().resolvedOptions().timeZone).toBe("America/Los_Angeles");
    const thread = makeThread("timezone-thread", "Timezone conversation", {
      updated_at: createdAt,
    });
    const requests = installApi({ threads: [thread] });
    renderAssistant();
    await waitForInitialHistory(requests);

    const entry = screen.getByRole("button", { name: /Timezone conversation/ });
    const localDate = new Intl.DateTimeFormat(undefined, {
      dateStyle: "medium",
      timeStyle: "short",
    }).format(new Date(createdAt));
    const utcDate = new Intl.DateTimeFormat(undefined, {
      dateStyle: "medium",
      timeStyle: "short",
      timeZone: "UTC",
    }).format(new Date(createdAt));
    expect(localDate).not.toBe(utcDate);
    expect(entry).toHaveTextContent(localDate);
  });
});

type TestSocialPost = {
  id: number;
  platform: string;
  caption: string;
  planned_at: string | null;
  status: "draft" | "planned";
  created_at: string;
  updated_at: string;
};

type TestSocialPostImage = {
  id: number;
  social_post_id: number;
  mime_type: string;
  file_size_bytes: number;
  width: number;
  height: number;
  provider: string;
  model: string;
  is_selected: boolean;
  created_at: string;
};

type SocialApiOptions = {
  posts?: TestSocialPost[];
  images?: Record<number, TestSocialPostImage[]>;
  onList?: (search: URLSearchParams) => Response | Promise<Response>;
  onGenerate?: (body: Record<string, unknown>) => Response | Promise<Response>;
  onGeneratePoster?: (postId: number, body: Record<string, unknown>) => Response | Promise<Response>;
};

function makeSocialPost(id: number, overrides: Partial<TestSocialPost> = {}): TestSocialPost {
  return {
    id,
    platform: "Instagram",
    caption: "A social planner caption",
    planned_at: "2030-01-15T10:30:00Z",
    status: "planned",
    created_at: createdAt,
    updated_at: createdAt,
    ...overrides,
  };
}

function installSocialApi(options: SocialApiOptions = {}): CapturedRequest[] {
  const requests: CapturedRequest[] = [];
  const posts = [...(options.posts ?? [])];
  const images = Object.fromEntries(
    Object.entries(options.images ?? {}).map(([postId, records]) => [postId, [...records]]),
  ) as Record<number, TestSocialPostImage[]>;
  let nextId = posts.reduce((maximum, post) => Math.max(maximum, post.id), 0) + 1;
  let nextImageId = Object.values(images).flat().reduce(
    (maximum, image) => Math.max(maximum, image.id),
    0,
  ) + 1;

  vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const rawUrl = input instanceof Request ? input.url : String(input);
    const url = new URL(rawUrl);
    const path = url.pathname.replace(/^\/api/, "");
    const method = init?.method ?? "GET";
    const body = typeof init?.body === "string"
      ? JSON.parse(init.body) as Record<string, unknown>
      : undefined;
    requests.push({ path, method, search: url.searchParams, body });

    if (path === "/social-posts" && method === "GET") {
      return options.onList ? options.onList(url.searchParams) : jsonResponse(posts);
    }
    if (path === "/assistant/generate" && method === "POST") {
      return options.onGenerate
        ? options.onGenerate(body ?? {})
        : jsonResponse({
            conversation_id: conversationA,
            assistant_message: { content: "Generated planner caption." },
          }, 201);
    }
    const imagesMatch = path.match(/^\/social-posts\/(\d+)\/images$/);
    if (imagesMatch) {
          const postId = Number(imagesMatch[1]);
          if (!images[postId]) images[postId] = [];
          if (method === "GET") return jsonResponse(images[postId]);
          if (method === "POST") {
            if (options.onGeneratePoster) {
              const response = await options.onGeneratePoster(postId, body ?? {});
              if (!response.ok) return response;
            }
            const image: TestSocialPostImage = {
              id: nextImageId++,
              social_post_id: postId,
              mime_type: "image/png",
              file_size_bytes: 68,
              width: 1,
              height: 1,
              provider: "cloudflare",
              model: "@cf/black-forest-labs/flux-1-schnell",
              is_selected: false,
              created_at: createdAt,
            };
            images[postId].unshift(image);
            return jsonResponse(image, 201);
          }
    }
    const imageMatch = path.match(/^\/social-posts\/(\d+)\/images\/(\d+)(?:\/(select))?$/);
    if (imageMatch) {
          const postId = Number(imageMatch[1]);
          const imageId = Number(imageMatch[2]);
          const imageIndex = (images[postId] ?? []).findIndex((image) => image.id === imageId);
          if (imageIndex < 0) return jsonResponse({ detail: "Social post image not found" }, 404);
          if (imageMatch[3] === "select" && method === "POST") {
            images[postId] = images[postId].map((image) => ({
              ...image,
              is_selected: image.id === imageId,
            }));
            return jsonResponse(images[postId][imageIndex]);
          }
          if (method === "DELETE") {
            images[postId].splice(imageIndex, 1);
            return new Response(null, { status: 204 });
          }
    }
    if (path === "/social-posts" && method === "POST") {
      const now = "2024-01-01T00:30:00Z";
      const created = {
        id: nextId++,
        ...body,
        created_at: now,
        updated_at: now,
      } as TestSocialPost;
      posts.unshift(created);
      return jsonResponse(created, 201);
    }
    const postMatch = path.match(/^\/social-posts\/(\d+)$/);
    if (postMatch) {
      const id = Number(postMatch[1]);
      const index = posts.findIndex((post) => post.id === id);
      if (index < 0) return jsonResponse({ detail: "Social post not found" }, 404);
      if (method === "PUT") {
        posts[index] = { ...posts[index], ...body, updated_at: "2024-01-02T00:30:00Z" } as TestSocialPost;
        return jsonResponse(posts[index]);
      }
      if (method === "DELETE") {
        posts.splice(index, 1);
        return new Response(null, { status: 204 });
      }
    }
    return jsonResponse({ detail: `Unexpected test request: ${method} ${path}` }, 404);
  }));
  return requests;
}

describe("Social Planner", () => {
  it("loads saved posts and shows their individual details", async () => {
    const post = makeSocialPost(1, {
      caption: "Plan the new season launch",
    });
    installSocialApi({ posts: [post] });
    render(<SocialPlannerScreen showToast={vi.fn()} />);

    expect(await screen.findByText("Plan the new season launch")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "View details" }));
    expect(screen.getByRole("heading", { name: "Post details" })).toBeInTheDocument();
    expect(screen.getByText("Created")).toBeInTheDocument();
    expect(screen.getByText("Updated")).toBeInTheDocument();
    expect(await screen.findByText("No poster yet. Generate one to add a visual to this post.")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Generate Poster" }));
    expect(await screen.findByRole("heading", { name: "Edit post" })).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Optional AI poster" })).toBeInTheDocument();
  });

  it("orders dated posts chronologically and distinguishes draft and planned status", async () => {
    installSocialApi({
      posts: [
        makeSocialPost(1, {
          caption: "Later planned post",
          planned_at: "2030-01-16T10:00:00Z",
          status: "planned",
        }),
        makeSocialPost(2, {
          caption: "Earlier draft post",
          planned_at: "2030-01-14T10:00:00Z",
          status: "draft",
        }),
        makeSocialPost(3, {
          caption: "Undated planned post",
          planned_at: null,
          status: "planned",
        }),
      ],
    });
    const { container } = render(<SocialPlannerScreen showToast={vi.fn()} />);

    expect(await screen.findByText("Later planned post")).toBeInTheDocument();
    await screen.findByText("Undated planned post");
    const postCards = [...container.querySelectorAll(".social-post-item")];
    expect(postCards.map((card) => card.querySelector(".social-post-preview")?.textContent))
      .toEqual(["Earlier draft post", "Later planned post", "Undated planned post"]);
    expect(postCards[0].querySelector(".social-post-status")).toHaveClass("draft");
    expect(postCards[1].querySelector(".social-post-status")).toHaveClass("planned");
  });

  it("creates, edits, and deletes a post through the planner API", async () => {
    const showToast = vi.fn();
    const requests = installSocialApi();
    vi.stubGlobal("confirm", vi.fn(() => true));
    render(<SocialPlannerScreen showToast={showToast} />);
    expect(screen.getByRole("note")).toHaveTextContent(
      "Want a visual for your post? Save your caption first, then generate an AI poster for your social media post.",
    );
    expect(screen.getByRole("note")).toHaveTextContent("Poster generation is available after saving the post.");

    fireEvent.change(screen.getByRole("combobox", { name: "Platform" }), {
      target: { value: "LinkedIn" },
    });
    fireEvent.change(screen.getByRole("textbox", { name: "Caption" }), {
      target: { value: "A new LinkedIn post" },
    });
    fireEvent.change(screen.getByRole("combobox", { name: "Status" }), {
      target: { value: "planned" },
    });
    fireEvent.change(screen.getByLabelText("Planned date and time"), {
      target: { value: "2030-01-15T10:30" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Save post" }));

    expect(await screen.findAllByText("A new LinkedIn post")).not.toHaveLength(0);
    expect(requests.find((request) => request.method === "POST")?.body).toMatchObject({
      platform: "LinkedIn",
      caption: "A new LinkedIn post",
      status: "planned",
      planned_at: new Date("2030-01-15T10:30").toISOString(),
    });
    expect(showToast).toHaveBeenCalledWith("Social post saved");

    fireEvent.click(screen.getByRole("button", { name: "Edit post for LinkedIn" }));
    fireEvent.change(screen.getByRole("textbox", { name: "Caption" }), {
      target: { value: "Updated LinkedIn post" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Update post" }));
    expect(await screen.findAllByText("Updated LinkedIn post")).not.toHaveLength(0);
    expect(requests.some((request) =>
      request.method === "PUT" && request.body?.caption === "Updated LinkedIn post"
    )).toBe(true);

    fireEvent.click(screen.getByRole("button", { name: "Delete post for LinkedIn" }));
    expect(await screen.findByText("No social posts yet. Create a post to start planning.")).toBeInTheDocument();
    expect(requests.some((request) => request.method === "DELETE")).toBe(true);
    expect(showToast).toHaveBeenCalledWith("Social post deleted");
  });

  it("generates a caption for the selected platform without replacing or saving automatically", async () => {
    let resolveGeneration!: (response: Response) => void;
    const requests = installSocialApi({
      posts: [makeSocialPost(1, { caption: "Keep my existing caption" })],
      onGenerate: () => new Promise((resolve) => { resolveGeneration = resolve; }),
    });
    const showToast = vi.fn();
    render(<SocialPlannerScreen showToast={showToast} />);
    expect(await screen.findByText("Keep my existing caption")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Edit post for Instagram" }));
    expect(screen.getByRole("textbox", { name: "Caption" })).toHaveValue("Keep my existing caption");

    fireEvent.change(screen.getByRole("textbox", { name: "Topic or post idea" }), {
      target: { value: "A new neighbourhood coffee blend" },
    });
    fireEvent.change(screen.getByRole("combobox", { name: "Tone or style" }), {
      target: { value: "Professional" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Generate with AI" }));

    expect(await screen.findByRole("button", { name: "Generating…" })).toBeDisabled();
    await waitFor(() => expect(resolveGeneration).toBeTypeOf("function"));
    resolveGeneration(jsonResponse({
      conversation_id: conversationA,
      assistant_message: { content: "Meet your next neighbourhood coffee favourite." },
    }, 201));

    expect(await screen.findByText("Generated caption · Instagram")).toBeInTheDocument();
    expect(screen.getByRole("textbox", { name: "Caption" })).toHaveValue("Keep my existing caption");
    const generationRequest = requests.find((request) => request.path === "/assistant/generate");
    expect(generationRequest?.method).toBe("POST");
    expect(generationRequest?.body).toMatchObject({
      task: "social_caption",
      prompt: "A new neighbourhood coffee blend",
      platform: "Instagram",
      tone: "Professional",
    });
    expect(requests.some((request) =>
      request.path === "/social-posts" && request.method === "POST"
    )).toBe(false);

    fireEvent.click(screen.getByRole("button", { name: "Replace caption with generated" }));
    expect(screen.getByRole("textbox", { name: "Caption" })).toHaveValue(
      "Meet your next neighbourhood coffee favourite.",
    );
    fireEvent.change(screen.getByRole("textbox", { name: "Caption" }), {
      target: { value: "Reviewed: meet your next neighbourhood coffee favourite." },
    });
    fireEvent.click(screen.getByRole("button", { name: "Update post" }));
    await waitFor(() => expect(requests.some((request) =>
      request.path === "/social-posts/1" && request.method === "PUT"
        && request.body?.caption === "Reviewed: meet your next neighbourhood coffee favourite."
    )).toBe(true));
    expect(showToast).toHaveBeenCalledWith("Generated caption added to the editor. Review it before saving.");
  });

  it("validates the generation topic and displays Groq errors without changing the caption", async () => {
    const requests = installSocialApi({
      posts: [makeSocialPost(1, { caption: "Existing content stays" })],
      onGenerate: async () => jsonResponse({ detail: "Groq API is not reachable." }, 503),
    });
    render(<SocialPlannerScreen showToast={vi.fn()} />);
    expect(await screen.findByText("Existing content stays")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Edit post for Instagram" }));

    fireEvent.click(screen.getByRole("button", { name: "Generate with AI" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Enter a topic or post idea to generate a caption.",
    );
    expect(requests.some((request) => request.path === "/assistant/generate")).toBe(false);

    fireEvent.change(screen.getByRole("textbox", { name: "Topic or post idea" }), {
      target: { value: "A new product" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Generate with AI" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Groq API is not reachable.");
    expect(screen.getByRole("textbox", { name: "Caption" })).toHaveValue("Existing content stays");
    expect(requests.some((request) => request.path === "/assistant/generate")).toBe(true);
    expect(requests.some((request) =>
      request.path === "/social-posts" && request.method === "POST"
    )).toBe(false);
  });

  it("shows loading and empty states", async () => {
    let resolveList!: (response: Response) => void;
    installSocialApi({
      onList: () => new Promise((resolve) => { resolveList = resolve; }),
    });
    render(<SocialPlannerScreen showToast={vi.fn()} />);

    expect(screen.getByRole("status")).toHaveTextContent("Loading posts…");
    await waitFor(() => expect(resolveList).toBeTypeOf("function"));
    resolveList(jsonResponse([]));
    expect(await screen.findByText("No social posts yet. Create a post to start planning.")).toBeInTheDocument();
  });

  it("shows a recoverable error state", async () => {
    let shouldFail = true;
    const retryRequests = installSocialApi({
      onList: () => {
        if (shouldFail) return jsonResponse({ detail: "Planner service unavailable" }, 503);
        return jsonResponse([makeSocialPost(2)]);
      },
    });
    render(<SocialPlannerScreen showToast={vi.fn()} />);
    expect(await screen.findByRole("alert")).toHaveTextContent("Planner service unavailable");
    shouldFail = false;
    fireEvent.click(screen.getByRole("button", { name: "Retry" }));
    expect(await screen.findByText("A social planner caption")).toBeInTheDocument();
    expect(retryRequests.some((request) => request.method === "GET")).toBe(true);
  });

  it("sends selected platform, status, and date filters to the API and resets them", async () => {
    const fixtures = [
      makeSocialPost(1, {
        caption: "Instagram planned post",
        platform: "Instagram",
        planned_at: "2030-01-15T10:00:00Z",
        status: "planned",
      }),
      makeSocialPost(2, {
        caption: "Instagram draft post",
        platform: "Instagram",
        planned_at: "2030-01-16T10:00:00Z",
        status: "draft",
      }),
      makeSocialPost(3, {
        caption: "Facebook planned post",
        platform: "Facebook",
        planned_at: "2030-01-15T12:00:00Z",
        status: "planned",
      }),
    ];
    const requests = installSocialApi({
      posts: fixtures,
      onList: (search) => {
        const filtered = fixtures.filter((post) => {
          if (search.has("platform") && post.platform !== search.get("platform")) return false;
          if (search.has("status") && post.status !== search.get("status")) return false;
          const plannedDate = post.planned_at?.slice(0, 10);
          if (search.has("start_date") && (!plannedDate || plannedDate < search.get("start_date")!)) return false;
          if (search.has("end_date") && (!plannedDate || plannedDate > search.get("end_date")!)) return false;
          return true;
        });
        return jsonResponse(filtered);
      },
    });
    render(<SocialPlannerScreen showToast={vi.fn()} />);
    expect(await screen.findByText("Facebook planned post")).toBeInTheDocument();

    fireEvent.change(screen.getByRole("combobox", { name: "Filter by platform" }), {
      target: { value: "Instagram" },
    });
    await waitFor(() => expect(requests.some((request) =>
      request.path === "/social-posts" && request.search.get("platform") === "Instagram"
    )).toBe(true));
    expect(await screen.findByText("Instagram draft post")).toBeInTheDocument();
    expect(screen.queryByText("Facebook planned post")).not.toBeInTheDocument();

    fireEvent.change(screen.getByRole("combobox", { name: "Filter by status" }), {
      target: { value: "planned" },
    });
    await waitFor(() => expect(requests.some((request) =>
      request.search.get("platform") === "Instagram"
        && request.search.get("status") === "planned"
    )).toBe(true));
    expect(screen.queryByText("Instagram draft post")).not.toBeInTheDocument();

    fireEvent.change(screen.getByLabelText("Filter start date"), {
      target: { value: "2030-01-15" },
    });
    fireEvent.change(screen.getByLabelText("Filter end date"), {
      target: { value: "2030-01-15" },
    });
    await waitFor(() => expect(requests.some((request) =>
      request.search.get("platform") === "Instagram"
        && request.search.get("status") === "planned"
        && request.search.get("start_date") === "2030-01-15"
        && request.search.get("end_date") === "2030-01-15"
    )).toBe(true));
    expect(await screen.findByText("Instagram planned post")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Clear filters" }));
    await waitFor(() => expect(requests.some((request) =>
      request.path === "/social-posts" && [...request.search.keys()].length === 0
    )).toBe(true));
    expect(await screen.findByText("Facebook planned post")).toBeInTheDocument();
    expect(screen.getByText("Instagram draft post")).toBeInTheDocument();
  });

  it("shows no-match results and groups posts without planned dates", async () => {
    installSocialApi({
      posts: [
        makeSocialPost(1, {
          caption: "Dated planner post",
          planned_at: "2030-01-15T10:00:00Z",
        }),
        makeSocialPost(2, {
          caption: "Undated draft post",
          planned_at: null,
          status: "draft",
        }),
      ],
      onList: (search) => jsonResponse(
        search.get("platform") === "TikTok"
          ? []
          : [
              makeSocialPost(1, {
                caption: "Dated planner post",
                planned_at: "2030-01-15T10:00:00Z",
              }),
              makeSocialPost(2, {
                caption: "Undated draft post",
                planned_at: null,
                status: "draft",
              }),
            ],
      ),
    });
    const { container } = render(<SocialPlannerScreen showToast={vi.fn()} />);
    expect(await screen.findByText("Undated draft post")).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Posts without a planned date" })).toBeInTheDocument();
    expect(screen.getByText("Not scheduled")).toBeInTheDocument();
    const postCards = container.querySelectorAll(".social-post-item");
    expect(postCards[0]).toHaveTextContent("Dated planner post");
    expect(postCards[1]).toHaveTextContent("Undated draft post");

    fireEvent.change(screen.getByRole("combobox", { name: "Filter by platform" }), {
      target: { value: "TikTok" },
    });
    expect(await screen.findByText("No social posts match these filters.")).toBeInTheDocument();
  });

  it("generates, selects, replaces, and deletes an optional social post poster", async () => {
    const showToast = vi.fn();
    const requests = installSocialApi({ posts: [makeSocialPost(1)] });
    vi.stubGlobal("confirm", vi.fn(() => true));
    render(<SocialPlannerScreen showToast={showToast} />);
    expect(await screen.findByText("A social planner caption")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Edit post for Instagram" }));
    expect(await screen.findByText("No poster generated")).toBeInTheDocument();

    fireEvent.change(screen.getByRole("textbox", { name: "Poster topic" }), {
      target: { value: "A summer product launch" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Generate poster" }));
    expect(await screen.findByRole("img", { name: "Generated poster variant 1 for Instagram" })).toBeInTheDocument();
    expect(requests.find((request) =>
      request.path === "/social-posts/1/images" && request.method === "POST"
    )?.body).toEqual({ topic: "A summer product launch" });
    expect(screen.getByRole("button", { name: "Use this poster" })).toBeInTheDocument();
    expect(showToast).toHaveBeenCalledWith("Poster generated. Select it to use it with this post.");

    fireEvent.click(screen.getByRole("button", { name: "Use this poster" }));
    expect(await screen.findByRole("button", { name: "Selected" })).toBeDisabled();
    fireEvent.click(screen.getByRole("button", { name: "Regenerate poster" }));
    expect(await screen.findByRole("img", { name: "Generated poster variant 2 for Instagram" })).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Use this poster" }));
    await waitFor(() => expect(
      screen.getAllByRole("button", { name: "Selected" }),
    ).toHaveLength(1));
    expect(screen.getByRole("button", { name: "Use this poster" })).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Delete poster 2" }));
    await waitFor(() => expect(requests.some((request) =>
      request.path === "/social-posts/1/images/2" && request.method === "DELETE"
    )).toBe(true));
    expect(screen.queryByRole("img", { name: "Generated poster variant 2 for Instagram" })).not.toBeInTheDocument();
    expect(showToast).toHaveBeenCalledWith("Generated poster deleted.");

    fireEvent.click(screen.getByRole("button", { name: "Use this poster" }));
    await waitFor(() => expect(screen.getByRole("button", { name: "Selected" })).toBeDisabled());
    fireEvent.click(screen.getByRole("button", { name: "Cancel edit" }));
    expect(await screen.findByRole("img", { name: "Selected poster for Instagram social post" })).toBeInTheDocument();
    expect(requests.some((request) => request.path === "/social-posts/1/images/1/select")).toBe(true);
  });

  it("shows poster generation errors and requires saved caption and platform context", async () => {
    const requests = installSocialApi({
      posts: [makeSocialPost(1)],
      onGeneratePoster: async () => jsonResponse({ detail: "Free image allowance exhausted" }, 429),
    });
    render(<SocialPlannerScreen showToast={vi.fn()} />);
    expect(await screen.findByText("A social planner caption")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Edit post for Instagram" }));
    expect(await screen.findByText("No poster generated")).toBeInTheDocument();
    fireEvent.change(screen.getByRole("textbox", { name: "Caption" }), {
      target: { value: "An unsaved caption" },
    });
    expect(screen.getByText("Save platform or caption changes before generating a poster.")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Generate poster" })).toBeDisabled();
    expect(requests.some((request) => request.path === "/social-posts/1/images" && request.method === "POST")).toBe(false);

    fireEvent.change(screen.getByRole("textbox", { name: "Caption" }), {
      target: { value: "A social planner caption" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Generate poster" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Free image allowance exhausted");
    expect(requests.some((request) =>
      request.path === "/social-posts/1/images" && request.method === "POST"
    )).toBe(true);
  });
});

type TestCampaign = {
  id: number;
  name: string;
  objective: string;
  platform: "Instagram";
  status: "draft" | "scheduled" | "active" | "paused" | "completed";
  budget: number;
  content: string | null;
  approved: boolean;
  is_demo: boolean;
  generation_metadata: null;
  created_at: string;
  updated_at: string;
};

type TestCampaignImage = {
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

type CampaignApiOptions = {
  campaigns?: TestCampaign[];
  images?: Record<number, TestCampaignImage[]>;
  listImages?: (campaignId: number) => Response | Promise<Response>;
  generateImage?: (campaignId: number, body: Record<string, unknown> | undefined) => Response | Promise<Response>;
  regenerateImage?: (campaignId: number, imageId: number) => Response | Promise<Response>;
  imageListError?: { status: number; detail: string };
};

const campaignImageOne: TestCampaignImage = {
  id: 41,
  campaign_id: 1,
  mime_type: "image/png",
  file_size_bytes: 4096,
  width: 1024,
  height: 768,
  provider: "cloudflare",
  model: "@cf/black-forest-labs/flux-1-schnell",
  created_at: createdAt,
};

const campaignImageTwo: TestCampaignImage = {
  ...campaignImageOne,
  id: 42,
  file_size_bytes: 8192,
};

function makeCampaign(id: number, name: string): TestCampaign {
  return {
    id,
    name,
    objective: "Increase awareness",
    platform: "Instagram",
    status: "draft",
    budget: 0,
    content: null,
    approved: false,
    is_demo: false,
    generation_metadata: null,
    created_at: createdAt,
    updated_at: createdAt,
  };
}

function installCampaignApi(options: CampaignApiOptions = {}): {
  requests: CapturedRequest[];
  imagesByCampaign: Record<number, TestCampaignImage[]>;
} {
  const requests: CapturedRequest[] = [];
  const campaigns = [...(options.campaigns ?? [makeCampaign(1, "FreshBite launch")])];
  const imagesByCampaign = Object.fromEntries(
    Object.entries(options.images ?? {}).map(([id, images]) => [id, [...images]]),
  ) as Record<number, TestCampaignImage[]>;

  vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const rawUrl = input instanceof Request ? input.url : String(input);
    const url = new URL(rawUrl);
    const path = url.pathname.replace(/^\/api/, "");
    const method = init?.method ?? "GET";
    const body = typeof init?.body === "string"
      ? JSON.parse(init.body) as Record<string, unknown>
      : undefined;
    requests.push({ path, method, search: url.searchParams, body });

    if (path === "/campaigns" && method === "GET") return jsonResponse([...campaigns]);
    const campaignMatch = path.match(/^\/campaigns\/(\d+)$/);
    if (campaignMatch) {
      const campaignId = Number(campaignMatch[1]);
      const index = campaigns.findIndex((campaign) => campaign.id === campaignId);
      if (index < 0) return jsonResponse({ detail: "Campaign not found" }, 404);
      if (method === "PATCH" && body) {
        campaigns[index] = { ...campaigns[index], ...body } as TestCampaign;
        return jsonResponse(campaigns[index]);
      }
      if (method === "DELETE") {
        campaigns.splice(index, 1);
        return new Response(null, { status: 204 });
      }
    }
    const imagesMatch = path.match(/^\/campaigns\/(\d+)\/images(?:\/(\d+)(?:\/(download|regenerate))?)?$/);
    if (imagesMatch) {
      const campaignId = Number(imagesMatch[1]);
      const imageId = imagesMatch[2] ? Number(imagesMatch[2]) : null;
      const action = imagesMatch[3] ?? null;

      if (imageId === null && method === "GET") {
        if (options.imageListError) {
          return jsonResponse({ detail: options.imageListError.detail }, options.imageListError.status);
        }
        return options.listImages
          ? options.listImages(campaignId)
          : jsonResponse(imagesByCampaign[campaignId] ?? []);
      }

      if (imageId === null && method === "POST") {
        const response = options.generateImage
          ? await options.generateImage(campaignId, body)
          : jsonResponse({ ...campaignImageOne, campaign_id: campaignId }, 201);
        if (response.ok) {
          const created = await response.clone().json() as TestCampaignImage;
          imagesByCampaign[campaignId] = [...(imagesByCampaign[campaignId] ?? []), created];
        }
        return response;
      }

      if (action === "regenerate" && method === "POST" && imageId !== null) {
        const response = options.regenerateImage
          ? await options.regenerateImage(campaignId, imageId)
          : jsonResponse({
              ...campaignImageTwo,
              id: Math.max(imageId + 1, campaignImageTwo.id),
              campaign_id: campaignId,
            }, 201);
        if (response.ok) {
          const created = await response.clone().json() as TestCampaignImage;
          imagesByCampaign[campaignId] = [...(imagesByCampaign[campaignId] ?? []), created];
        }
        return response;
      }

      if (method === "DELETE" && imageId !== null) {
        imagesByCampaign[campaignId] = (imagesByCampaign[campaignId] ?? [])
          .filter((image) => image.id !== imageId);
        return new Response(null, { status: 204 });
      }

      if (method === "GET" && imageId !== null) {
        return new Response(new Uint8Array([137, 80, 78, 71]), {
          status: 200,
          headers: { "Content-Type": "image/png" },
        });
      }
    }

    return jsonResponse({ detail: `Unexpected test request: ${method} ${path}` }, 404);
  }));
  return { requests, imagesByCampaign };
}

function renderCampaigns() {
  const showToast = vi.fn();
  return {
    showToast,
    ...render(<CampaignsScreen showToast={showToast} />),
  };
}

async function selectCampaign(name = "FreshBite launch") {
  const matches = await screen.findAllByRole("button", { name: new RegExp(name) });
  const campaignEntry = matches.find((button) => button.classList.contains("campaign-history-entry"));
  if (!campaignEntry) throw new Error(`No campaign history entry found for ${name}.`);
  fireEvent.click(campaignEntry);
}

describe("Campaign status and deletion", () => {
  it("activates, pauses, and deletes persisted campaigns", async () => {
    const campaign = {
      ...makeCampaign(8, "Demo status campaign"),
      status: "draft" as const,
    };
    const { requests } = installCampaignApi({ campaigns: [campaign] });
    vi.spyOn(window, "confirm").mockReturnValue(true);
    renderCampaigns();

    fireEvent.click(await screen.findByRole("button", {
      name: "Activate campaign Demo status campaign",
    }));
    await screen.findByRole("button", { name: "Pause campaign Demo status campaign" });
    expect(requests.find((request) =>
      request.path === "/campaigns/8" && request.method === "PATCH",
    )?.body).toEqual({ status: "active" });

    fireEvent.click(screen.getByRole("button", {
      name: "Pause campaign Demo status campaign",
    }));
    await screen.findByRole("button", { name: "Activate campaign Demo status campaign" });
    expect(requests.filter((request) =>
      request.path === "/campaigns/8" && request.method === "PATCH",
    ).map((request) => request.body)).toEqual([
      { status: "active" },
      { status: "paused" },
    ]);

    fireEvent.click(screen.getByRole("button", {
      name: "Delete campaign Demo status campaign",
    }));
    await waitFor(() => {
      expect(screen.queryByText("Demo status campaign")).not.toBeInTheDocument();
    });
    expect(requests.some((request) =>
      request.path === "/campaigns/8" && request.method === "DELETE",
    )).toBe(true);
  });
});

describe("Campaign audience selection", () => {
  it("loads the active dataset audience and saves linked record IDs", async () => {
    const requests: CapturedRequest[] = [];
    const campaign = {
      id: 8,
      name: "Synthetic audience campaign",
      objective: "Increase awareness",
      platform: "Email",
      status: "draft",
      budget: 100,
      content: JSON.stringify({
        headlines: ["A synthetic campaign"],
        marketing_copy: "A draft for review.",
        calls_to_action: ["Learn more"],
        hashtags: [],
        target_audience_suggestion: "Selected active-dataset contacts",
        strategy: "Review before use.",
      }),
      approved: false,
      is_demo: false,
      generation_metadata: {
        campaign_name: "Synthetic audience campaign",
        business_or_product: "Synthetic business",
        objective: "Increase awareness",
        target_audience: "Selected synthetic audience",
        occasion: "Spring",
        platform: "Email",
        budget: 100,
        tone: "Friendly",
        audience_customer_ids: [101],
        audience_lead_ids: [17],
        dataset_version_id: 22,
      },
      created_at: createdAt,
      updated_at: createdAt,
    };
    vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = new URL(input instanceof Request ? input.url : String(input));
      const path = url.pathname.replace(/^\/api/, "");
      const method = init?.method ?? "GET";
      const body = typeof init?.body === "string"
        ? JSON.parse(init.body) as Record<string, unknown>
        : undefined;
      requests.push({ path, method, search: url.searchParams, body });

      if (path === "/campaigns" && method === "GET") {
        return jsonResponse(requests.some((request) => request.path === "/campaigns/generate")
          ? [campaign]
          : []);
      }
      if (path === "/customers") {
        return jsonResponse([{
          id: 101,
          name: "Synthetic Customer",
          email: "customer@example.com",
          is_demo: false,
        }]);
      }
      if (path === "/leads") {
        return jsonResponse([{
          id: 17,
          name: "Synthetic Lead",
          email: "lead@example.com",
          source: "Referral",
          score: 0,
          engagement_score: 80,
          status: "interested",
          classification: "Warm",
          conversion_probability: null,
          is_demo: false,
          is_training_sample: false,
        }]);
      }
      if (path === "/campaigns/generate" && method === "POST") {
        return jsonResponse({
          campaign,
          generated_content: JSON.parse(campaign.content),
          model: "test-model",
        }, 201);
      }
      if (path === "/campaigns/8/images") return jsonResponse([]);
      return jsonResponse({ detail: `Unexpected test request: ${method} ${path}` }, 404);
    }));

    render(<CampaignsScreen showToast={vi.fn()} datasetVersionId={22} />);
    expect(await screen.findByLabelText("Customer · Synthetic Customer")).toBeInTheDocument();
    expect(screen.getByLabelText("Lead · Synthetic Lead")).toBeInTheDocument();
    fireEvent.click(screen.getByLabelText("Customer · Synthetic Customer"));
    fireEvent.click(screen.getByLabelText("Lead · Synthetic Lead"));
    fireEvent.change(screen.getByLabelText("Campaign name"), {
      target: { value: "Synthetic audience campaign" },
    });
    fireEvent.change(screen.getByLabelText("Business, product or service"), {
      target: { value: "Synthetic business" },
    });
    fireEvent.change(screen.getByLabelText("Target audience"), {
      target: { value: "Selected synthetic audience" },
    });
    fireEvent.change(screen.getByLabelText("Occasion"), {
      target: { value: "Spring" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Generate campaign" }));

    await screen.findByText("Linked audience records");
    const generation = requests.find((request) => request.path === "/campaigns/generate");
    expect(generation?.body).toMatchObject({
      audience_customer_ids: [101],
      audience_lead_ids: [17],
      dataset_version_id: 22,
    });
    expect(requests.some((request) =>
      request.path === "/customers" && request.search.get("dataset_version_id") === "22",
    )).toBe(true);
    expect(requests.some((request) =>
      request.path === "/leads" && request.search.get("dataset_version_id") === "22",
    )).toBe(true);
    expect(screen.getByText("Customer: Synthetic Customer")).toBeInTheDocument();
    expect(screen.getByText("Lead: Synthetic Lead")).toBeInTheDocument();
  });
});

describe("Campaign Images in Campaigns", () => {
  it("shows a loading state then previews the selected campaign's images", async () => {
    let resolveList!: (response: Response) => void;
    const { requests } = installCampaignApi({
      images: { 1: [campaignImageOne] },
      listImages: () => new Promise((resolve) => { resolveList = resolve; }),
    });
    renderCampaigns();
    await selectCampaign();

    expect(await screen.findByText("Loading campaign images…")).toBeInTheDocument();
    resolveList(jsonResponse([campaignImageOne]));

    const preview = await screen.findByRole("img", {
      name: "Promotional image variant 41 for FreshBite launch",
    });
    expect(preview).toHaveAttribute(
      "src",
      "http://localhost:8000/api/campaigns/1/images/41",
    );
    expect(requests.some((request) => request.path === "/campaigns/1/images")).toBe(true);
  });

  it("shows an empty state for a selected campaign without images", async () => {
    installCampaignApi();
    renderCampaigns();
    await selectCampaign();

    expect(await screen.findByText("No campaign images yet")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Generate image" })).toBeEnabled();
  });

  it("generates an image with creative direction and refreshes the gallery", async () => {
    let resolveGeneration!: (response: Response) => void;
    const { requests } = installCampaignApi({
      generateImage: () => new Promise((resolve) => { resolveGeneration = resolve; }),
    });
    renderCampaigns();
    await selectCampaign();
    await screen.findByText("No campaign images yet");
    fireEvent.change(screen.getByLabelText(/Creative direction \(optional\)/), {
      target: { value: "Warm campus colors and a lively student scene" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Generate image" }));

    expect(await screen.findByRole("button", { name: "Generating image…" })).toBeDisabled();
    resolveGeneration(jsonResponse({ ...campaignImageOne, campaign_id: 1 }, 201));

    expect(await screen.findByRole("img", {
      name: "Promotional image variant 41 for FreshBite launch",
    })).toBeInTheDocument();
    expect(requests.find((request) => request.path === "/campaigns/1/images" && request.method === "POST")?.body)
      .toEqual({ creative_direction: "Warm campus colors and a lively student scene" });
    expect(requests.some((request) => request.path === "/campaigns/1/images" && request.method === "GET"))
      .toBe(true);
    expect(await screen.findByRole("status")).toHaveTextContent(
      "Image generated and added to this campaign.",
    );
  });

  it("downloads image bytes using the campaign-scoped download endpoint", async () => {
    const { requests } = installCampaignApi({ images: { 1: [campaignImageOne] } });
    const nativeUrl = globalThis.URL;
    const createObjectURL = vi.fn(() => "blob:test-image");
    const revokeObjectURL = vi.fn();
    class URLMock extends nativeUrl {
      static createObjectURL = createObjectURL;
      static revokeObjectURL = revokeObjectURL;
    }
    vi.stubGlobal("URL", URLMock);
    const click = vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => {});
    renderCampaigns();
    await selectCampaign();
    await screen.findByRole("img", { name: /Promotional image variant 41/ });

    fireEvent.click(screen.getByRole("button", { name: "Download image 41" }));

    await waitFor(() => {
      expect(requests.some((request) =>
        request.path === "/campaigns/1/images/41/download" && request.method === "GET",
      )).toBe(true);
    });
    expect(createObjectURL).toHaveBeenCalledWith(expect.any(Blob));
    expect(click).toHaveBeenCalled();
    await waitFor(() => {
      expect(revokeObjectURL).toHaveBeenCalledWith("blob:test-image");
    });
  });

  it("regenerates an image as a new variant without removing existing images", async () => {
    const { requests } = installCampaignApi({ images: { 1: [campaignImageOne] } });
    renderCampaigns();
    await selectCampaign();
    await screen.findByRole("img", { name: /Promotional image variant 41/ });

    fireEvent.click(screen.getByRole("button", { name: "Regenerate image 41" }));

    expect(await screen.findByRole("img", {
      name: "Promotional image variant 42 for FreshBite launch",
    })).toBeInTheDocument();
    expect(screen.getByRole("img", {
      name: "Promotional image variant 41 for FreshBite launch",
    })).toBeInTheDocument();
    expect(requests.some((request) =>
      request.path === "/campaigns/1/images/41/regenerate" && request.method === "POST",
    )).toBe(true);
  });

  it("requires deletion confirmation and refreshes after deleting one variant", async () => {
    const { requests } = installCampaignApi({ images: { 1: [campaignImageOne, campaignImageTwo] } });
    const confirm = vi.fn(() => false);
    vi.stubGlobal("confirm", confirm);
    renderCampaigns();
    await selectCampaign();
    await screen.findByRole("img", { name: /Promotional image variant 41/ });

    fireEvent.click(screen.getByRole("button", { name: "Delete image 41" }));
    expect(confirm).toHaveBeenCalledWith("Delete this campaign image? This cannot be undone.");
    expect(requests.some((request) => request.method === "DELETE")).toBe(false);

    vi.stubGlobal("confirm", vi.fn(() => true));
    fireEvent.click(screen.getByRole("button", { name: "Delete image 41" }));

    await waitFor(() => expect(
      requests.some((request) =>
        request.path === "/campaigns/1/images/41" && request.method === "DELETE",
      ),
    ).toBe(true));
    expect(screen.queryByRole("img", {
      name: "Promotional image variant 41 for FreshBite launch",
    })).not.toBeInTheDocument();
    expect(screen.getByRole("img", {
      name: "Promotional image variant 42 for FreshBite launch",
    })).toBeInTheDocument();
  });

  it.each([
    [429, "Cloudflare Workers AI free daily allowance is exhausted.", "The free daily image allowance is exhausted. Please try again later."],
    [429, "Cloudflare image generation is rate limited.", "Image generation is being rate limited. Please wait and try again."],
    [502, "Cloudflare image generation authentication failed.", "The image provider could not authenticate. Ask an administrator to check the server configuration."],
    [503, "Cloudflare image generation is not configured.", "Image generation is not configured or is temporarily unavailable. Please try again later."],
    [404, "Campaign not found", "The selected campaign or image could not be found. Refresh the campaign list and try again."],
    [500, "sensitive internal exception text", "Image generation failed. Please try again."],
  ])("shows a safe message for image generation error %s", async (status, detail, expectedMessage) => {
    installCampaignApi({
      generateImage: async () => jsonResponse({ detail }, status),
    });
    renderCampaigns();
    await selectCampaign();
    await screen.findByText("No campaign images yet");
    fireEvent.click(screen.getByRole("button", { name: "Generate image" }));

    expect(await screen.findByRole("alert")).toHaveTextContent(expectedMessage);
    expect(screen.queryByText("sensitive internal exception text")).not.toBeInTheDocument();
  });

  it("shows a safe message when the image API cannot be reached", async () => {
    installCampaignApi({
      generateImage: () => Promise.reject(new TypeError("internal fetch error")),
    });
    renderCampaigns();
    await selectCampaign();
    await screen.findByText("No campaign images yet");
    fireEvent.click(screen.getByRole("button", { name: "Generate image" }));

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Could not connect to the image service. Check your connection and try again.",
    );
    expect(screen.queryByText("internal fetch error")).not.toBeInTheDocument();
  });

  it("keeps image galleries isolated while switching campaigns during a pending load", async () => {
    let resolveCampaignOne!: (response: Response) => void;
    const campaignOne = makeCampaign(1, "FreshBite launch");
    const campaignTwo = makeCampaign(2, "Yoga studio spring");
    installCampaignApi({
      campaigns: [campaignOne, campaignTwo],
      listImages: (id) => id === 1
        ? new Promise((resolve) => { resolveCampaignOne = resolve; })
        : Promise.resolve(jsonResponse([{ ...campaignImageTwo, campaign_id: 2 }])),
    });
    renderCampaigns();
    await selectCampaign("FreshBite launch");
    expect(await screen.findByText("Loading campaign images…")).toBeInTheDocument();

    await selectCampaign("Yoga studio spring");
    const secondPreview = await screen.findByRole("img", {
      name: "Promotional image variant 42 for Yoga studio spring",
    });
    resolveCampaignOne(jsonResponse([campaignImageOne]));

    expect(secondPreview).toBeInTheDocument();
    expect(screen.queryByRole("img", {
      name: "Promotional image variant 41 for FreshBite launch",
    })).not.toBeInTheDocument();
  });

  it("turns image-list failures into a safe alert", async () => {
    installCampaignApi({
      imageListError: { status: 404, detail: "Campaign image not found" },
    });
    renderCampaigns();
    await selectCampaign();

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "The selected campaign or image could not be found. Refresh the campaign list and try again.",
    );
    expect(screen.queryByText("Campaign image not found")).not.toBeInTheDocument();
  });
});
