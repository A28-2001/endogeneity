-- Lifetime per-user totals. These are NOT covariates -- they span the whole
-- history, including everything after the index date. They are used only for
-- denominators, sampling, and diagnostics. Anything fed to the propensity model
-- comes from int_pre_index_covariates, which is windowed strictly pre-index.

select
    user_id,
    lifetime_n_events,
    lifetime_distinct_items,
    lifetime_active_days,
    lifetime_n_sessions,
    lifetime_mean_session_min,
    lifetime_total_session_min,
    lifetime_span_days,
    first_event_ts,
    last_event_ts
from {{ source('intermediate', 'user_timeline') }}
