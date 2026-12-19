CREATE TABLE IF NOT EXISTS tickets (
    ticket_id INTEGER PRIMARY KEY,
    conversation_id TEXT NOT NULL REFERENCES conversations(conversation_id),
    subject TEXT NOT NULL,
    description TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT '待處理'
        CHECK (status IN ('待處理', '處理中', '已結案')),
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

-- 既有對話若沒有擁有人紀錄，仍保留資料，但不開放認領。
CREATE TABLE IF NOT EXISTS support_owners (
    conversation_id TEXT PRIMARY KEY REFERENCES conversations(conversation_id),
    owner TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS support_by_owner ON support_owners(owner);
CREATE INDEX IF NOT EXISTS tickets_by_conversation ON tickets(conversation_id);

CREATE TABLE IF NOT EXISTS ticket_drafts (
    conversation_id TEXT PRIMARY KEY REFERENCES support_owners(conversation_id),
    token TEXT NOT NULL UNIQUE,
    action TEXT NOT NULL CHECK (action IN ('create_ticket','update_ticket','close_ticket')),
    ticket_id INTEGER REFERENCES tickets(ticket_id),
    subject TEXT NOT NULL,
    description TEXT NOT NULL,
    expires_at INTEGER NOT NULL
);
