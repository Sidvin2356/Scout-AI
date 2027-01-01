PRAGMA foreign_keys = ON;
PRAGMA journal_mode = WAL;

CREATE TABLE IF NOT EXISTS candidate_profiles (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    full_name TEXT NOT NULL,
    email TEXT,
    graduation_year INTEGER NOT NULL,
    resume_sha256 TEXT,
    profile_json TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    updated_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS discovery_runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    trigger_source TEXT NOT NULL DEFAULT 'manual', -- manual | scheduled
    status TEXT NOT NULL DEFAULT 'running',        -- running | completed | failed
    jobs_discovered INTEGER NOT NULL DEFAULT 0,
    jobs_verified INTEGER NOT NULL DEFAULT 0,
    jobs_matched INTEGER NOT NULL DEFAULT 0,
    drafts_created INTEGER NOT NULL DEFAULT 0,
    error_message TEXT,
    started_at TEXT NOT NULL DEFAULT (datetime('now')),
    finished_at TEXT
);

CREATE TABLE IF NOT EXISTS organizations (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE,
    org_type TEXT NOT NULL DEFAULT 'unknown',      -- startup | mnc | research_lab | unknown
    country_code TEXT,
    ats_type TEXT NOT NULL DEFAULT 'custom',       -- greenhouse | lever | ashby | custom
    ats_board_slug TEXT,
    careers_url TEXT,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS jobs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    org_id INTEGER NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
    discovery_run_id INTEGER REFERENCES discovery_runs(id) ON DELETE SET NULL,
    title TEXT NOT NULL,
    role_type TEXT NOT NULL DEFAULT 'other',       -- internship | graduate | research | student_worker | other
    location_raw TEXT NOT NULL DEFAULT '',
    country_code TEXT,
    work_mode TEXT NOT NULL DEFAULT 'unknown',     -- onsite | hybrid | remote | unknown
    official_url TEXT NOT NULL UNIQUE,
    final_url TEXT,
    apply_mode TEXT NOT NULL DEFAULT 'portal',     -- email | portal | both
    status TEXT NOT NULL DEFAULT 'unverified',     -- active | expired | unverified
    eligibility_2028 TEXT NOT NULL DEFAULT 'unclear', -- eligible | unclear | ineligible
    eligibility_notes TEXT NOT NULL DEFAULT '',
    application_instructions TEXT NOT NULL DEFAULT '',
    description_sanitized TEXT NOT NULL DEFAULT '',
    fetch_method TEXT NOT NULL DEFAULT 'http',
    verification_notes TEXT NOT NULL DEFAULT '',
    injection_signals_json TEXT NOT NULL DEFAULT '[]',
    published_at TEXT,
    verified_at TEXT,
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    updated_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS job_sources (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    job_id INTEGER NOT NULL REFERENCES jobs(id) ON DELETE CASCADE,
    source_url TEXT NOT NULL,
    published_email TEXT,
    email_evidence_snippet TEXT,
    extraction_method TEXT,
    source_kind TEXT NOT NULL DEFAULT 'posting',   -- posting | careers_page | ats_api
    fetched_at TEXT NOT NULL DEFAULT (datetime('now')),
    UNIQUE(job_id, source_url, published_email)
);

CREATE TABLE IF NOT EXISTS match_scores (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    job_id INTEGER NOT NULL REFERENCES jobs(id) ON DELETE CASCADE,
    profile_id INTEGER NOT NULL REFERENCES candidate_profiles(id) ON DELETE CASCADE,
    total_score INTEGER NOT NULL CHECK(total_score BETWEEN 0 AND 100),
    skill_score INTEGER NOT NULL CHECK(skill_score BETWEEN 0 AND 40),
    role_score INTEGER NOT NULL CHECK(role_score BETWEEN 0 AND 25),
    eligibility_score INTEGER NOT NULL CHECK(eligibility_score BETWEEN 0 AND 20),
    location_score INTEGER NOT NULL CHECK(location_score BETWEEN 0 AND 15),
    breakdown_json TEXT NOT NULL,
    scored_at TEXT NOT NULL DEFAULT (datetime('now')),
    UNIQUE(job_id, profile_id)
);

CREATE TABLE IF NOT EXISTS email_drafts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    job_id INTEGER NOT NULL UNIQUE REFERENCES jobs(id) ON DELETE CASCADE,
    recipient_email TEXT NOT NULL,
    recipient_source_url TEXT NOT NULL,
    subject TEXT NOT NULL,
    body TEXT NOT NULL,
    attachment_path TEXT,
    attachment_sha256 TEXT,
    payload_hash TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'DRAFT' CHECK(status IN (
        'DRAFT', 'APPROVED', 'REJECTED', 'PENDING_SEND',
        'SENT', 'DRY_RUN_SENT', 'FAILED', 'SEND_UNKNOWN'
    )),
    approved_hash TEXT,
    approved_at TEXT,
    grounding_passed INTEGER NOT NULL DEFAULT 1,
    grounding_issues_json TEXT NOT NULL DEFAULT '[]',
    version INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    updated_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS approvals (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    draft_id INTEGER NOT NULL REFERENCES email_drafts(id) ON DELETE CASCADE,
    decision TEXT NOT NULL CHECK(decision IN ('APPROVED', 'REJECTED', 'INVALIDATED')),
    approved_hash TEXT,
    note TEXT NOT NULL DEFAULT '',
    decided_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS send_attempts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    draft_id INTEGER NOT NULL REFERENCES email_drafts(id) ON DELETE CASCADE,
    job_id INTEGER NOT NULL REFERENCES jobs(id) ON DELETE CASCADE,
    recipient_email TEXT NOT NULL,
    payload_hash TEXT NOT NULL,
    is_dry_run INTEGER NOT NULL DEFAULT 1,
    status TEXT NOT NULL CHECK(status IN (
        'PENDING_SEND', 'SENT', 'DRY_RUN_SENT', 'FAILED', 'SEND_UNKNOWN'
    )),
    gmail_message_id TEXT,
    thread_id TEXT,
    error_message TEXT,
    attempted_at TEXT NOT NULL DEFAULT (datetime('now'))
);

-- Database-level duplicate-send prevention for live emails
CREATE UNIQUE INDEX IF NOT EXISTS idx_unique_live_send_job_recipient
    ON send_attempts(job_id, lower(recipient_email))
    WHERE is_dry_run = 0 AND status IN ('PENDING_SEND', 'SENT', 'SEND_UNKNOWN');

CREATE UNIQUE INDEX IF NOT EXISTS idx_unique_live_send_hash
    ON send_attempts(payload_hash)
    WHERE is_dry_run = 0 AND status = 'SENT';

CREATE TABLE IF NOT EXISTS application_history (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    job_id INTEGER NOT NULL REFERENCES jobs(id) ON DELETE CASCADE,
    draft_id INTEGER REFERENCES email_drafts(id) ON DELETE SET NULL,
    event_type TEXT NOT NULL,
    details TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE INDEX IF NOT EXISTS idx_jobs_status_country ON jobs(status, country_code);
CREATE INDEX IF NOT EXISTS idx_drafts_status ON email_drafts(status);
CREATE INDEX IF NOT EXISTS idx_match_total_score ON match_scores(total_score DESC);
