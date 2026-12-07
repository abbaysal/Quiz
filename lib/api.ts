// Small fetch helpers for the Python API (/api/*). All errors become an
// ApiError with a French message taken from the API's "detail" field.

export class ApiError extends Error {
  status: number;
  constructor(message: string, status: number) {
    super(message);
    this.status = status;
  }
}

async function handle<T>(res: Response): Promise<T> {
  if (res.status === 401 && typeof window !== "undefined") {
    window.location.href = "/login";
  }
  const body = await res.json().catch(() => ({}));
  if (!res.ok) {
    const detail = typeof body.detail === "string" ? body.detail : "Erreur du serveur.";
    throw new ApiError(detail, res.status);
  }
  return body as T;
}

type Params = Record<string, string | number | null | undefined>;

/** GET /api/<path>?params (params that are null, undefined or "" are skipped). */
export async function getJSON<T>(path: string, params: Params = {}): Promise<T> {
  const query = new URLSearchParams();
  for (const [k, v] of Object.entries(params)) {
    if (v !== null && v !== undefined && v !== "") query.set(k, String(v));
  }
  const qs = query.toString();
  return handle<T>(await fetch(`/api/${path}${qs ? `?${qs}` : ""}`, { cache: "no-store" }));
}

export async function postJSON<T>(path: string, body: unknown = {}, method = "POST"): Promise<T> {
  return handle<T>(
    await fetch(`/api/${path}`, {
      method,
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    }),
  );
}

export async function postForm<T>(path: string, form: FormData): Promise<T> {
  return handle<T>(await fetch(`/api/${path}`, { method: "POST", body: form }));
}
