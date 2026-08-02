-- Both arms, one index date each. The single spine every window is measured
-- from. Exactly one row per user.
--
-- activity_stratum is carried through for diagnostics: it is what the control
-- index draw is stratified on, so being able to check balance WITHIN stratum is
-- how you verify that stratification actually worked.

with both_arms as (

    select user_id, is_treated, index_ts, index_seq, lifetime_n_events, index_rel_position
    from {{ ref('int_treated_index') }}

    union all

    select user_id, is_treated, index_ts, index_seq, lifetime_n_events, index_rel_position
    from {{ ref('int_control_index') }}

)

{# Computed in Jinja, not SQL: rendering `-180 * 86400000` as two int literals
   overflows INT32 in DuckDB. Evaluating here emits a single int64 literal. #}
{% set shift_ms = var('index_shift_days') * 86400000 %}

-- index_shift_days implements the placebo test (spec 8.7). At 0 this is the
-- real design. At a negative value every index date moves BACKWARDS, so the
-- outcome window lands entirely before any real adoption could have occurred
-- and the estimated effect must come out near zero. If it does not, something
-- in the pipeline is manufacturing an effect and no real result can be trusted.
select
    b.user_id,
    b.is_treated,
    b.index_ts + ({{ shift_ms }}) as index_ts,
    b.index_seq,
    b.lifetime_n_events,
    b.index_rel_position,
    s.activity_stratum
from both_arms b
join {{ ref('int_user_activity_strata') }} s using (user_id)
