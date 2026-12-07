# Deploy Skill

1. Run `pytest` and `npm run build`.
2. Tag release `vX.Y.Z` and watch canary metrics for 5 minutes.
3. Roll back immediately if 5xx rate exceeds 0.5%.
