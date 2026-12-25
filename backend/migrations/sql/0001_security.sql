-- Two application roles. Neither owns a table, so row-level security always applies to them.
DO $$
BEGIN
    IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'kshetra_api') THEN
        CREATE ROLE kshetra_api LOGIN;
    END IF;
    IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'kshetra_worker') THEN
        CREATE ROLE kshetra_worker LOGIN;
    END IF;
    -- Online, roles log in with a short-lived AWS token and have no password.
    IF EXISTS (SELECT FROM pg_roles WHERE rolname = 'rds_iam') THEN
        GRANT rds_iam TO kshetra_api, kshetra_worker;
    END IF;
END $$;

-- Who is asking. The API sets app.user_id at the start of every transaction.
CREATE FUNCTION app_user() RETURNS uuid LANGUAGE sql STABLE
    AS $$ SELECT nullif(current_setting('app.user_id', true), '')::uuid $$;

-- These run as the table owner, so a rule on one table can look at another without a loop.
CREATE FUNCTION app_owns(field uuid) RETURNS boolean
    LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, public
    AS $$ SELECT EXISTS (SELECT FROM public.fields WHERE id = field AND owner_id = public.app_user()) $$;
CREATE FUNCTION app_shared(field uuid) RETURNS boolean
    LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, public
    AS $$ SELECT EXISTS (
        SELECT FROM public.field_shares s
        JOIN public.memberships m USING (org_id)
        JOIN public.users u ON u.id = m.user_id
        WHERE s.field_id = field AND m.user_id = public.app_user()
          AND u.role = 'centre' AND u.disabled_at IS NULL) $$;
CREATE FUNCTION app_admin() RETURNS boolean
    LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, public
    AS $$ SELECT EXISTS (
        SELECT FROM public.users
        WHERE id = public.app_user() AND role = 'admin' AND disabled_at IS NULL) $$;
CREATE FUNCTION app_reads_prediction(prediction uuid) RETURNS boolean
    LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, public
    AS $$ SELECT EXISTS (
        SELECT FROM public.predictions
        WHERE id = prediction AND (public.app_owns(field_id) OR public.app_shared(field_id))) $$;

DO $$
DECLARE t text;
BEGIN
    FOREACH t IN ARRAY ARRAY[
        'fields', 'field_soils', 'field_shares', 'crop_seasons', 'irrigations', 'jobs',
        'scenes', 'predictions', 'prediction_depths', 'prediction_patches', 'soil_samples',
        'consents'
    ] LOOP
        EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY', t);
        EXECUTE format('CREATE POLICY worker ON %I TO kshetra_worker USING (true) WITH CHECK (true)', t);
    END LOOP;
    -- Parts of a field: the owner may do everything, the centre may read when it is shared.
    FOREACH t IN ARRAY ARRAY['field_soils', 'field_shares', 'crop_seasons', 'irrigations'] LOOP
        EXECUTE format('CREATE POLICY own ON %I TO kshetra_api USING (app_owns(field_id)) WITH CHECK (app_owns(field_id))', t);
        EXECUTE format('CREATE POLICY shared ON %I FOR SELECT TO kshetra_api USING (app_shared(field_id))', t);
    END LOOP;
END $$;

CREATE POLICY own ON fields TO kshetra_api
    USING (owner_id = app_user()) WITH CHECK (owner_id = app_user());
CREATE POLICY shared ON fields FOR SELECT TO kshetra_api USING (app_shared(id));
CREATE POLICY own ON consents TO kshetra_api
    USING (user_id = app_user()) WITH CHECK (user_id = app_user());
CREATE POLICY own ON jobs TO kshetra_api
    USING (user_id = app_user() OR app_owns(field_id))
    WITH CHECK (user_id = app_user() AND (field_id IS NULL OR app_owns(field_id)));
CREATE POLICY admin ON jobs FOR SELECT TO kshetra_api USING (app_admin());
CREATE POLICY read ON predictions FOR SELECT TO kshetra_api
    USING (app_owns(field_id) OR app_shared(field_id));
CREATE POLICY read ON prediction_depths FOR SELECT TO kshetra_api
    USING (app_reads_prediction(prediction_id));
CREATE POLICY read ON prediction_patches FOR SELECT TO kshetra_api
    USING (app_reads_prediction(prediction_id));
CREATE POLICY read ON soil_samples FOR SELECT TO kshetra_api
    USING (app_owns(field_id) OR app_shared(field_id));
CREATE POLICY add ON soil_samples FOR INSERT TO kshetra_api
    WITH CHECK (app_shared(field_id) AND user_id = app_user());

-- What each role may do at all. Anything that is not listed is refused.
GRANT USAGE ON SCHEMA public TO kshetra_api, kshetra_worker;
GRANT SELECT, INSERT, UPDATE, DELETE ON users, sessions, login_states, memberships, fields,
    field_shares, crop_seasons, irrigations TO kshetra_api;
GRANT SELECT, INSERT, UPDATE ON usage_counts, idempotency_keys, consents TO kshetra_api;
GRANT DELETE ON idempotency_keys TO kshetra_api;
GRANT SELECT ON organisations, field_soils, predictions, prediction_depths,
    prediction_patches, source_status, model_versions TO kshetra_api;
GRANT SELECT, INSERT ON organisations, crops, crop_names, crop_values, soil_samples,
    jobs TO kshetra_api;
GRANT SELECT, INSERT, UPDATE ON crop_periods TO kshetra_api;
GRANT SELECT ON crop_sources TO kshetra_api;
GRANT UPDATE (approved_by, approved_at) ON crop_values TO kshetra_api;
GRANT INSERT ON audit_log TO kshetra_api, kshetra_worker;

GRANT SELECT ON users, fields, field_shares, field_soils, irrigations, crops, crop_names, crop_values,
    crop_periods TO kshetra_worker;
GRANT SELECT, UPDATE ON crop_seasons TO kshetra_worker;
GRANT SELECT, INSERT, UPDATE ON jobs, weather_days, scenes, source_status, crop_sources
    TO kshetra_worker;
GRANT SELECT, INSERT ON model_versions, predictions, prediction_depths, prediction_patches
    TO kshetra_worker;
GRANT SELECT, DELETE ON sessions, login_states, idempotency_keys, usage_counts, weather_days
    TO kshetra_worker;
