-- Pre-treatment covariates. The single highest-risk model in the project.
--
-- Every column here must be computable from information available STRICTLY
-- BEFORE the user's index date. Anything that leaks post-index information
-- invalidates the entire study, silently and with a good-looking love plot.
--
-- Two deliberate choices:
--
-- 1. The window is `event_ts < index_ts`, on TIMESTAMP, not `event_seq <
--    index_seq`. MovieLens users submit whole batches of ratings sharing one
--    timestamp; within such a batch the true order is unknown, so treating
--    earlier-in-sequence rows as "before" would be assuming a fact we do not
--    have. Strict timestamp comparison drops the whole simultaneous batch. That
--    is conservative and costs sample size -- reported in the marts model as
--    users with zero pre-index history -- but it cannot leak.
--
-- 2. pre_distinct_genres replaces the spec's "distinct items". For MovieLens a
--    user rates each movie at most once, so distinct items is IDENTICAL to
--    event count (verified in Phase 0: both median 35, mean 55.96) and would
--    enter the propensity model as a perfectly collinear duplicate.
--
-- pre_window_min_ts / pre_window_max_ts exist so the leakage invariant is
-- testable in SQL rather than trusted. See tests/assert_no_covariate_uses_post_index_data.sql

{% set pre_ms = var('pre_days') * 86400000 %}

with pre_events as (

    select
        i.user_id,
        e.event_ts,
        e.item_id,
        e.day_idx,
        e.session_idx,
        e.is_covariate
    from {{ ref('int_user_index') }} i
    join {{ ref('stg_events') }} e
      on  e.user_id  = i.user_id
      and e.event_ts <  i.index_ts                 -- STRICTLY before
      and e.event_ts >= i.index_ts - {{ pre_ms }}  -- within the covariate window

),

pre_sessions as (

    select
        user_id,
        session_idx,
        max(event_ts) - min(event_ts) as session_ms
    from pre_events
    group by 1, 2

),

session_agg as (

    select
        user_id,
        count(*)                                  as pre_n_sessions,
        avg(session_ms) / 60000.0                 as pre_mean_session_min
    from pre_sessions
    group by 1

),

genre_agg as (

    select
        p.user_id,
        count(distinct g.genre) as pre_distinct_genres
    from pre_events p
    join {{ ref('stg_movies') }} m using (item_id)
    cross join unnest(m.genres) as g(genre)
    group by 1

),

prior_window as (

    select
        i.user_id,
        count(*) as prior_events
    from {{ ref('int_user_index') }} i
    join {{ ref('stg_events') }} e
      on  e.user_id  = i.user_id
      and e.event_ts <  i.index_ts - {{ pre_ms }}
    group by 1

),

event_agg as (

    select
        user_id,
        count(*) filter (where is_covariate)      as pre_event_count,
        count(distinct item_id)                   as pre_distinct_items,
        count(distinct day_idx)                   as pre_days_active,
        min(event_ts)                             as pre_window_min_ts,
        max(event_ts)                             as pre_window_max_ts
    from pre_events
    group by 1

)

select
    i.user_id,
    coalesce(e.pre_event_count, 0)                as pre_event_count,
    coalesce(e.pre_distinct_items, 0)             as pre_distinct_items,
    coalesce(g.pre_distinct_genres, 0)            as pre_distinct_genres,
    coalesce(e.pre_days_active, 0)                as pre_days_active,
    coalesce(s.pre_n_sessions, 0)                 as pre_n_sessions,
    coalesce(s.pre_mean_session_min, 0.0)         as pre_mean_session_min,

    -- Tenure at the index date: days between the user's first-ever event and
    -- their index date. Strictly pre-index (it ENDS at the index date), so it is
    -- a legitimate covariate, and it was badly imbalanced when omitted -- mean
    -- 67.4 days for treated vs 22.5 for control. It also carries the signal the
    -- fixed pre_days window discards: a user whose history predates the
    -- covariate window looks identical on the windowed covariates to a brand new
    -- user, and 12.4% of treated vs 4.9% of controls are in that position.
    (i.index_ts - t.first_event_ts) / 86400000.0  as tenure_at_index_days,

    -- Calendar year of the index date. Adoption varied enormously across the
    -- full span (19.5% in 1996, 54.4% in 2005), so era predicts treatment; it
    -- plausibly predicts the outcome too, since platform activity and catalogue
    -- size changed. The study period restriction removes most of this, but
    -- residual variation remains within the retained decade (31-38%).
    -- epoch_ms() gives a plain UTC timestamp. to_timestamp() gave a time-zone-aware
    -- one, so the year came from the MACHINE's zone: an index in the first hours
    -- of 1 January UTC landed in the previous year on a US laptop, and the table
    -- changed when the laptop changed zones (found 2026-11-26).
    extract(year from epoch_ms(i.index_ts))::int as index_calendar_year,

    -- NEGATIVE CONTROL COVARIATE. Activity strictly BEFORE the covariate window
    -- opens, i.e. more than pre_days before the index date. Entirely
    -- pre-treatment, and deliberately NOT in configs/covariates.yaml, so it is
    -- never matched on.
    --
    -- That makes it a test the balance table cannot pass by construction: after
    -- matching, if the arms are genuinely comparable this should be balanced
    -- too. If it is not, the covariate set has missed part of the confounding
    -- and the balance table is reassuring about the wrong thing.
    coalesce(pw.prior_events, 0)                  as diag_events_before_cov_window,

    e.pre_window_min_ts,
    e.pre_window_max_ts
from {{ ref('int_user_index') }} i
join {{ ref('stg_user_timeline') }} t using (user_id)
left join event_agg   e using (user_id)
left join session_agg s using (user_id)
left join genre_agg   g using (user_id)
left join prior_window pw using (user_id)
