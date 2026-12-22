# Deploy EquityLens

The existing Vercel project uses the `vercel/` directory as its root. Its build restores the checked asset pack and serves only `dist/`. The browser demo runs on synthetic data. Keep the optional feed disabled unless the provider terms and access controls have been reviewed.

For a standalone static site, run `python setup_assets.py` at the repository root and upload only the contents of `dist/`. Run `python build_demo.py` to regenerate the demo after editing the application. Keep the Python service, private filings and any credentials outside the public directory.

[Voice configuration](VOICE.md)
