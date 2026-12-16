import { NextRequest, NextResponse } from "next/server";

const API =
  process.env.API_INTERNAL_URL ??
  process.env.NEXT_PUBLIC_API_URL ??
  "http://localhost:8000";

/** Look a title's poster up again (POST /shows/{id}/cover on the Pi). */
export async function POST(_req: NextRequest, { params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  const upstream = await fetch(`${API}/shows/${id}/cover`, { method: "POST", cache: "no-store" });
  return NextResponse.json(await upstream.json(), { status: upstream.status });
}
