-- Control users and their PSEUDO index date.
--
-- Controls never adopt, so they have no natural index date -- but without one
-- there is no pre-period to measure covariates in and no post-period to measure
-- the outcome in, and the arms are not comparable.
--
-- Spec 7.2 says the control index date is "derived from the matched treated
-- unit's relative timing". Relative, not calendar, and for this dataset that
-- distinction decides the design: MovieLens users are active on a median of ONE
-- day spread over a 28-year span, so assigning a control a treated user's
-- CALENDAR index date would land outside their active window almost every time
-- and throw away nearly the whole control pool.
--
-- THE DRAW IS STRATIFIED BY ACTIVITY. An earlier version drew a treated
-- index_rel_position uniformly at random, which was measurably wrong: adoption
-- timing depends strongly on how much a user rates. Measured on the treated arm
-- (corr(lifetime_n_events, index_rel_position) = -0.31):
--
--     activity quintile 1 (20-68 ratings)      mean rel position 0.506
--     activity quintile 3 (126-215)            mean rel position 0.391
--     activity quintile 5 (397-33,332)         mean rel position 0.185
--
-- Heavy raters hit a 353-movie genre early in their own history; light raters
-- hit it late, if at all. An unconditional draw gave every control ~0.37
-- regardless of activity, which indexed low-activity controls too EARLY (too
-- little pre-index history) and high-activity controls too LATE (too much) --
-- distorting pre_event_count, the primary confounder and the main propensity
-- model input, in OPPOSITE directions at the two ends of the range. That is
-- worse than a uniform bias because it does not show up as a simple mean shift.
--
-- So each control now draws only from treated users in its own activity
-- stratum. Where a stratum contains no treated users at all -- possible for a
-- rare genre -- it falls back to a global draw, flagged by drew_within_stratum
-- so the fallback rate stays measurable rather than silent.
--
-- Draws are hashes of user_id, not random(): reproducible across runs and
-- independent of row order. The stratified and global draws use different salts
-- so they are not correlated with each other or with the sampling draw.

with strata as (

    select
        s.user_id,
        s.lifetime_n_events,
        s.activity_stratum,
        ti.user_id is not null as is_treated,
        ti.index_rel_position
    from {{ ref('int_user_activity_strata') }} s
    left join {{ ref('int_treated_index') }} ti using (user_id)

),

treated_pool as (

    select
        activity_stratum,
        index_rel_position,
        row_number() over (partition by activity_stratum order by user_id) - 1 as tnum
    from strata
    where is_treated

),

stratum_n as (
    select activity_stratum, count(*) as n from treated_pool group by 1
),

global_pool as (

    select
        index_rel_position,
        row_number() over (order by user_id) - 1 as gnum
    from strata
    where is_treated

),

global_n as (select count(*) as n from global_pool),

control_draw as (

    select
        s.user_id,
        s.lifetime_n_events,
        s.activity_stratum,
        coalesce(sn.n, 0) as n_in_stratum
    from strata s
    left join stratum_n sn using (activity_stratum)
    where not s.is_treated

),

drawn_stratified as (

    select
        d.user_id,
        d.lifetime_n_events,
        d.activity_stratum,
        tp.index_rel_position,
        true as drew_within_stratum
    from control_draw d
    join treated_pool tp
      on  tp.activity_stratum = d.activity_stratum
      and tp.tnum = (hash(d.user_id::varchar || '|stratum|{{ var("seed") }}')
                     % d.n_in_stratum)::bigint
    where d.n_in_stratum > 0 and {{ var('control_index_stratified') }}

),

drawn_fallback as (

    select
        d.user_id,
        d.lifetime_n_events,
        d.activity_stratum,
        gp.index_rel_position,
        false as drew_within_stratum
    from control_draw d
    cross join global_n g
    join global_pool gp
      on gp.gnum = (hash(d.user_id::varchar || '|global|{{ var("seed") }}')
                    % g.n)::bigint
    where d.n_in_stratum = 0 or not {{ var('control_index_stratified') }}

),

assigned as (

    select * from drawn_stratified
    union all
    select * from drawn_fallback

),

positioned as (

    select
        user_id,
        lifetime_n_events,
        activity_stratum,
        index_rel_position,
        drew_within_stratum,
        -- Clamp into [2, n_events]: the index must land on a real event AND
        -- leave at least one event before it. The lower bound is 2, not 1,
        -- because greatest(1, ...) put low-activity controls at their very
        -- first event, leaving no pre-index history so the eligibility filter
        -- dropped them -- 5.61% of controls vs 1.47% of treated, and the
        -- dropped controls were less active (median 33 lifetime events vs 49
        -- kept). Our assignment rule, not user behaviour, was preferentially
        -- removing low-activity controls.
        greatest(
            least(2, lifetime_n_events),
            least(
                lifetime_n_events,
                cast(ceil(index_rel_position * lifetime_n_events) as bigint)
            )
        ) as index_seq
    from assigned

)

select
    p.user_id,
    false                   as is_treated,
    e.event_ts              as index_ts,
    p.index_seq,
    p.lifetime_n_events,
    p.index_rel_position,
    p.activity_stratum,
    p.drew_within_stratum
from positioned p
join {{ ref('stg_events') }} e
  on  e.user_id   = p.user_id
  and e.event_seq = p.index_seq
