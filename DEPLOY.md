# Publish EquityLens

The static site is ready in **dist/**. For a manual static upload, select that folder with index.html at its top level. Keep nested files in place. For a Git deployment from this application root, use the included vercel.json with the Other preset and no install or build step. Confirm the output is **dist**. Check that the preview includes Voice. After the production URL works, link that URL in README.md.

Keep the backend, test fixtures, operator files, model-training code and local databases outside the static document root. Running the Python service locally unlocks the extra tools listed in [VOICE.md](VOICE.md). The browser demo works without a Vapi key. To call, enter a domain-restricted public key in the panel. A private key must never go into frontend source, environment variables exposed to frontend code, or Git.

If your Vercel project uses the existing vercel/ root, use the included vercel/ folder to retain the optional feed function. Review its README before enabling the provider. The static demo intentionally uses synthetic data only.
