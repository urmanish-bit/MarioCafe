# Marioz Cafe Dashboard - Vercel package v0.1.2

## Deploy
1. Extract this ZIP.
2. Upload the **contents of this folder** to the root of a GitHub repository. `vercel.json`, `requirements.txt`, `api/`, and `app/` must be directly at repository root (do not keep an extra enclosing folder).
3. Import the repository in Vercel and deploy with the default Python build settings.
4. If replacing an existing deployment, push a new commit or use Redeploy after the repository files have been updated.

## Important database note
This build avoids writing to Vercel's read-only deployment directory. It uses SQLite at `/tmp/marioz_cafe.db` when running on Vercel so the function can start. `/tmp` is temporary and is not reliable persistent storage. Data can be lost between function instances or deployments. Do not use this for real cafe transactions until PostgreSQL (for example Neon or Supabase) is configured and the app is migrated to it.

## Troubleshooting
If deployment still fails, open Vercel -> Project -> Deployments -> latest deployment -> Functions -> `api/index.py` -> Runtime Logs and share the full traceback. Also check that the project root contains `vercel.json`, `requirements.txt`, `api/index.py`, and `app/main.py`.
