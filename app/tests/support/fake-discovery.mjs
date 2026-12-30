// Preloaded ONLY by the production proxy regression runner; never imported by app.
// Makes the auth initiation test offline while retaining real Auth.js CSRF/state.
globalThis.fetch = async (input) => {
  const url = new URL(typeof input === "string" || input instanceof URL ? input : input.url);
  if (url.origin === "https://accounts.google.com" && url.pathname.endsWith("/.well-known/openid-configuration")) {
    return Response.json({
      issuer: "https://accounts.google.com", authorization_endpoint: "https://accounts.google.com/o/oauth2/v2/auth",
      token_endpoint: "https://oauth2.googleapis.com/token", jwks_uri: "https://www.googleapis.com/oauth2/v3/certs",
      userinfo_endpoint: "https://openidconnect.googleapis.com/v1/userinfo",
      response_types_supported: ["code"], subject_types_supported: ["public"],
      id_token_signing_alg_values_supported: ["RS256"], code_challenge_methods_supported: ["S256"],
    });
  }
  throw new Error("Production proxy fixture blocked unexpected outbound fetch");
};
