/**
 * Catch-all proxy for /api/stix/* → SKYFALL_API_URL/stix/*
 *
 * Forwards all methods, adds X-Forge-Token from env,
 * and passes SSE streams through without buffering.
 */
export const runtime = "nodejs";       // required for streaming / fetch in Docker
export const dynamic = "force-dynamic"; // never cache; always server-render

import { NextRequest, NextResponse } from "next/server";

const API_BASE = (process.env.SKYFALL_API_URL ?? "http://localhost:8005").replace(/\/$/, "");
const FORGE_TOKEN = process.env.FORGE_API_TOKEN ?? "";

type RouteContext = { params: Promise<{ path: string[] }> };

async function proxy(req: NextRequest, context: RouteContext): Promise<Response> {
  const { path } = await context.params;
  const pathStr = Array.isArray(path) ? path.join("/") : path;

  const upstreamURL = new URL(`${API_BASE}/stix/${pathStr}`);
  // Forward query params
  req.nextUrl.searchParams.forEach((v, k) => upstreamURL.searchParams.set(k, v));

  const upstreamHeaders: HeadersInit = {
    "Content-Type": req.headers.get("Content-Type") ?? "application/json",
  };
  if (FORGE_TOKEN) {
    upstreamHeaders["X-Forge-Token"] = FORGE_TOKEN;
  }
  // Forward client-provided token too (for dev without env)
  const clientToken = req.headers.get("x-forge-token");
  if (clientToken && !FORGE_TOKEN) {
    upstreamHeaders["X-Forge-Token"] = clientToken;
  }

  const body = req.method !== "GET" && req.method !== "HEAD"
    ? await req.text().catch(() => undefined)
    : undefined;

  const upstream = await fetch(upstreamURL.toString(), {
    method: req.method,
    headers: upstreamHeaders,
    body,
    // @ts-expect-error duplex required for streaming bodies in some runtimes
    duplex: "half",
  });

  // SSE stream passthrough
  if (upstream.headers.get("content-type")?.includes("text/event-stream")) {
    return new Response(upstream.body, {
      status: upstream.status,
      headers: {
        "Content-Type": "text/event-stream",
        "Cache-Control": "no-cache",
        "X-Accel-Buffering": "no",
        Connection: "keep-alive",
      },
    });
  }

  const data = await upstream.json().catch(() => null);
  return NextResponse.json(data ?? {}, { status: upstream.status });
}

export const GET    = proxy;
export const POST   = proxy;
export const PUT    = proxy;
export const PATCH  = proxy;
export const DELETE = proxy;
