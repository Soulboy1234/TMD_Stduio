"""Versioned, forward-only database changes."""

from thermodensity.data.types import INDEX_FIELDS, OMNI_PHYSICAL_FIELDS

OMNI_COLUMNS = {
    "bx_gse": "bx_gse_nt",
    "by_gse": "by_gse_nt",
    "bz_gse": "bz_gse_nt",
    "bx_gsm": "bx_gsm_nt",
    "by_gsm": "by_gsm_nt",
    "bz_gsm": "bz_gsm_nt",
    "sw_speed": "sw_speed_kms",
    "vx_gse": "vx_gse_kms",
    "vy_gse": "vy_gse_kms",
    "vz_gse": "vz_gse_kms",
    "proton_density": "proton_density_cm3",
    "proton_temperature": "proton_temperature_k",
    "flow_pressure": "flow_pressure_npa",
    "Dst": "dst_nt",
    "AE": "ae_nt",
    "SYM-H": "sym_h_nt",
    "Kp": "kp",
    "ap": "ap",
    "F10.7": "f107_sfu",
}

_DOWNLOAD_JOBS = """
    CREATE TABLE download_jobs (
        job_id UUID PRIMARY KEY,
        source VARCHAR NOT NULL, product_id VARCHAR NOT NULL,
        cadence_seconds INTEGER NOT NULL CHECK (cadence_seconds > 0),
        requested_start_utc TIMESTAMPTZ NOT NULL, requested_end_utc TIMESTAMPTZ NOT NULL,
        started_at_utc TIMESTAMPTZ NOT NULL, finished_at_utc TIMESTAMPTZ,
        status VARCHAR NOT NULL CHECK (status IN ('running', 'success', 'failed')),
        attempts INTEGER NOT NULL DEFAULT 0, error_message VARCHAR,
        row_count UBIGINT NOT NULL DEFAULT 0,
        CHECK (requested_start_utc < requested_end_utc)
    );
"""

_OBSERVATIONS = """
    CREATE TABLE download_job_files (
        job_id UUID NOT NULL REFERENCES download_jobs(job_id),
        source_file_id VARCHAR NOT NULL REFERENCES raw_files(source_file_id),
        role VARCHAR NOT NULL,
        PRIMARY KEY (job_id, role)
    );
    CREATE TABLE observation_revisions (
        revision_id BIGINT PRIMARY KEY DEFAULT nextval('acquisition_order'),
        source VARCHAR NOT NULL, product_id VARCHAR NOT NULL,
        cadence_seconds INTEGER NOT NULL CHECK (cadence_seconds > 0),
        time_utc TIMESTAMPTZ NOT NULL, parameter VARCHAR NOT NULL,
        value DOUBLE, unit VARCHAR NOT NULL, coordinate_system VARCHAR,
        raw_time VARCHAR, raw_value VARCHAR, raw_unit VARCHAR NOT NULL, conversion VARCHAR NOT NULL,
        quality_flag VARCHAR NOT NULL,
        processing_level VARCHAR NOT NULL, priority INTEGER NOT NULL,
        version_code VARCHAR, source_flag VARCHAR, source_file_id VARCHAR NOT NULL
            REFERENCES raw_files(source_file_id),
        job_id UUID NOT NULL REFERENCES download_jobs(job_id),
        ingested_at_utc TIMESTAMPTZ NOT NULL, last_seen_at_utc TIMESTAMPTZ NOT NULL,
        CHECK (value IS NULL OR isfinite(value))
    );
    CREATE VIEW current_observations AS
        SELECT * EXCLUDE (priority)
        FROM observation_revisions
        QUALIFY row_number() OVER (
            PARTITION BY source, product_id, cadence_seconds, time_utc, parameter
            ORDER BY priority DESC,
                     CASE WHEN source = 'kyoto' THEN try_cast(version_code AS INTEGER) END
                         DESC NULLS LAST,
                     revision_id DESC
        ) = 1;
"""

_PRODUCT_VIEWS = (
    "CREATE VIEW omni_observations AS SELECT "
    + "time_utc, product_id, cadence_seconds, "
    + ", ".join(
        f"max(value) FILTER (WHERE parameter = '{name}') AS {column}"
        for name, column in OMNI_COLUMNS.items()
    )
    + """,
        map(list(parameter), list(quality_flag)) AS quality_by_parameter,
        map(list(parameter), list(source_file_id)) AS source_file_by_parameter,
        max(ingested_at_utc) AS ingested_at_utc
        FROM current_observations WHERE source = 'omni'
        GROUP BY time_utc, product_id, cadence_seconds;
    CREATE VIEW space_weather_indices AS
        SELECT * EXCLUDE (parameter), parameter AS index_name
        FROM current_observations
        WHERE parameter IN ("""
    + ", ".join(f"'{field.name}'" for field in INDEX_FIELDS)
    + """);
    """
)

MIGRATIONS: tuple[str, ...] = (
    """
    CREATE SEQUENCE acquisition_order;
    CREATE TABLE raw_files (
        source_file_id VARCHAR PRIMARY KEY,
        sha256 VARCHAR NOT NULL, byte_count UBIGINT NOT NULL,
        source_url VARCHAR NOT NULL, relative_path VARCHAR NOT NULL,
        media_type VARCHAR, etag VARCHAR, last_modified VARCHAR,
        downloaded_at_utc TIMESTAMPTZ NOT NULL
    );
    """
    + _DOWNLOAD_JOBS
    + _OBSERVATIONS
    + """
    CREATE TABLE coverage_checks (
        check_id UUID PRIMARY KEY, source VARCHAR NOT NULL, product_id VARCHAR NOT NULL,
        cadence_seconds INTEGER NOT NULL, parameter VARCHAR NOT NULL,
        start_utc TIMESTAMPTZ NOT NULL, end_utc TIMESTAMPTZ NOT NULL,
        checked_at_utc TIMESTAMPTZ NOT NULL, CHECK (start_utc < end_utc)
    );
    CREATE TABLE dataset_coverage (
        check_id UUID NOT NULL REFERENCES coverage_checks(check_id),
        start_utc TIMESTAMPTZ NOT NULL, end_utc TIMESTAMPTZ NOT NULL,
        state VARCHAR NOT NULL, last_success_at_utc TIMESTAMPTZ,
        PRIMARY KEY (check_id, start_utc), CHECK (start_utc < end_utc)
    );
    CREATE TABLE model_runs (
        run_id UUID PRIMARY KEY, model_id VARCHAR NOT NULL, model_version VARCHAR NOT NULL,
        time_utc TIMESTAMPTZ NOT NULL, altitude_km DOUBLE NOT NULL,
        grid_resolution_deg DOUBLE NOT NULL, input_hash VARCHAR,
        output_path VARCHAR, runtime_seconds DOUBLE, status VARCHAR NOT NULL
    );
    CREATE TABLE model_run_inputs (
        run_id UUID NOT NULL REFERENCES model_runs(run_id),
        parameter VARCHAR NOT NULL, time_utc TIMESTAMPTZ NOT NULL, value DOUBLE,
        unit VARCHAR NOT NULL, source VARCHAR NOT NULL, product_id VARCHAR NOT NULL,
        version_code VARCHAR, quality_flag VARCHAR NOT NULL, processing_level VARCHAR NOT NULL,
        PRIMARY KEY (run_id, parameter, time_utc, source, product_id)
    );
    CREATE TABLE app_settings (
        key VARCHAR PRIMARY KEY, value JSON NOT NULL, updated_at_utc TIMESTAMPTZ NOT NULL
    );
    """
    + _PRODUCT_VIEWS,
    """
    CREATE TEMP TABLE phase2_input_backup AS SELECT * FROM model_run_inputs;
    DROP TABLE model_run_inputs;
    ALTER TABLE model_runs ALTER COLUMN grid_resolution_deg DROP NOT NULL;
    CREATE TABLE model_run_inputs (
        run_id UUID NOT NULL REFERENCES model_runs(run_id),
        parameter VARCHAR NOT NULL, time_utc TIMESTAMPTZ NOT NULL, value DOUBLE,
        unit VARCHAR NOT NULL, source VARCHAR NOT NULL, product_id VARCHAR NOT NULL,
        version_code VARCHAR, quality_flag VARCHAR NOT NULL, processing_level VARCHAR NOT NULL,
        PRIMARY KEY (run_id, parameter, time_utc, source, product_id)
    );
    INSERT INTO model_run_inputs SELECT * FROM phase2_input_backup;
    DROP TABLE phase2_input_backup;
    ALTER TABLE model_runs ADD COLUMN model_name VARCHAR;
    ALTER TABLE model_runs ADD COLUMN package_version VARCHAR;
    ALTER TABLE model_runs ADD COLUMN git_commit VARCHAR;
    ALTER TABLE model_runs ADD COLUMN driver_mode VARCHAR;
    ALTER TABLE model_runs ADD COLUMN provider_id VARCHAR;
    ALTER TABLE model_runs ADD COLUMN provenance_status VARCHAR;
    ALTER TABLE model_runs ADD COLUMN started_at_utc TIMESTAMPTZ;
    ALTER TABLE model_runs ADD COLUMN request JSON;
    ALTER TABLE model_runs ADD COLUMN calculation_metadata JSON;
    ALTER TABLE model_runs ADD COLUMN result_hash VARCHAR;
    ALTER TABLE model_runs ADD COLUMN error_message VARCHAR;
    ALTER TABLE model_run_inputs ADD COLUMN actual_driver_values JSON;
    ALTER TABLE model_run_inputs ADD COLUMN driver_time_tags JSON;
    ALTER TABLE model_run_inputs ADD COLUMN source_records JSON;
    ALTER TABLE model_run_inputs ADD COLUMN method VARCHAR;
    """,
    """
    ALTER TABLE model_runs ADD COLUMN task_id UUID;
    ALTER TABLE model_runs ADD COLUMN cache_key VARCHAR;
    ALTER TABLE model_runs ADD COLUMN cached_from_run_id UUID;
    ALTER TABLE model_runs ADD COLUMN output_sha256 VARCHAR;
    CREATE TABLE model_run_artifacts (
        run_id UUID NOT NULL REFERENCES model_runs(run_id),
        path VARCHAR NOT NULL,
        format VARCHAR NOT NULL,
        sha256 VARCHAR NOT NULL,
        PRIMARY KEY (run_id, path)
    );
    """,
    """
    CREATE TEMP TABLE saved_jobs AS SELECT * FROM download_jobs;
    CREATE TEMP TABLE saved_job_files AS SELECT * FROM download_job_files;
    CREATE TEMP TABLE saved_revisions AS SELECT * FROM observation_revisions;
    DROP VIEW omni_observations;
    DROP VIEW space_weather_indices;
    DROP VIEW current_observations;
    DROP TABLE observation_revisions;
    DROP TABLE download_job_files;
    DROP TABLE download_jobs;
    """
    + _DOWNLOAD_JOBS.replace(
        "'success', 'failed'", "'success', 'failed', 'cancelled', 'interrupted'"
    )
    + _OBSERVATIONS
    + _PRODUCT_VIEWS
    + """
    INSERT INTO download_jobs SELECT * FROM saved_jobs;
    INSERT INTO download_job_files SELECT * FROM saved_job_files;
    INSERT INTO observation_revisions SELECT * FROM saved_revisions;
    DROP TABLE saved_jobs;
    DROP TABLE saved_job_files;
    DROP TABLE saved_revisions;
    """,
    """
    ALTER TABLE model_runs ADD COLUMN output_availability VARCHAR DEFAULT 'available';
    ALTER TABLE model_runs ADD COLUMN output_missing_at_utc TIMESTAMPTZ;
    ALTER TABLE model_runs ADD COLUMN output_missing_reason VARCHAR;
    UPDATE model_runs SET output_availability = 'not_applicable'
    WHERE output_path IS NULL;
    """,
)

MIGRATIONS += (
    """
    CREATE TABLE orbit_runs (
        run_id UUID PRIMARY KEY,
        name VARCHAR NOT NULL,
        status VARCHAR NOT NULL,
        created_at TIMESTAMPTZ NOT NULL,
        epoch TIMESTAMPTZ NOT NULL,
        actual_end TIMESTAMPTZ NOT NULL,
        manifest JSON NOT NULL
    );
""",
)

MIGRATIONS += (
    """
    CREATE TABLE result_trash (
        kind VARCHAR NOT NULL CHECK(kind IN ('model','orbit')),
        run_id UUID NOT NULL,
        deleted_at TIMESTAMPTZ NOT NULL,
        PRIMARY KEY(kind, run_id)
    );
""",
)

assert {field.name for field in OMNI_PHYSICAL_FIELDS} <= OMNI_COLUMNS.keys()

MIGRATIONS += (
    """
    CREATE TABLE result_purges (
        kind VARCHAR NOT NULL CHECK(kind IN ('model','orbit')),
        run_id UUID NOT NULL,
        purged_at TIMESTAMPTZ NOT NULL,
        PRIMARY KEY(kind, run_id)
    );
    """,
)


MIGRATIONS += (
    """
    CREATE TABLE orbit_run_creations (
        run_id UUID PRIMARY KEY,
        created_at TIMESTAMPTZ NOT NULL
    );
    INSERT INTO orbit_run_creations SELECT run_id, created_at FROM orbit_runs;
    """,
)

MIGRATIONS += (
    """
    CREATE TABLE density_results (
        run_id UUID PRIMARY KEY,
        group_id VARCHAR NOT NULL,
        kind VARCHAR NOT NULL CHECK(kind IN ('grid','series','section')),
        created_at TIMESTAMPTZ NOT NULL,
        ordinal INTEGER NOT NULL,
        section_info JSON,
        outputs BLOB
    );
    INSERT INTO density_results
    SELECT run_id, 'grid-' || replace(coalesce(task_id, run_id)::VARCHAR, '-', ''), 'grid',
           max(started_at_utc) OVER (PARTITION BY coalesce(task_id, run_id)),
           row_number() OVER (PARTITION BY coalesce(task_id, run_id)
                              ORDER BY started_at_utc, run_id), NULL, NULL
    FROM model_runs
    WHERE grid_resolution_deg IS NOT NULL AND status IN ('success','cache_hit')
      AND output_path IS NOT NULL AND started_at_utc IS NOT NULL
      AND NOT EXISTS (SELECT 1 FROM result_purges p
                      WHERE p.kind='model' AND p.run_id=model_runs.run_id);
    """,
)
