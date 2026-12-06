ALTER TABLE jobs ADD COLUMN available_at REAL NOT NULL DEFAULT 0;
ALTER TABLE case_jobs ADD COLUMN available_at REAL NOT NULL DEFAULT 0;
CREATE TABLE workflow_transitions(id INTEGER PRIMARY KEY AUTOINCREMENT,entity_id TEXT NOT NULL,state TEXT NOT NULL,detail TEXT NOT NULL,created TEXT NOT NULL);
CREATE TABLE extraction_versions(id INTEGER PRIMARY KEY AUTOINCREMENT,document_id TEXT NOT NULL,data TEXT,metadata TEXT NOT NULL,source TEXT NOT NULL,created TEXT NOT NULL);
CREATE TABLE finding_decisions(case_id TEXT NOT NULL,finding_id TEXT NOT NULL,fingerprint TEXT NOT NULL,decision TEXT NOT NULL,note TEXT NOT NULL,created TEXT NOT NULL,PRIMARY KEY(case_id,finding_id));
CREATE TABLE workspace_settings(key TEXT PRIMARY KEY,value TEXT NOT NULL);
CREATE TABLE worker_leases(owner TEXT PRIMARY KEY,pid INTEGER NOT NULL,heartbeat REAL NOT NULL);
CREATE TABLE approved_folders(path TEXT PRIMARY KEY,created TEXT NOT NULL);
