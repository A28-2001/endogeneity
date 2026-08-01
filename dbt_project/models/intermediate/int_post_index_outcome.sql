-- The outcome, measured STRICTLY AFTER the index date.
--
-- Primary outcome is the COUNT of ratings in the post window, not a binary
-- "did they return". Phase 0 found the binary version saturated at 98.4% and
-- flat across 30/90/180/365-day horizons -- MovieLens users rate in bursts, so
-- the index date usually sits mid-session and "did they rate again" is almost
-- always yes. A binary outcome at 98% has no variance to explain. The count
-- version is healthy: p25 24, median 68, p90 341.
--
-- Both are emitted; the binary one is retained only as a secondary/diagnostic.
--
-- post_window_min_ts makes the "no outcome at or before the index" invariant
-- testable. See tests/assert_no_outcome_at_or_before_index.sql

{% set post_ms = var('post_days') * 86400000 %}

with post_events as (

    select
        i.user_id,
        e.event_ts,
        e.item_id,
        e.day_idx,
        e.is_outcome
    from {{ ref('int_user_index') }} i
    join {{ ref('stg_events') }} e
      on  e.user_id  = i.user_id
      and e.event_ts >  i.index_ts                  -- STRICTLY after
      and e.event_ts <= i.index_ts + {{ post_ms }}  -- within the outcome window

),

agg as (

    select
        user_id,
        count(*) filter (where is_outcome)  as post_outcome_count,
        count(distinct day_idx)             as post_days_active,
        count(distinct item_id)             as post_distinct_items,
        min(event_ts)                       as post_window_min_ts,
        max(event_ts)                       as post_window_max_ts
    from post_events
    group by 1

)

select
    i.user_id,
    coalesce(a.post_outcome_count, 0)                as post_outcome_count,
    coalesce(a.post_days_active, 0)                  as post_days_active,
    coalesce(a.post_distinct_items, 0)               as post_distinct_items,
    coalesce(a.post_outcome_count, 0) > 0            as post_returned,
    a.post_window_min_ts,
    a.post_window_max_ts
from {{ ref('int_user_index') }} i
left join agg a using (user_id)
