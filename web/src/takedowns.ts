// Takedown requests: the form on /takedown, and the administrators' page
// (routers/takedowns.py). *Ray, 2026-12-06: "just have an admin page/form
// for it".*

export type Kind = "takedown" | "mistake";
export type State = "open" | "done" | "declined";

export const KIND_LABEL: Record<Kind, string> = {
  takedown: "Something here copies my work",
  mistake: "Something I added was taken down by mistake",
};

export interface Takedown {
  id: string;
  kind: Kind;
  work: string;
  pages: string;
  name: string;
  email: string;
  by: string | null;
  status: State;
  resolution: string | null;
  created_at: string;
}

async function send<T>(url: string, method = "GET", body?: unknown): Promise<T> {
  const res = await fetch(url, {
    method,
    headers: body === undefined ? undefined : { "Content-Type": "application/json" },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  const answer = res.status === 204 ? {} : await res.json().catch(() => ({}));
  if (!res.ok) {
    throw new Error(typeof answer.detail === "string" ? answer.detail : "That didn't send. Try again.");
  }
  return answer as T;
}

export const sendTakedown = (body: {
  kind: Kind;
  work: string;
  pages: string;
  name: string;
  email: string;
  good_faith: boolean;
  website: string;
}) => send<void>("/api/takedowns", "POST", body);

export const takedownQueue = (state: State) =>
  send<{ requests: Takedown[]; counts: Record<string, number> }>(
    `/api/admin/takedowns?state=${state}`,
  );

export const decideTakedown = (id: string, action: "done" | "declined", note: string) =>
  send<void>(`/api/admin/takedowns/${id}`, "POST", { action, note: note || null });
