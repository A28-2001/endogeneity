-- THE analysis table. One row per user: treatment flag, index date,
-- strictly-pre-index covariates, post-index outcome.
--
-- Everything downstream -- the naive estimate, propensity matching, DiD --
-- reads this and only this.
--
-- Sampling (Phase 0 decision 4.3, configs/sampling.yaml): capped at max_users
-- with a fixed seed. Applied AFTER eligibility filtering, never before --
-- sampling first would silently shrink the treated arm. Both arms are sampled
-- at the same rate so the adoption rate is preserved. The draw is a hash of
-- user_id rather than random(), so it is reproducible and order-independent.

with eligible as (

    select * from {{ ref('int_analysis_candidates') }}
    where is_eligible

),

keep_fraction as (

    select least(1.0, {{ var('max_users') }}::double / nullif(count(*), 0)) as keep
    from eligible

)

select
    e.user_id,
    e.is_treated,
    e.index_ts,
    e.index_seq,
    e.index_rel_position,

    -- pre-treatment covariates (all strictly before index_ts)
    e.pre_event_count,
    e.pre_distinct_genres,
    e.pre_days_active,
    e.pre_n_sessions,
    e.pre_mean_session_min,
    e.tenure_at_index_days,
    e.diag_events_before_cov_window,
    e.index_calendar_year,

    -- outcome
    e.post_outcome_count,
    e.post_returned,
    e.post_days_active,

    -- window boundaries, retained so the leakage invariants stay testable
    -- downstream and in the Python layer
    e.pre_window_max_ts,
    e.post_window_min_ts,

    -- lifetime totals: diagnostics only, NEVER covariates
    e.lifetime_n_events
from eligible e
cross join keep_fraction k
where (hash(e.user_id::varchar || '|sample|{{ var("seed") }}') % 1000000)
      < k.keep * 1000000
