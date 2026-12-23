export type Title = {
  slug: string;
  name: string;
  logline: string;
  tags: string[];
  duration_seconds: number;
  status: "concept" | "generating" | "ready" | "failed";
  poster_url: string | null;
  in_watchlist: boolean;
};

export type TitleDetail = Title & {
  prompt: string | null;
  video: {
    url: string;
    poster_url: string | null;
    duration_seconds: number | null;
    width: number | null;
    height: number | null;
  } | null;
  more_like_this: Title[];
};

export type Section = { id: string; label: string; titles: Title[] };
export type User = { email: string; display_name: string | null };

export class ApiError extends Error {
  constructor(public status: number, message: string) {
    super(message);
  }
}

/** Every call goes to our own origin (Next.js passes /api to FastAPI).
 *  The X-DreamFlix header is the backend's CSRF check. */
export async function api<T = unknown>(path: string, init: RequestInit = {}): Promise<T> {
  const res = await fetch(path, {
    ...init,
    credentials: "same-origin",
    headers: {
      "X-DreamFlix": "1",
      ...(init.body ? { "Content-Type": "application/json" } : {}),
      ...init.headers,
    },
  });
  if (!res.ok) {
    let message = `Something went wrong (${res.status}).`;
    try {
      const data = await res.json();
      if (typeof data.detail === "string") message = data.detail;
      else if (Array.isArray(data.detail)) message = friendlyValidation(data.detail);
    } catch {}
    throw new ApiError(res.status, message);
  }
  return res.status === 204 ? (undefined as T) : res.json();
}

function friendlyValidation(errors: { loc: string[]; msg: string }[]): string {
  const field = errors[0]?.loc?.at(-1);
  if (field === "password") return "Password must be at least 8 characters.";
  if (field === "email") return "That doesn't look like an email address.";
  return errors[0]?.msg ?? "Please check the form.";
}
