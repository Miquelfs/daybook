import { NextRequest, NextResponse } from "next/server";

const API =
  process.env.API_INTERNAL_URL ??
  process.env.NEXT_PUBLIC_API_URL ??
  "http://localhost:8000";

/** Upload a trainer-app .fit (MyWhoosh …) as an activity of its own. */
export async function POST(req: NextRequest) {
  // Forward the raw multipart body — re-parsing FormData strips the boundary.
  const contentType = req.headers.get("content-type") ?? "";
  const body = await req.arrayBuffer();
  const upstream = await fetch(`${API}/activities/import-fit`, {
    method: "POST",
    headers: { "content-type": contentType },
    body,
    cache: "no-store",
  });
  const data = await upstream.json();
  return NextResponse.json(data, { status: upstream.status });
}
