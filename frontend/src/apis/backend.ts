import { supabase } from "@/integrations/supabase/client";

export async function api<T>(path: string, body?: unknown): Promise<T> {
  const { data } = await supabase.auth.getSession();
  const headers: Record<string, string> = {};
  if (data.session) headers.Authorization = `Bearer ${data.session.access_token}`;
  if (body !== undefined) headers["Content-Type"] = "application/json";
  let storageKey: string | undefined;
  if (["crypto/trades", "cards/purchase", "cards/sell", "wallet/requests"].includes(path)) {
    const bytes = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(JSON.stringify(body)));
    storageKey = [data.session?.user.id, path, ...new Uint8Array(bytes)].join("-");
    headers["Idempotency-Key"] = sessionStorage.getItem(storageKey) || crypto.randomUUID();
    sessionStorage.setItem(storageKey, headers["Idempotency-Key"]);
  }
  const response = await fetch(`/api/${path}`, {
    method: body === undefined ? "GET" : "POST",
    headers,
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  const result = await response.json();
  if (storageKey && response.status < 500) sessionStorage.removeItem(storageKey);
  if (!response.ok) throw new Error(result.message || "Request failed.");
  return result;
}

export async function payment<T>(body: Record<string, unknown>): Promise<T> {
  const { data } = await supabase.auth.getSession();
  const key = "payment:" + data.session?.user.id + ":" + JSON.stringify(body);
  const orderId = sessionStorage.getItem(key) || crypto.randomUUID();
  sessionStorage.setItem(key, orderId);
  const result = await api<T>("services", { ...body, orderId });
  sessionStorage.removeItem(key);
  return result;
}
