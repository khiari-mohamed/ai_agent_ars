-- Run as postgres when deploying.
-- Replace passwords before applying; never commit the rendered file.

DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'ars_app') THEN
        CREATE ROLE ars_app LOGIN PASSWORD 'CHANGE_ME_APP_ROLE_PASSWORD';
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'ars_audit') THEN
        CREATE ROLE ars_audit LOGIN PASSWORD 'CHANGE_ME_AUDIT_ROLE_PASSWORD';
    END IF;
END
$$;

GRANT CONNECT ON DATABASE ars_agent TO ars_app, ars_audit;
GRANT USAGE ON SCHEMA public TO ars_app;
GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO ars_app;
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO ars_app;

REVOKE ALL ON TABLE audit_events FROM PUBLIC;
REVOKE ALL ON TABLE audit_events FROM ars_app;
GRANT INSERT, SELECT ON TABLE audit_events TO ars_app;
GRANT SELECT ON TABLE audit_events TO ars_audit;

ALTER DEFAULT PRIVILEGES IN SCHEMA public
    GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO ars_app;
ALTER DEFAULT PRIVILEGES IN SCHEMA public
    GRANT USAGE, SELECT ON SEQUENCES TO ars_app;
