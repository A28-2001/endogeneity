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

select
    b.*,
    s.activity_stratum
from both_arms b
join {{ ref('int_user_activity_strata') }} s using (user_id)
