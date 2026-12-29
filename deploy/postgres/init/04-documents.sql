CREATE TABLE IF NOT EXISTS documents (
 id uuid PRIMARY KEY,
 owner_id bigint NOT NULL REFERENCES users(id),
 product_id bigint REFERENCES products(id),
 created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS docs_owner ON documents(owner_id);
CREATE TABLE IF NOT EXISTS document_versions (
 id uuid PRIMARY KEY,
 document_id uuid NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
 version int NOT NULL CHECK(version>0),
 filename text NOT NULL,
 digest text NOT NULL,
 pages int NOT NULL,
 state text NOT NULL CHECK(state IN ('indexing','failed','ready','archived')),
 build uuid NOT NULL UNIQUE,
 created_at timestamptz NOT NULL DEFAULT now(),
 UNIQUE(document_id,version)
);
CREATE UNIQUE INDEX IF NOT EXISTS docs_active ON document_versions(document_id) WHERE state='ready';
CREATE INDEX IF NOT EXISTS docs_digest ON document_versions(digest);
CREATE TABLE IF NOT EXISTS document_sections (
 build uuid NOT NULL REFERENCES document_versions(build) ON DELETE CASCADE,
 section int NOT NULL,
 page_no int NOT NULL CHECK(page_no>0),
 body text NOT NULL,
 PRIMARY KEY(build,section)
);
