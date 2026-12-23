import { SESSION_EXPIRED_MESSAGE } from "./session-message";

export interface FieldError {
  code: string;
  pointer: string;
  detail: string;
}

export interface ProblemDetails {
  type: string;
  title: string;
  status: number;
  detail: string;
  instance?: string;
  code: string;
  request_id?: string;
  retryable?: boolean;
  errors?: FieldError[];
}

/** Shown for every 401: the API's own English detail ("A valid Bearer token…") never reaches the screen. */
export { SESSION_EXPIRED_MESSAGE };

const VIETNAMESE = /[à-ỹđ]/i;

export class ApiClientError extends Error {
  readonly problem: ProblemDetails;

  constructor(problem: ProblemDetails) {
    super(problem.status === 401 || problem.code === "AUTHENTICATION_REQUIRED"
      ? SESSION_EXPIRED_MESSAGE
      : problem.status === 429 ? limitMessage(problem.detail)
      // A server fault explained in English is for the log, not for the reader.
      : problem.status >= 500 && !VIETNAMESE.test(`${problem.detail ?? ""} ${problem.title ?? ""}`) ? plainStatusDetail(problem.status)
      : problem.detail || problem.title || "API Error");
    this.name = "ApiClientError";
    this.problem = problem;
    Object.setPrototypeOf(this, ApiClientError.prototype);
  }

  /** HTTP status of the problem (0 for a network failure). */
  get status(): number { return this.problem.status; }
  /** Stable machine code of the problem, e.g. SLOT_TAKEN. */
  get code(): string { return this.problem.code; }
}

export interface ApiClientConfig {
  baseUrl?: string;
  defaultHeaders?: Record<string, string>;
}

export const RATE_LIMITED = "Bạn thao tác quá nhanh. Hãy chờ một phút rồi thử lại.";

/** A 429 in words: a daily limit explains itself in Vietnamese and is kept; the shared rate limiter answers in English for every route. */
export function limitMessage(detail: unknown): string {
  return typeof detail === "string" && VIETNAMESE.test(detail) ? detail : RATE_LIMITED;
}

/** What to show when an error response carries no problem body (a proxy page, a plain-text error). */
export function plainStatusDetail(status: number): string {
  if (status === 404) return "Không tìm thấy nội dung yêu cầu hoặc tính năng đang tắt.";
  if (status === 429) return RATE_LIMITED;
  if (status === 502 || status === 503 || status === 504) return "Máy chủ đang tạm nghỉ. Hãy thử lại sau ít phút.";
  if (status >= 500) return "Máy chủ gặp lỗi. Hãy thử lại sau ít phút.";
  return "Máy chủ phản hồi lỗi không xác định.";
}

/** The sentence of a problem body: the server's own words, the form's fields when it lists them, or what the status means. */
function problemDetail(status: number, detail: unknown): string {
  if (typeof detail === "string" && detail.trim()) return detail;
  return Array.isArray(detail) || status === 422 ? "Hãy kiểm tra lại các ô trong biểu mẫu." : plainStatusDetail(status);
}

export class ApiClient {
  private readonly baseUrl: string;
  private readonly defaultHeaders: Record<string, string>;

  constructor(config: ApiClientConfig = {}) {
    this.baseUrl = (config.baseUrl || "").replace(/\/$/, "");
    this.defaultHeaders = {
      Accept: "application/json, application/problem+json",
      ...config.defaultHeaders,
    };
  }

  async get<T>(path: string, headers?: Record<string, string>): Promise<T> {
    return this.request<T>("GET", path, undefined, headers);
  }

  async post<T>(path: string, body?: unknown, headers?: Record<string, string>): Promise<T> {
    return this.request<T>("POST", path, body, headers);
  }

  async put<T>(path: string, body?: unknown, headers?: Record<string, string>): Promise<T> {
    return this.request<T>("PUT", path, body, headers);
  }

  async delete<T>(path: string, headers?: Record<string, string>): Promise<T> {
    return this.request<T>("DELETE", path, undefined, headers);
  }

  private async request<T>(
    method: string,
    path: string,
    body?: unknown,
    headers?: Record<string, string>
  ): Promise<T> {
    const url = `${this.baseUrl}${path.startsWith("/") ? path : `/${path}`}`;
    const reqHeaders: Record<string, string> = {
      ...this.defaultHeaders,
      ...headers,
    };

    let reqBody: string | undefined;
    if (body !== undefined) {
      reqHeaders["Content-Type"] = "application/json";
      reqBody = JSON.stringify(body);
    }

    let response: Response;
    try {
      response = await fetch(url, {
        method,
        headers: reqHeaders,
        body: reqBody,
        credentials: "include",
      });
    } catch (err: unknown) {
      throw new ApiClientError({
        type: "https://campus247.example/problems/network-error",
        title: "Lỗi kết nối",
        status: 0,
        detail: "Chưa kết nối được máy chủ. Hãy kiểm tra mạng rồi thử lại.",
        code: "NETWORK_ERROR",
        retryable: true,
      });
    }

    if (!response.ok) {
      const requestId = response.headers.get("x-request-id") || undefined;
      let problem: ProblemDetails;
      try {
        const json = await response.json();
        problem = {
          type: json.type || "https://campus247.example/problems/unknown",
          title: json.title || "Lỗi máy chủ",
          status: json.status || response.status,
          detail: problemDetail(response.status, json.detail),
          code: json.code || "INTERNAL_ERROR",
          instance: json.instance,
          request_id: json.request_id || requestId,
          retryable: json.retryable ?? false,
          errors: json.errors || (Array.isArray(json.detail) ? json.detail.map((e: { loc?: Array<string | number>; msg?: string; type?: string }) => ({
            pointer: "/" + (e.loc || []).join("/"), detail: e.msg || "Trường không hợp lệ", code: e.type || "VALIDATION_ERROR",
          })) : undefined),
        };
      } catch {
        problem = {
          type: "https://campus247.example/problems/http-error",
          title: `Lỗi HTTP ${response.status}`,
          status: response.status,
          // statusText is the server's English reason phrase ("Internal Server Error"); people see a Vietnamese sentence.
          detail: plainStatusDetail(response.status),
          code: "HTTP_ERROR",
          request_id: requestId,
          retryable: response.status >= 500,
        };
      }
      throw new ApiClientError(problem);
    }

    return (await response.json()) as T;
  }
}
