CREATE TABLE IF NOT EXISTS claim_drafts (
 action_id UUID PRIMARY KEY,
 thread_id UUID NOT NULL REFERENCES chat_threads(id) ON DELETE CASCADE,
 user_id BIGINT NOT NULL REFERENCES users(id),
 body TEXT NOT NULL,
 created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS drafts_owner ON claim_drafts(user_id,thread_id);
