-- Every user, with eligibility flags but NOT filtered.
--
-- Keeping the excluded rows means the eligibility funnel stays queryable: how
-- many units each rule removed, and whether it removed them differentially by
-- arm. A rule that drops 5% of controls and 40% of treated is a selection
-- problem, and you can only see that if the dropped rows still exist somewhere.

{% set pre_ms  = var('pre_days')  * 86400000 %}
{% set post_ms = var('post_days') * 86400000 %}

with bounds as (

    select
        min(event_ts) as global_min_ts,
        max(event_ts) as global_max_ts
    from {{ ref('stg_events') }}

),

joined as (

    select
        i.user_id,
        i.is_treated,
        i.index_ts,
        i.index_seq,
        i.index_rel_position,
        i.lifetime_n_events,
        c.pre_event_count,
        c.pre_distinct_items,
        c.pre_distinct_genres,
        c.pre_days_active,
        c.pre_n_sessions,
        c.pre_mean_session_min,
        c.tenure_at_index_days,
        c.diag_events_before_cov_window,
        c.index_calendar_year,
        c.pre_window_min_ts,
        c.pre_window_max_ts,
        o.post_outcome_count,
        o.post_days_active,
        o.post_distinct_items,
        o.post_returned,
        o.post_window_min_ts,
        o.post_window_max_ts,
        b.global_min_ts,
        b.global_max_ts
    from {{ ref('int_user_index') }} i
    join {{ ref('int_pre_index_covariates') }} c using (user_id)
    join {{ ref('int_post_index_outcome') }}   o using (user_id)
    cross join bounds b

)

select
    *,
    -- the full covariate window must be inside the observation period
    (index_ts - {{ pre_ms }})  >= global_min_ts        as has_full_pre_window,
    -- the full outcome window must be inside it too, else churn and
    -- right-censoring are indistinguishable
    (index_ts + {{ post_ms }}) <= global_max_ts        as has_full_post_window,
    -- a unit with no pre-index history has no covariates to match on
    pre_event_count >= {{ var('min_pre_events') }}     as has_pre_history,
    -- study period: index date must fall in the retained decade. A restriction
    -- on the index date only -- history before it is kept in full -- so it is a
    -- pre-treatment condition, not selection on anything post-treatment.
    index_ts >= epoch_ms(timestamp '{{ var("index_min_date") }}')
                                                       as in_study_period,
    (
            (index_ts - {{ pre_ms }})  >= global_min_ts
        and (index_ts + {{ post_ms }}) <= global_max_ts
        and pre_event_count >= {{ var('min_pre_events') }}
        and index_ts >= epoch_ms(timestamp '{{ var("index_min_date") }}')
    )                                                  as is_eligible
from joined
