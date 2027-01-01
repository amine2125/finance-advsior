# ULYSSE

**A simulated investing app that checks what you want to do against the rules you set for yourself, and shows the facts behind the answer.**
PolyFinances Datathon 2026, "AlphaForge AI" case (National Bank × AWS × PolyFinances).

> **Simulation, not financial advice.** No real transaction is ever made. ULYSSE never says "buy", "sell" or "you should". Profiles and portfolios are fictitious; the market data is public.

Ulysses had himself tied to the mast to resist the sirens. Here the sirens are market hype, and the mast is a set of rules you wrote with a cool head.

## What the app does

- **Your rules.** A questionnaire about your risk tolerance, your financial situation and your knowledge produces a set of rules: maximum loss, horizon, concentration, tech, crypto, cash, and so on. Each rule says whether it came from you or is a default. You can change them, and every version is kept.
- **Order check.** While you enter a simulated order, code checks it against every rule and answers with one of three levels: fine, worth a look, or pause and think. You can always continue anyway.
- **Full analysis.** A fixed series of steps gathers the data, runs the calculations, checks the rules, lists the arguments for and against, and writes the result. Each number links to its evidence, and code rejects any sentence whose number has no proof.
- **Chat.** You type what you have in mind in French ("20 000 $ dans NVIDIA"). Code understands the request, calculates and answers. It does not recommend or predict.
- **Watcher ("la Vigie").** It looks for portfolio drift, unusual attention on a stock and changes in the market climate. It runs on request locally, and every hour in the AWS setup.
- **Time machine.** Replay the app at a past date, using only what had been published by then.
- **Portfolio with fictitious money.** Type your holdings, import a CSV or use a simulated broker connection, then buy, sell and deposit at real closing prices.
- **News.** SEC EDGAR filings and GDELT press articles, never later than the simulated date.
- **Learning.** A guided tour and seven short lessons.

By default no AI model is called: the texts are templates written in code. Amazon Bedrock (Claude) can be turned on to plan the analysis and write the texts ([see below](#use-amazon-bedrock)). Either way, code does every calculation and sets every level.

## Run it

You need Python 3.12+ (with `venv`; on Debian/Ubuntu: `sudo apt install python3-venv`), Node 20.19+ or 22.12+, `make`, and internet for the first build. There is no `.env` file and nothing to configure.

```bash
make setup        # Python environment and interface packages
make data         # first data build, a few minutes
make web-build    # build the interface
make api          # start the app: http://127.0.0.1:8000
```

`make data` is optional: if there is no data yet, the server builds it on first start.

Other commands:

```bash
make demo         # with the server running: ERASES local profiles and reloads the three demo profiles
make web          # with the server running: interface with live reload on http://localhost:5173
make bench        # test bench; overwrites bench/resultats/, shown on the "À propos" page
```

**Windows (PowerShell)**, without `make`, from the project folder:

```powershell
python -m venv backend\.venv
backend\.venv\Scripts\python -m pip install -e "backend[data,api,aws,dev]"
cd frontend; npm install; npm run build
cd ..\backend; .venv\Scripts\python -m ulysse.data.build
.venv\Scripts\uvicorn ulysse.api.server:app --port 8000     # http://127.0.0.1:8000
```

### Settings

Set these as environment variables, for example `ULYSSE_ASOF=2026-11-14 make api`.

| Variable | Default | Effect |
|---|---|---|
| `ULYSSE_ASOF` | today (Toronto) | Fixes "today" for a repeatable demo. Also stops the data refresh |
| `ULYSSE_ACTUALISATION` | `1` | `0` turns off the automatic data refresh |
| `ULYSSE_RECHERCHE_WEB` | `1` | `0` turns off the SEC EDGAR and GDELT lookups |
| `ULYSSE_SEC_USER_AGENT` | a sample address | Contact address sent to the SEC with each request, as its access policy asks. Set yours |
| `ULYSSE_LLM` | `simule` | `bedrock` uses Amazon Bedrock. `make api` always uses `simule` |
| `ULYSSE_BEDROCK_MODEL` | `anthropic.claude-opus-5-5` | Bedrock model |
| `ULYSSE_LLM_LIMITE_JOUR_USD` | `0` (no limit) | Estimated daily AI spending above which templates take over |

The variables used on AWS are in [infra/template.yaml](infra/template.yaml).

### Use Amazon Bedrock

You need an AWS account with access to the model. Sign in with the AWS CLI (`aws configure` or `aws sso login`), then start the server directly instead of with `make api`:

```bash
cd backend
ULYSSE_LLM=bedrock ULYSSE_LLM_LIMITE_JOUR_USD=5 .venv/bin/uvicorn ulysse.api.server:app --port 8000
```

If Bedrock refuses access or doesn't answer, the analysis still finishes with the code's rules and templates, and the screen says that no AI was used and why.

## How the data refresh works

- **First build.** `make data` combines the datathon's starter kit (31 assets, 2021-11-12 to 2026-11-12) with older prices back to 2016, exchange rates, interest rates, Wikipedia page views and fund holdings (State Street, iShares, and SEC reports for QQQ, ESGV and SPY's past).
- **Automatic refresh.** When the local server starts, then every day at 10:00 UTC (5 or 6 a.m. in Toronto), it downloads only the missing days from Yahoo Finance, the Bank of Canada, FRED and Wikipedia. Fund holdings (State Street, iShares) are refreshed at most once a week. New SEC fund reports are added when they are published: each fund files one per quarter, about two months after the date it describes, and the app shows that date. No restart is needed.
- **A day appears the next morning**, once its prices and dividends are complete.
- **Pages never wait for a market data download.** They read the last saved data.
- **If a source fails**, the app keeps its last data, says so on the "À propos" page and tries again an hour later.
- **By hand:** `make refresh`.

New data is saved in `data/build/datapack-live/`. Sources and processing: [docs/donnees.md](docs/donnees.md).

## Run the tests

```bash
make data         # once; without it, 107 of the 170 tests are skipped
make test         # 170 tests; no AWS, no network, no AI model
```

## Architecture

### AWS cloud architecture (serverless, no cost at rest)

This is the setup described in [infra/template.yaml](infra/template.yaml). Running the app locally uses none of it.

![ULYSSE AWS architecture](docs/aws-architecture.svg)

| AWS / external service | Role in ULYSSE | Why this choice (without over-engineering) |
|---|---|---|
| **Amazon CloudFront** | Single HTTPS entry point: serves the React interface (`/*`) from S3 and routes `/api/*` to the Lambda function URL through **Origin Access Control (OAC SigV4)** | One domain (no CORS issues), Gzip/Brotli compression, worldwide cache, buckets and Lambda never publicly exposed |
| **AWS Lambda** (a single `arm64` function, Python 3.12, Function URL) | Serverless monolith ("Lambdalith"): `/api/*` HTTP router, `numpy` analysis engine, deterministic verifier, built-in rate limiter (`429`), analysis orchestration and watcher runs | Avoids splitting into microservices, multiple cold starts, duplicating the 6.5 MB datapack, and API Gateway's 29 s limit |
| **Amazon S3 (`UiBucket` & `DataBucket`)** | `UiBucket`: compiled static files (`frontend/dist`). `DataBucket`: market datapack (~6.5 MB, copied once per container to `/tmp/datapack`) and traces/analyses over 300 KB | Encrypted storage (SSE-S3 AES-256), private (public access blocked), negligible cost (< $0.10/month) |
| **Amazon DynamoDB** (`PAY_PER_REQUEST`) | Single table (`pk` / `sk`): profiles, versioned contracts, simulated holdings, precomputed signal packs, audit log and daily LLM budget counter | Reads in a few milliseconds (< 300 ms for signals), pay per request ($0 at rest within the free tier) |
| **Amazon Cognito** (User Pool + public client) | Direct sign-in from the browser (passwords never pass through the backend); token validated with `GetUser` (`x-ulysse-jeton`) | Strict separation of profiles per account + 3 auto-confirmed demo accounts for the jury; free up to 10,000+ active users |
| **Amazon Bedrock** (Claude) | **Plan** the analysis tools and **write / rephrase**, only from the computed evidence (Pydantic structured outputs) | No calculation or decision by the LLM; protected by a daily USD cap (`ULYSSE_LLM_LIMITE_JOUR_USD`) with automatic fallback to a deterministic template |
| **Amazon EventBridge Scheduler** | Hourly trigger (`rate(1 hour)`) that invokes the same Lambda function with the `vigie` action | Precomputes drift, hype and market climate, and preloads SEC EDGAR / GDELT without a permanent server |
| **AWS Budgets** | Monthly cost alarm (email alerts at 80% of actual and 100% of forecast) | Financial guardrail at the AWS account level |
| **SEC EDGAR & GDELT DOC 2.0** | External public sources queried over HTTPS (strictly filtered `<= as_of` to respect the time machine, cached in `/tmp`) | Official U.S. regulatory filings (`10-K`, `10-Q`, `8-K`) and deduplicated worldwide press coverage, with no paid API key |

### Software architecture (a single codebase)

```
frontend/ (React + TypeScript)  ──/api──>  backend/ulysse (Python, a single codebase)
                                             ├─ data/        datapack + "as-of" view (no future information)
                                             ├─ analytics/   tools: risk, fund look-through, real bets, replays, bootstrap, hype, regimes
                                             ├─ contract/    contract, rule evaluation, contradictions, evidence-based ESG
                                             ├─ policy.py    signal policy (named rules, severity score)
                                             ├─ governance.py, verifier.py, writer.py, llm.py, orchestrator.py, vigie.py
                                             └─ api/         routes shared by the local server and the Lambda (+ built-in rate limiter)
infra/ (AWS SAM)   CloudFront → S3 (interface) + Lambda function URL; DynamoDB; S3 (data, evidence, traces);
                   EventBridge Scheduler (hourly watcher); Cognito; Bedrock; AWS budget — see docs/aws.md
bench/             test bench (labelled scenarios, properties, latency)
```

When an LLM is turned on, it only **plans** (chooses analysis modules), **writes** (from the evidence alone) and **rephrases** the chat's answers (checked like the analyses). Every calculation, rule and signal level is tested code.

## Useful links

The documents are in French.

| Document | Content |
|---|---|
| [docs/technique.md](docs/technique.md) | Methods, assumptions and validation |
| [docs/donnees.md](docs/donnees.md), [docs/hypotheses.md](docs/hypotheses.md) | Data sources; assumptions |
| [docs/aws.md](docs/aws.md) | AWS services and estimated cost |
| [docs/design.md](docs/design.md), [docs/ux/validation.md](docs/ux/validation.md) | Design system; UX review of the earlier interface |
| [docs/decisions.md](docs/decisions.md), [docs/journal.md](docs/journal.md), [docs/audit.md](docs/audit.md) | Decisions, project log, audit |
| [docs/pitch.md](docs/pitch.md) | Pitch outline and key messages |

## Licences

Code: to be decided by the team. Third-party skills in `.claude/skills/`: Apache-2.0 (Anthropic) and MIT (GitHub, Vercel), licences included. Data: each source's terms are in [docs/donnees.md](docs/donnees.md); raw downloads stay in a local cache that is not committed.
