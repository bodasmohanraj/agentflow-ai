-- For the separately deployed legacy PostgreSQL revision only. Apply in one
-- transaction on a release branch after checking the base schema. Other
-- installations run Alembic directly. Existing clients and logs are retained.
DO $migration$
BEGIN
    IF (SELECT count(*) FROM alembic_version) <> 1
        OR (SELECT version_num FROM alembic_version) <> '20261123_0002' THEN
        RAISE EXCEPTION 'Unexpected migration baseline';
    END IF;
    ALTER TABLE users ADD COLUMN token_version INTEGER NOT NULL DEFAULT 0;
    ALTER TABLE agent_execution_logs ADD COLUMN client_id INTEGER
        CONSTRAINT fk_agent_execution_logs_client_id REFERENCES clients(id);
    ALTER TABLE agent_execution_logs ADD COLUMN run_mode VARCHAR;
    CREATE INDEX ix_agent_execution_logs_client_id ON agent_execution_logs(client_id);
    ALTER TABLE approval_requests ADD COLUMN qa_passed BOOLEAN NOT NULL DEFAULT FALSE;
    UPDATE alembic_version SET version_num = '20261227_0002';
END
$migration$;
