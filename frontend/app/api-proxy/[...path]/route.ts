import { NextResponse } from "next/server";

export const dynamic = "force-dynamic";
export const runtime = "nodejs";

type ProxyContext = { params: { path: string[] } };

async function proxy(request: Request, { params }: ProxyContext): Promise<Response> {
  const configuredHost = process.env.MANDATEPAY_API_HOST?.trim();
  if (!configuredHost) {
    return NextResponse.json(
      { detail: "The API proxy is not configured: MANDATEPAY_API_HOST is missing." },
      { status: 503 },
    );
  }

  let apiOrigin: URL;
  try {
    apiOrigin = new URL(
      /^[a-z][a-z\d+.-]*:\/\//i.test(configuredHost)
        ? configuredHost
        : `http://${configuredHost}`,
    );
    if (!["http:", "https:"].includes(apiOrigin.protocol) || apiOrigin.username || apiOrigin.password) {
      throw new Error("Unsupported API host URL");
    }
  } catch (error) {
    console.error("Invalid MANDATEPAY_API_HOST configuration", error);
    return NextResponse.json(
      { detail: "The API proxy has an invalid MANDATEPAY_API_HOST configuration." },
      { status: 503 },
    );
  }

  const path = params.path.map((part) => encodeURIComponent(part)).join("/");
  const incomingUrl = new URL(request.url);
  const upstreamUrl = `${apiOrigin.origin}/${path}${incomingUrl.search}`;
  const headers = new Headers();
  for (const name of ["accept", "authorization", "content-type"]) {
    const value = request.headers.get(name);
    if (value) headers.set(name, value);
  }

  const hasBody = !["GET", "HEAD"].includes(request.method);
  try {
    const upstream = await fetch(upstreamUrl, {
      method: request.method,
      headers,
      body: hasBody ? await request.arrayBuffer() : undefined,
      cache: "no-store",
      redirect: "manual",
    });
    const responseHeaders = new Headers();
    const contentType = upstream.headers.get("content-type");
    if (contentType) responseHeaders.set("content-type", contentType);
    responseHeaders.set("cache-control", "no-store");

    return new Response(upstream.body, {
      status: upstream.status,
      headers: responseHeaders,
    });
  } catch (error) {
    console.error(`MandatePay API proxy failed for ${request.method} ${upstreamUrl}`, error);
    return NextResponse.json(
      { detail: "The web service could not reach the MandatePay API. Check MANDATEPAY_API_HOST and the API service status." },
      { status: 502 },
    );
  }
}

export const GET = proxy;
export const HEAD = proxy;
export const POST = proxy;
export const PUT = proxy;
export const PATCH = proxy;
export const DELETE = proxy;
export const OPTIONS = proxy;
