import { NextResponse } from "next/server";

const API =
  process.env.API_INTERNAL_URL ??
  process.env.NEXT_PUBLIC_API_URL ??
  "http://localhost:8000";

/** Pull trainer rides from Intervals.icu now. */
export async function POST() {
  const upstream = await fetch(`${API}/activities/import-intervals`, { method: "POST", cache: "no-store" });
  const data = await upstream.json();
  return NextResponse.json(data, { status: upstream.status });
}
