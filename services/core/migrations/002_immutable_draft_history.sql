-- Erasure/retention policy changes require a separately reviewed migration.
CREATE FUNCTION refuse_history_rewrite() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION 'Saved draft revisions are append-only';
END
$$;
CREATE TRIGGER immutable_history BEFORE UPDATE OR DELETE ON history
FOR EACH ROW EXECUTE FUNCTION refuse_history_rewrite();
