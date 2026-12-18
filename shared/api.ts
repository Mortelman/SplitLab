import type { Change } from "./dom";
export type Experiment = {
  id: string;
  selector: string;
  change: Change;
  started_at: string;
  stopped_at: string | null;
};
export type Project = {
  id: string;
  owner: string;
  connected_at: string | null;
  path: string;
  experiments: Experiment[];
};
export type Report = Experiment & {
  target: number;
  baseline: number;
  delta: number;
  days: number;
  status: "running" | "waiting" | "early" | "completed";
  issues: string[];
  imbalance: boolean | null;
  groups: { variant: string; n: number; clicks: number }[];
  comparison: null | { effect: number; low: number; high: number };
};
export class ApiError extends Error {
  constructor(
    public status: number,
    message: string,
  ) {
    super(message);
  }
}
export async function api<T>(
  path: string,
  body?: unknown,
  method = body === undefined ? "GET" : "POST",
): Promise<T> {
  const response = await fetch("/api/" + path, {
    method,
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
    signal: AbortSignal.timeout(6000),
  });
  const json = await response.json();
  if (!response.ok)
    throw new ApiError(response.status, json.detail || "Ошибка сервера");
  return json;
}
