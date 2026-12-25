import { type NextRequest, NextResponse } from "next/server";

/**
 * Runs before every page. Sets the security headers, and on a developer's machine sends
 * /api to the backend. Online, CloudFront does that and LOCAL_API_URL is empty.
 */
export function proxy(request: NextRequest) {
  const { pathname, search } = request.nextUrl;
  const localApi = process.env.LOCAL_API_URL;
  if (localApi && pathname.startsWith("/api/")) {
    return NextResponse.rewrite(new URL(pathname + search, localApi));
  }
  const nonce = Buffer.from(crypto.randomUUID()).toString("base64");
  const policy = contentPolicy(nonce, process.env.MAP_STYLE_URL);
  const headers = new Headers(request.headers);
  headers.set("x-nonce", nonce);
  headers.set("Content-Security-Policy", policy);
  const response = NextResponse.next({ request: { headers } });
  response.headers.set("Content-Security-Policy", policy);
  response.headers.set("Cache-Control", "no-store");
  response.headers.set("Permissions-Policy", "geolocation=(self), camera=(), microphone=()");
  response.headers.set("Referrer-Policy", "no-referrer");
  response.headers.set("X-Content-Type-Options", "nosniff");
  if (!localApi) response.headers.set("Strict-Transport-Security", "max-age=31536000");
  return response;
}

function contentPolicy(nonce: string, mapStyle: string | undefined): string {
  const maps = mapStyle ? new URL(mapStyle).origin : "";
  const isDev = process.env.NODE_ENV === "development";
  return [
    "default-src 'self'",
    `script-src 'self' 'nonce-${nonce}' 'strict-dynamic'${isDev ? " 'unsafe-eval'" : ""}`,
    `style-src 'self' ${isDev ? "'unsafe-inline'" : `'nonce-${nonce}'`}`,
    `img-src 'self' blob: data: ${maps}`,
    `connect-src 'self' ${maps}`,
    "worker-src 'self' blob:",
    "font-src 'self'",
    "object-src 'none'",
    "base-uri 'self'",
    "form-action 'self'",
    "frame-ancestors 'none'",
  ].join("; ");
}

export const config = { matcher: ["/((?!_next/|maplibre/|favicon).*)"] };
