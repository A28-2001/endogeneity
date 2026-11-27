-- Event-study panel: activity per 30-day period relative to each user's index.
--
-- Periods run k = -4 .. +2. k = -1 is the period immediately BEFORE the index
-- and serves as the reference; k = 0 CONTAINS the index date and is therefore
-- already post-treatment. So the design carries four pre-treatment periods
-- (-4, -3, -2, -1), satisfying spec 8.6's minimum, and three post periods
-- covering the same 90 days as the primary outcome window.
--
-- Counts are of ALL events, so a period with no activity is a legitimate zero
-- rather than a missing row. Dropping those users would condition on activity,
-- which is exactly the selection the study exists to avoid.
--
-- `window_fully_observable` marks users whose entire -4..+2 span sits inside the
-- observation period. Without it, a user whose panel runs off the end of the
-- data would look like they stopped rating when in fact we stopped watching, and
-- right-censoring would be indistinguishable from churn.

{% set period_ms = 30 * 86400000 %}

with bounds as (
    select min(event_ts) as global_min_ts, max(event_ts) as global_max_ts
    from {{ ref('stg_events') }}
),

periods as (select unnest(range(-4, 3)) as k),

grid as (
    select
        a.user_id,
        a.is_treated,
        a.index_ts,
        p.k,
        a.index_ts + (p.k::bigint * {{ period_ms }})       as period_start_ts,
        a.index_ts + ((p.k + 1)::bigint * {{ period_ms }}) as period_end_ts
    from {{ ref('analysis_users') }} a
    cross join periods p
),

counts as (
    select
        g.user_id,
        g.k,
        count(e.user_id) as n_events
    from grid g
    left join {{ ref('stg_events') }} e
      on  e.user_id  = g.user_id
      and e.event_ts >= g.period_start_ts
      and e.event_ts <  g.period_end_ts
    group by 1, 2
)

select
    g.user_id,
    g.is_treated,
    g.k,
    g.index_ts,
    coalesce(c.n_events, 0) as n_events,
    -- epoch_ms() gives a plain UTC timestamp. to_timestamp() gave a time-zone-aware
    -- one, so the year came from the MACHINE's zone: an index in the first hours
    -- of 1 January UTC landed in the previous year on a US laptop, and the table
    -- changed when the laptop changed zones (found 2026-11-26).
    extract(year from epoch_ms(g.index_ts))::int as index_calendar_year,
    (   g.index_ts - (4::bigint * {{ period_ms }}) >= b.global_min_ts
    and g.index_ts + (3::bigint * {{ period_ms }}) <= b.global_max_ts
    ) as window_fully_observable
from grid g
left join counts c on c.user_id = g.user_id and c.k = g.k
cross join bounds b
