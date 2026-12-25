CREATE EXTENSION IF NOT EXISTS postgis;
CREATE EXTENSION IF NOT EXISTS pg_trgm;

-- People -----------------------------------------------------------------------------------
CREATE TABLE users (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    login_id text NOT NULL UNIQUE,             -- the login service's ID for this person
    username text NOT NULL UNIQUE,
    display_name text NOT NULL,
    role text NOT NULL CHECK (role IN ('farmer', 'centre', 'admin')),
    language text NOT NULL DEFAULT 'en' CHECK (language IN ('en', 'hi')),
    phone_encrypted bytea,
    confirm_estimates boolean NOT NULL DEFAULT true,
    disabled_at timestamptz,
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE organisations (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    name text NOT NULL UNIQUE
);
CREATE TABLE memberships (
    user_id uuid REFERENCES users ON DELETE CASCADE,
    org_id uuid REFERENCES organisations ON DELETE CASCADE,
    PRIMARY KEY (user_id, org_id)
);
CREATE TABLE sessions (
    id_hash bytea PRIMARY KEY,                 -- SHA-256; the real ID is only in the cookie
    user_id uuid NOT NULL REFERENCES users ON DELETE CASCADE,
    created_at timestamptz NOT NULL DEFAULT now(),
    last_used_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX ON sessions (user_id);
CREATE TABLE login_states (
    state_hash bytea PRIMARY KEY,
    nonce text NOT NULL,
    verifier text NOT NULL,
    return_path text NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now()
);

-- Crops ------------------------------------------------------------------------------------
CREATE TABLE crops (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    name text NOT NULL UNIQUE,
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE crop_names (
    name text PRIMARY KEY,                     -- lower case, any script
    crop_id uuid NOT NULL REFERENCES crops ON DELETE CASCADE
);
CREATE INDEX ON crop_names USING gin (name gin_trgm_ops);
CREATE TABLE crop_values (
    crop_id uuid REFERENCES crops ON DELETE CASCADE,
    version integer,
    key text,
    number double precision NOT NULL,
    source_url text NOT NULL CHECK (source_url <> ''),
    proposed_by uuid REFERENCES users ON DELETE SET NULL,
    proposed_at timestamptz NOT NULL DEFAULT now(),
    approved_by uuid REFERENCES users ON DELETE SET NULL,
    approved_at timestamptz,
    PRIMARY KEY (crop_id, version, key)
);
CREATE TABLE crop_periods (
    crop_id uuid REFERENCES crops ON DELETE CASCADE,
    state text,
    first_month smallint NOT NULL CHECK (first_month BETWEEN 1 AND 12),
    first_day smallint NOT NULL CHECK (first_day BETWEEN 1 AND 28),
    last_month smallint NOT NULL CHECK (last_month BETWEEN 1 AND 12),
    last_day smallint NOT NULL CHECK (last_day BETWEEN 1 AND 28),
    source_url text NOT NULL CHECK (source_url <> ''),
    proposed_by uuid REFERENCES users ON DELETE SET NULL,
    approved_by uuid REFERENCES users ON DELETE SET NULL,
    approved_at timestamptz,
    PRIMARY KEY (crop_id, state)
);
CREATE TABLE crop_sources (
    crop_id uuid REFERENCES crops ON DELETE CASCADE,
    url text,
    title text NOT NULL,
    text text NOT NULL,
    searched_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (crop_id, url)
);

-- Fields -----------------------------------------------------------------------------------
CREATE TABLE fields (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    owner_id uuid NOT NULL REFERENCES users ON DELETE CASCADE,
    name text NOT NULL,
    boundary geometry(Polygon, 4326) NOT NULL,
    area_ha double precision NOT NULL CHECK (area_ha BETWEEN 0.05 AND 100),
    state text,
    version integer NOT NULL DEFAULT 1,
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX ON fields (owner_id);
CREATE TABLE field_soils (
    field_id uuid REFERENCES fields ON DELETE CASCADE,
    top_cm double precision,
    bottom_cm double precision NOT NULL,
    field_capacity double precision NOT NULL,
    wilting_point double precision NOT NULL,
    source text NOT NULL,
    PRIMARY KEY (field_id, top_cm)
);
CREATE TABLE field_shares (
    field_id uuid REFERENCES fields ON DELETE CASCADE,
    org_id uuid REFERENCES organisations ON DELETE CASCADE,
    PRIMARY KEY (field_id, org_id)
);
CREATE TABLE consents (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    user_id uuid NOT NULL REFERENCES users ON DELETE CASCADE,
    field_id uuid REFERENCES fields ON DELETE CASCADE,
    wording text NOT NULL,                     -- version of the text the farmer agreed to
    given_at timestamptz NOT NULL DEFAULT now(),
    ended_at timestamptz
);
CREATE INDEX ON consents (user_id);
CREATE TABLE crop_seasons (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    field_id uuid NOT NULL REFERENCES fields ON DELETE CASCADE,
    crop_id uuid NOT NULL REFERENCES crops,
    sowing_earliest date,
    sowing_latest date,
    sowing_source text NOT NULL DEFAULT 'unknown'
        CHECK (sowing_source IN ('farmer', 'estimate', 'unknown')),
    started_at timestamptz NOT NULL DEFAULT now(),
    ended_at timestamptz,
    CHECK ((sowing_earliest IS NULL) = (sowing_latest IS NULL)),
    CHECK (sowing_earliest <= sowing_latest)
);
CREATE UNIQUE INDEX one_season ON crop_seasons (field_id) WHERE ended_at IS NULL;
CREATE TABLE irrigations (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    field_id uuid NOT NULL REFERENCES fields ON DELETE CASCADE,
    day date NOT NULL,
    amount_mm double precision CHECK (amount_mm BETWEEN 1 AND 300),  -- empty: not known
    method text,
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX ON irrigations (field_id, day DESC);

-- Work -------------------------------------------------------------------------------------
CREATE TABLE jobs (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    kind text NOT NULL CHECK (kind IN ('predict', 'crop_lookup')),
    user_id uuid REFERENCES users ON DELETE CASCADE,        -- empty: made by the daily plan
    field_id uuid REFERENCES fields ON DELETE CASCADE,
    crop_id uuid REFERENCES crops ON DELETE CASCADE,
    status text NOT NULL DEFAULT 'queued'
        CHECK (status IN ('queued', 'running', 'done', 'failed')),
    step text,
    attempts integer NOT NULL DEFAULT 0,
    error_code text,
    created_at timestamptz NOT NULL DEFAULT now(),
    claimed_at timestamptz,
    finished_at timestamptz,
    CHECK ((kind = 'predict') = (field_id IS NOT NULL)),
    CHECK ((kind = 'crop_lookup') = (crop_id IS NOT NULL))
);
CREATE UNIQUE INDEX one_job_per_field ON jobs (field_id) WHERE status IN ('queued', 'running');
CREATE UNIQUE INDEX one_job_per_crop ON jobs (crop_id) WHERE status IN ('queued', 'running');
CREATE INDEX ON jobs (created_at);
CREATE TABLE weather_days (
    cell text,                                 -- rounded position, shared between fields
    source text,
    day date,
    rain_mm double precision,
    tmin_c double precision,
    tmax_c double precision,
    humidity_pct double precision,
    wind_ms double precision,
    solar_mj double precision,
    PRIMARY KEY (cell, source, day)
);
CREATE TABLE scenes (
    field_id uuid REFERENCES fields ON DELETE CASCADE,
    boundary_version integer,
    satellite text,
    direction text,                            -- '' when it does not matter
    day date,
    file_key text NOT NULL,
    clear_share double precision NOT NULL,
    PRIMARY KEY (field_id, boundary_version, satellite, day)
);
CREATE TABLE source_status (
    name text PRIMARY KEY,
    failures integer NOT NULL DEFAULT 0,
    paused_until timestamptz,
    last_success_at timestamptz
);

-- Results ----------------------------------------------------------------------------------
CREATE TABLE model_versions (
    version text PRIMARY KEY,
    status text NOT NULL,
    first_used_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE predictions (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    field_id uuid NOT NULL REFERENCES fields ON DELETE CASCADE,
    boundary_version integer NOT NULL,
    run_date date NOT NULL,
    model_version text NOT NULL REFERENCES model_versions,
    input_hash text NOT NULL,
    weather_day date NOT NULL,
    weather_source text NOT NULL,
    image_day date,
    test_data boolean NOT NULL,                -- true: made-up inputs, never real advice
    label text NOT NULL,
    first_day date,
    last_day date,
    chances jsonb NOT NULL,
    reasons jsonb NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (field_id, run_date, input_hash)
);
CREATE INDEX ON predictions (field_id, created_at DESC);
CREATE TABLE prediction_depths (
    prediction_id uuid REFERENCES predictions ON DELETE CASCADE,
    depth_cm integer,
    estimate double precision NOT NULL,
    low double precision NOT NULL,
    high double precision NOT NULL,
    dry_chance double precision NOT NULL,
    method text NOT NULL,
    PRIMARY KEY (prediction_id, depth_cm)
);
CREATE TABLE prediction_patches (
    prediction_id uuid REFERENCES predictions ON DELETE CASCADE,
    number integer,
    shape geometry(Geometry, 4326) NOT NULL,
    area_ha double precision NOT NULL,
    difference double precision NOT NULL,
    label text NOT NULL,
    PRIMARY KEY (prediction_id, number)
);
CREATE TABLE soil_samples (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    field_id uuid NOT NULL REFERENCES fields ON DELETE CASCADE,
    user_id uuid REFERENCES users ON DELETE SET NULL,
    prediction_id uuid REFERENCES predictions ON DELETE CASCADE,  -- saved before the sample
    place geometry(Point, 4326) NOT NULL,
    top_cm double precision NOT NULL,
    bottom_cm double precision NOT NULL,
    taken_at timestamptz NOT NULL,
    moisture_pct double precision NOT NULL CHECK (moisture_pct BETWEEN 0 AND 100),
    by_weight boolean NOT NULL,
    bulk_density double precision,
    method text NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    CHECK (top_cm < bottom_cm)
);

-- Records ----------------------------------------------------------------------------------
CREATE TABLE usage_counts (
    user_id uuid REFERENCES users ON DELETE CASCADE,
    name text,
    day date,
    count integer NOT NULL,
    PRIMARY KEY (user_id, name, day)
);
CREATE TABLE idempotency_keys (
    user_id uuid REFERENCES users ON DELETE CASCADE,
    key text,
    input_hash text NOT NULL,
    answer jsonb,
    created_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (user_id, key)
);
CREATE TABLE audit_log (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    at timestamptz NOT NULL DEFAULT now(),
    user_id uuid,                              -- no link: the line outlives the account
    action text NOT NULL,
    object_id text,
    detail jsonb NOT NULL,
    request_id text
);
