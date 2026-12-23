# EquityLens on Vercel

The production project uses the vercel directory. build.py enables the same-origin /api/feed function and the first market refresh. Set EQUITYLENS_ALLOW_FEED=1 in production and redeploy. If Yahoo returns no usable bars, the interface keeps the sample data labelled as synthetic. The standalone HTML build intentionally stays offline.
