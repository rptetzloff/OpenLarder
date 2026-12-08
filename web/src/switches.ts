// The public API's and the data dumps' switches, for administrators
// (routers/switches.py).

export interface SiteSwitch {
  key: "api" | "dumps";
  label: string;
  enabled: boolean;
  updated_at: string;
  updated_by: string | null;
}

async function answer(res: Response): Promise<SiteSwitch[]> {
  const body = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(typeof body.detail === "string" ? body.detail : "That didn't work.");
  return body;
}

export async function listSwitches(): Promise<SiteSwitch[]> {
  return answer(await fetch("/api/admin/switches"));
}

export async function setSwitch(key: SiteSwitch["key"], enabled: boolean): Promise<SiteSwitch[]> {
  return answer(
    await fetch(`/api/admin/switches/${key}`, {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ enabled }),
    }),
  );
}
