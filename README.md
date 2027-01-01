# RoboScout AI

Human-in-the-loop autonomous robotics career discovery and application assistant built with **Python**, **LangGraph**, **Gemini API**, **Tavily**, **BeautifulSoup**, **Playwright**, **SQLite**, **Streamlit**, and **Gmail API**.

## Target Scope
- **Regions:** India (`IN`), Germany (`DE`), Switzerland (`CH`), Netherlands (`NL`), Singapore (`SG`)
- **Organizations:** Robotics startups, MNCs, and research laboratories
- **Roles:** Internships, working student / research roles, and eligible graduate roles (default graduation year: **2028**)
- **Domains:** Physical AI, Robotics Software, Computer Vision, Perception, Autonomous Systems, Reinforcement Learning, Isaac Sim, MuJoCo, and ROS2

## Security & Human-in-the-Loop Guarantees
1. **Strict Separation of AI vs. Sending:** The LangGraph discovery, verification, matching, and drafting modules have **zero** imports of `roboscout.sending` or Gmail OAuth credentials. There is no send node in the graph.
2. **Mandatory Approval & Cryptographic Hash Binding:** Every draft computes a canonical SHA-256 hash over `(recipient_email, subject, body, attachment_filename, attachment_sha256)`. Only a deterministic backend can send via Gmail OAuth after explicit approval of that exact hash. **Any edit** automatically invalidates prior approval and resets the draft to `DRAFT`.
3. **Duplicate-Send Prevention:** SQLite `BEGIN IMMEDIATE` write locks and partial unique indexes on `send_attempts` prevent duplicate live sends even across double-clicks or retries. Ambiguous network failures during send mark `SEND_UNKNOWN` instead of auto-retrying.
4. **No Guessed Emails:** Recruitment email addresses are extracted **only** when published verbatim in the fetched page text or `mailto:` links, always stored with their `source_url` and evidence snippet. Portal-only roles surface the official application link instead.
5. **Untrusted Content Defense:** Scraped HTML strips `<script>`, `<style>`, comments, and hidden elements, wraps external content in `<untrusted_content>` delimiters with escaped boundary tags, detects prompt-injection signals, and validates drafted emails against factual resume data.
6. **SSRF Protection:** Only `http`/`https` URLs resolving to public IPs are fetched, with every redirect hop re-validated.
7. **Dry-Run by Default:** `DRY_RUN=true` is the default across config, UI, and sender. Scheduled daily discovery **never** sends emails.
8. **Secrets & Resume Protection:** `.gitignore` strictly excludes `.env`, `resume.pdf`, `*.pdf`, `data/`, `secrets/`, `credentials.json`, `token.json`, `*.db`, and `logs/`. Logs automatically redact recognizable API keys and OAuth tokens.

## Project Structure
```text
JOB SCRAPPER/
├── .env.example
├── .gitignore
├── pyproject.toml
├── scripts/
│   ├── run_daily_discovery.py      # Discovery-only CLI / APScheduler daemon
│   ├── register_windows_task.ps1   # Optional Windows Task Scheduler setup
│   └── seed_ats_boards.json        # Starter Greenhouse/Lever/Ashby boards
├── src/roboscout/
│   ├── config.py                   # pydantic-settings (DRY_RUN=true default)
│   ├── logging_config.py           # Rotating logs + secret redaction
│   ├── schemas.py                  # Shared Pydantic schemas
│   ├── security/                   # Hashing, sanitizer, SSRF guard, email guard, redaction
│   ├── db/                         # SQLite WAL schema & typed repository
│   ├── ingestion/                  # resume.pdf parser & CandidateProfile builder
│   ├── discovery/                  # Tavily + Greenhouse + Lever + Ashby + dedupe
│   ├── verification/               # BS4/Playwright fetcher + active/eligibility/contact checks
│   ├── matching/                   # Explainable 100-pt rubric + bounded Gemini enrichment
│   ├── drafting/                   # Factual-only email drafting + grounding check
│   ├── graph/                      # LangGraph pipeline (NO send node)
│   ├── sending/                    # Approval state machine + Gmail OAuth sender
│   ├── scheduling/                 # Discovery-only APScheduler wrapper
│   └── ui/                         # Streamlit multipage HITL dashboard
└── tests/                          # Unit, security, graph, and safety invariant tests
```

## Quick Start

### 1. Install Dependencies
```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -e ".[dev]"
playwright install chromium
```

### 2. Configure Environment & Resume
```powershell
Copy-Item .env.example .env
```
Edit `.env` locally with your `GEMINI_API_KEY` and `TAVILY_API_KEY` (keep `DRY_RUN=true` while testing). Place your resume locally at `data/resume.pdf` (gitignored).

### 3. Launch the Streamlit Dashboard
```powershell
streamlit run src/roboscout/ui/app.py
```
1. Open **Profile & Settings** and click **Parse / Refresh `resume.pdf`**.
2. Open **Discover Jobs** and click **Run Discovery Pipeline Now**.
3. Open **Review Queue** to filter roles, inspect match breakdowns, edit drafts, and individually **Approve / Reject / Simulate Send**.
4. Open **Application History** to audit every approval, invalidation, dry-run, and live send attempt.

### 4. Gmail OAuth Setup (Optional, for Live Sending)
1. In Google Cloud Console, enable the **Gmail API** and create an **OAuth 2.0 Client ID** of type **Desktop App**.
2. Download the JSON file to `secrets/credentials.json` (gitignored).
3. Request scope is strictly minimal: `https://www.googleapis.com/auth/gmail.send`.
4. Only when ready to send real individually approved emails, set `DRY_RUN=false` in `.env` and restart Streamlit. You will still have to approve each exact draft AND check the explicit confirmation box per email.

### 5. Scheduled Daily Discovery (Never Auto-Sends)
- **One-shot run:**
  ```powershell
  python scripts/run_daily_discovery.py
  ```
- **In-process APScheduler daemon:**
  ```powershell
  python scripts/run_daily_discovery.py --daemon --hour 9 --minute 0
  ```
- **Windows Task Scheduler:**
  ```powershell
  .\scripts\register_windows_task.ps1 -Time "09:00"
  ```

## Matching Rubric (100 Points)
| Dimension | Max Score | Criteria |
|---|---:|---|
| Skill & Tech Stack Match | 40 | Overlap across Physical AI, Robotics Software, CV, Perception, Autonomy, RL, Isaac Sim, MuJoCo, ROS2, and resume skills |
| Role & Domain Alignment | 25 | Internships, research/student roles, and eligible graduate roles in robotics |
| Eligibility & 2028 Fit | 20 | Active posting status + Class of 2028 / current student eligibility |
| Location & Organization Fit | 15 | Target regions (`IN`, `DE`, `CH`, `NL`, `SG`) + startup/MNC/research lab classification |

## Running Tests
```powershell
pytest
```
All tests run completely offline using mocked HTTP/ATS/Tavily responses and temporary SQLite databases.
