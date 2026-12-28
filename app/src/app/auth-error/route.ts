export function GET(request: Request) {
  const error = new URL(request.url).searchParams.get("error");
  const state = error === "AccessDenied" ? "not-invited" :
    error === "OAuthAccountNotLinked" || error === "OAuthCallbackError" ? "cancelled" : "network-error";
  // The server URL may contain its bind address behind a proxy. Keep browser
  // navigation relative to the public origin, never to request.url's origin.
  return new Response(null, { status: 307, headers: { Location: `/sign-in?state=${state}` } });
}
