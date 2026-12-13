# Interior Design · D01 local studio

A local-first room design workspace built with Next.js, TypeScript, FastAPI and PostgreSQL. Save room context and drafts, compare an explicitly labelled simulated idea, and reopen projects after a restart. Two local test identities exercise project isolation.

## Local setup

Use Python 3.12, Node 24, pnpm 11.1.2 and PostgreSQL 18 binaries. The test suite also uses installed Google Chrome. The studio uses a private PostgreSQL Unix socket. It requires no Supabase credentials.

The ten authorized sample images are distributed separately in the D01 master review ZIP. From the repository root, restore them from your local copy and start the studio:

```sh
python3 scripts/restore_samples.py /path/to/D01-master-review.zip
python3.12 -m venv .venv
. scripts/env.sh
python -m pip install -r requirements.lock
pnpm install --frozen-lockfile
pnpm build
./scripts/start.sh
```

Open http://127.0.0.1:48210 and choose **Design with AI → Sunlit living room**. Ctrl+C stops the services. Saved data stays under the ignored local runtime directory.

With the studio stopped, run `./scripts/check.sh` to test the API, ownership, image handling, retry behavior, deletion, responsive UI and restart recovery in an isolated local database. The simulated result uses the authorized artwork. This development identity adapter is for loopback use only.
