-- What a product team ACTUALLY computes, immortal time bias and all.
--
-- Spec 8.1 names this the error that "gets everything wrong if mishandled":
--
--     If treated users are defined as anyone who ever adopted, and the outcome
--     is measured from account creation, then treated users had to survive long
--     enough to adopt. That alone guarantees better retention before any causal
--     effect exists.
--
-- This model reproduces that mistake deliberately, so its size can be MEASURED
-- on real data rather than asserted in a limitations section:
--
--     treated  = ever rated a Documentary, at ANY point in their history
--     outcome  = ratings in the 90 days after their FIRST EVENT (account
--                creation), not after adoption
--
-- A user who joins, rates for two years, and only then watches a documentary is
-- counted as "treated" from day one here. Their first 90 days are credited to a
-- treatment that had not happened yet.
--
-- Compared against analysis_users (which measures from the index date), the gap
-- between the two is what index-date discipline alone buys you, before any
-- matching. NOT a pre-registered estimand -- descriptive, logged in
-- PREREGISTRATION section 14.
--
-- The study period is applied to the FIRST EVENT here rather than the index
-- date, so the population is genuinely different from analysis_users. That
-- difference is the point, and is reported alongside.

{% set post_ms = var('post_days') * 86400000 %}

with first_event as (

    select user_id, min(event_ts) as first_ts
    from {{ ref('stg_events') }}
    group by 1

),

ever_treated as (

    select distinct e.user_id
    from {{ ref('stg_events') }} e
    join {{ ref('stg_movies') }} m using (item_id)
    where m.is_treatment_item

),

bounds as (select max(event_ts) as global_max_ts from {{ ref('stg_events') }}),

population as (

    select
        f.user_id,
        f.first_ts,
        t.user_id is not null as ever_treated
    from first_event f
    left join ever_treated t using (user_id)
    cross join bounds b
    where f.first_ts >= epoch_ms(timestamp '{{ var("index_min_date") }}')
      and f.first_ts + {{ post_ms }} <= b.global_max_ts

),

outcome as (

    select
        p.user_id,
        count(*) as crude_outcome_count
    from population p
    join {{ ref('stg_events') }} e
      on  e.user_id  = p.user_id
      and e.event_ts >  p.first_ts
      and e.event_ts <= p.first_ts + {{ post_ms }}
    group by 1

)

select
    p.user_id,
    p.ever_treated,
    p.first_ts,
    coalesce(o.crude_outcome_count, 0) as crude_outcome_count
from population p
left join outcome o using (user_id)
