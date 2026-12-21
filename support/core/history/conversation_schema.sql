CREATE TABLE IF NOT EXISTS conversations (
    conversation_id TEXT PRIMARY KEY NOT NULL,
    messages TEXT NOT NULL DEFAULT '[]'
        CHECK (json_valid(messages) AND json_type(messages) = 'array'),
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
