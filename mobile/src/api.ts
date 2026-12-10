// Client for the same backend API the website uses (backend/app/modules).
// On a phone, replace localhost with the computer's LAN address, e.g. http://192.168.1.10:8010.
export const API_URL = process.env.EXPO_PUBLIC_API_URL ?? "http://localhost:8010/api/v1";

export type Direction = "sale" | "buy" | "exchange";

export interface Listing {
  id: string;
  direction: Direction;
  title: string;
  price: string;
  quantity: number;
  city: string;
  hue: number;
  created_at: string;
}

export interface Match {
  type: "full" | "partial" | "aggregate" | "undetermined";
  listings: Listing[];
  total_quantity: number;
  total_price: string;
  reason: string;
  confidence: number;
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(API_URL + path, {
    ...init,
    headers: { "Content-Type": "application/json", ...(init?.headers ?? {}) },
  });
  if (!res.ok) throw new Error(`${res.status} ${await res.text()}`);
  return res.json() as Promise<T>;
}

export const api = {
  search: (params: Record<string, string> = {}) =>
    request<Listing[]>("/search?" + new URLSearchParams(params).toString()),
  botParse: (text: string) => request<any>("/bot/parse", { method: "POST", body: JSON.stringify({ text }) }),
  botMatches: (params: unknown) =>
    request<Match[]>("/bot/matches", { method: "POST", body: JSON.stringify(params) }),
};

export const money = (v: string | number) => {
  const n = Number(v);
  return n === 0 ? "Бесплатно" : n.toLocaleString("ru-RU").replace(/,/g, " ") + " ₸";
};
