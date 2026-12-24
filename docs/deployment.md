# Deployment

Back to the [README](../README.md).


Live at https://skillscan-os1h.onrender.com, on Render's free plan, from `render.yaml`
(see [Render](#render)).

## Memory

Measured on the developer's Windows 11 laptop, not on the live server (Python 3.13, one uvicorn process), reading the server
process's working set every 20 ms. "Before" is sentence-transformers on torch 2.15 (CPU);
"after" is ONNX Runtime 1.32. The two versions were run alternately, three times each for
the normal scans and twice for the largest ones, to share the machine's ups and downs:

| Moment | Before (torch) | After (ONNX Runtime) |
|---|---|---|
| Startup to ready (index opened, model loaded) | 17-42 s | 4-11 s |
| Memory after startup | 555 MB | 227 MB (256 MB at its peak while loading) |
| Peak over 7 scans of the fictional resume (5 plain, 2 with a pasted job) | 586-589 MB | **244-245 MB** |
| Peak over 7 of the largest scans (a 40,000-character resume, cut to the 30,000 read, and a 16,000-character job) | 673-675 MB | **299 MB** |
| Scan time, median of 7 (fictional resume) | 0.21 s | 0.15-0.17 s |
| Scan time, median of 7 (largest) | 3.7-3.8 s | 3.3 s |

The laptop (on battery, Balanced power plan) slowed down for minutes at a time during these
runs, and then both versions took several times longer. The startup times include every
run. The scan times leave out the runs made in those spells: one per version of the
normal scans (0.8 s before, 1.7 s after), and one ONNX run of the largest (median 5.7 s,
with one scan of 25 s).

The embeddings are the same as before. Texts embedded both ways: the 86 that building the
index and running the eval embed, plus the 46 jobs, the 12 eval resumes and 10 edge cases
(empty, accented and Chinese text, 3,000 characters with no spaces, 600 words, cut at 256
tokens). The token
ids matched exactly, the lowest cosine similarity was 0.99999988 and the largest difference
in any component 2.0e-7. Rebuilt with the ONNX model, the index gives the eval identical
results to `eval/results/taxonomy_jobs.json`, for every metric of every resume, with all
cores or with one thread.

ONNX Runtime keeps a memory pool as large as its largest batch, so `embedder.py` embeds 8
texts at a time: a batch of 32 long texts peaked near 1 GB, while 8 stays under 340 MB.
Turning the pool off saved little more and made long scans 8 times slower. Linux reports
memory a little differently and Docker is not installed here, so the image is not measured
yet. Plan on 512 MB, not less.

`EMBEDDING_THREADS` sets the threads ONNX Runtime may use (0, the default, means one per
core). On a host with a fraction of a CPU, set it to 1: a container sees all the host's
cores, not its share of them, and extra threads only wait for one another.

## Docker

```powershell
docker build -t skillscan .
docker run -p 8000:8000 -e LLM_PROVIDER=groq -e GROQ_API_KEY=<your key> skillscan
```

The `Dockerfile` has three stages. The first installs CPU-only torch (from PyTorch's CPU
index) and `requirements-export.txt`, downloads the model and runs
`backend/scripts/export_onnx.py`, which checks the ONNX model against torch. The second
installs `requirements.txt`, and fails if torch or sentence-transformers got in. The final
image takes the virtual environment from the second and only the model files from the
first, so it has no torch. It then builds the job index from the skills saved in
`backend/data/indexed_skills.json` (`seed_jobs.py --skills-from`: no LLM and no key), so
the container starts with everything local and never reaches the network for the model.
`.env` is never copied: `.dockerignore` leaves it out, and the build fails if one is
present. Keys come from the host's environment at run time. It runs as a non-root user,
listens on `PORT` (8000 by default) and has a health check on `/api/health`. **It has not
been built or run yet**: Docker is not available on this machine.

After changing `backend/data/jobs.json`, re-seed, then save the skills again with
`python backend/scripts/seed_jobs.py --export-skills backend/data/indexed_skills.json`.
A test fails until the file matches the jobs.

## Hosts

Free tiers with about 512 MB, checked against each host's own pricing and docs pages on
24 December 2026 (limits change; check again before choosing). The app's own startup,
4-11 s here on 12 cores, comes on top of each host's wake-up time, and on a tenth of a
CPU it is likely to be several times longer; that is not measured.

| Host (free tier) | Memory and CPU | Card needed? | Sleeps after | First visit after sleep | Other limits | Fit |
|---|---|---|---|---|---|---|
| Render (Free web service) | 512 MB, 0.1 CPU | Not for the free service, as far as the docs say (a payment method matters only for going over the free bandwidth) | 15 minutes with no incoming traffic | About a minute (a loading page shows) | 750 instance hours a month; may be restarted at any time; files on disk are lost on spin-down | **Fits (peak ~300 MB).** No card; slow first visit |
| Koyeb (Free instance) | 512 MB, 0.1 vCPU, 2 GB disk | Yes: a card, checked with a $29 hold that is then released | 1 hour with no traffic; cannot be changed | Not given for the free instance; 1-5 s for "deep sleep" in general, plus the app's startup | One free service per organization, in Frankfurt or Washington, D.C. | **Fits.** Stays up longest, but needs a card |
| Railway (Free plan) | Up to 1 vCPU and 0.5 GB per service | No | 5-10 minutes without *outgoing* traffic | Not stated | $5 of usage a month; services stop when it runs out; no custom domain | **Fits, tightly** (299 MB peak of 512) |
| Fly.io (Free plan) | Machine size not stated for the free plan; the smallest preset is 256 MB | $1 of credit with no card, for 7 days; $5 a month once a card is added | Configurable auto-stop; with the no-card credit, every machine stops after 5 minutes of running | Not stated | Up to 3 machines; past the $5 the whole month is billed | Fits with a card, at 512 MB |
| Google Cloud Run | Set per instance (512 MiB or more) | Yes: the free tier needs a billing account | Scales to zero when idle (no minimum instances) | Not stated: the app's own startup, about 4 s here | Each month 180,000 vCPU-seconds, 360,000 GiB-seconds and 2 million requests free | Fits; needs a billing account |
| Northflank (Sandbox) | Not stated on the pricing page ("Limited") | Yes: "a valid payment method is required" | Never: always on | No sleep | 2 services, 2 jobs, 1 database; up to $20 of resources a month; not for production | Unknown memory; card needed |
| Hugging Face Spaces (CPU basic) | 16 GB, 2 vCPU | Docker Spaces now need PRO, $9 a month | After an unstated time without visits | Not stated | Disk is not kept | Not free for a Docker app |

The pick for a free demo with no card is **Render**: the measured peak (245 MB for normal
scans, about 300 MB for the largest) leaves room in 512 MB, and the cost is about a minute
on the first visit after 15 idle minutes. **Koyeb** stays awake for an hour after each visit,
which suits a demo shown in one sitting, but needs a card. On any host, set
`TRUSTED_PROXY_HOPS` or `CLIENT_IP_HEADER` (see [API](how-it-works.md#api)) to how its proxy passes the
client address, and keep one instance, since the rate limits and the daily cap live in the
process.

## Render

`render.yaml` is a Render Blueprint: in the Render Dashboard choose New > Blueprint and this
repository. It makes one Docker web service on the free plan, health-checked on
`/api/health`, listening on Render's port 10000 (`PORT`), redeployed on each commit.

Settings, as set in `render.yaml` (Render asks for the secret one when the Blueprint is
created; change any of them later under the service's Environment):

| Variable | Value | Secret? | Why |
|---|---|---|---|
| `GROQ_API_KEY` | your Groq key | **Yes** | Only "Tailor my bullets" uses it; scans never do |
| `LLM_PROVIDER` | `groq` | No | |
| `PORT` | `10000` | No | Render's default port. The docs do not promise to set it, so it is set here |
| `EMBEDDING_THREADS` | `1` | No | A tenth of a CPU: more threads only wait for each other |
| `ANALYZE_DEADLINE_SECONDS` | `90` | No | See below |
| `TRUSTED_PROXY_HOPS` | `1` | No | See below |
| `CLIENT_IP_CHECK` | `0` | No | `1` only while checking the hop count |
| `RATE_LIMIT_PER_MINUTE`, `RATE_LIMIT_REWRITES_PER_MINUTE`, `REWRITES_PER_DAY` | `5`, `10`, `40` | No | The defaults, written out so they are easy to find |

Everything else keeps its default. With `LLM_PROVIDER=claude` or `gemini` instead, add
`ANTHROPIC_API_KEY` or `GEMINI_API_KEY` (secret) and that provider's model variables from
`.env.example`. Do not set `CHROMA_PATH`, `EMBEDDING_MODEL` or `EMBEDDING_MODEL_DIR`: the
image's index and model are built for the defaults. `CORS_ORIGINS` stays empty, because the
page and the API share one address.

**Scan time on 0.1 CPU.** One embedding thread used 0.9 CPU-seconds for the fictional
resume, and 1.6-4 for resumes of 2,500-8,000 characters. At a tenth of a CPU that is about
9 s and 15-40 s. The largest resume read (30,000 characters) used 7-15 CPU-seconds, so up
to about 2.5 minutes. `ANALYZE_DEADLINE_SECONDS=90` covers the first two and stops the
rest with "try again" (that scan's work still finishes in the background). Two scans at
once share the CPU. While a scan works, the server sends a keep-alive comment every 15
seconds, so the browser (which gives up after 60 seconds of silence) and Render's proxy keep
the connection open. These are estimates from this laptop's CPU time, not measured on Render.

*Live*, scans turned out faster than that estimate: 2.1 s for the fictional sample resume and
7.4 s for a 5,000-character one (see [API](how-it-works.md#api)). Past 5 seconds the scan page says the free
server is slow and offers the sample data.

**Client addresses.** Rate limits are kept per client address. Render's docs do not say how
`X-Forwarded-For` is built; they say only that requests pass through Cloudflare. Each proxy
appends the address it got the request from, and the app counts `TRUSTED_PROXY_HOPS` entries
from the right. One hop is the safe start. If it is too low, the app sees a proxy's address,
and visitors share a limit. If it is too high, a visitor could write their own address and
dodge the limit. uvicorn's own proxy handling stays off (`--no-proxy-headers`), so Render's
`FORWARDED_ALLOW_IPS` setting has no effect. To check it once live:

1. Set `CLIENT_IP_CHECK=1` under Environment and let the service restart.
2. Open `https://<your-service>.onrender.com/api/client-ip`. `client_ip` must be your own
   public address, the one a "what is my IP" page shows. In `x_forwarded_for`, your address
   should be the last entry. If it is the second-to-last, set `TRUSTED_PROXY_HOPS=2`.
3. Send a forged header:
   `curl -H "X-Forwarded-For: 203.0.113.7" https://<your-service>.onrender.com/api/client-ip`.
   `203.0.113.7` should appear on the left of `x_forwarded_for`, and `client_ip` must still
   be your address. If it shows `203.0.113.7`, the hop count is too high.
4. From another network (a phone on mobile data), `client_ip` should change to that
   network's address.
5. Set `CLIENT_IP_CHECK=0` again.

If `other_headers` shows `cf-connecting-ip` equal to your address even with the forged
header, `CLIENT_IP_HEADER=CF-Connecting-IP` is an alternative. Use it only if requests can
reach the service through Cloudflare alone, which Render's docs suggest but do not promise.
