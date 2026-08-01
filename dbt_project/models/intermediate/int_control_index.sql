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
-- So each control draws a treated unit's index_rel_position (a seeded draw with
-- replacement from the empirical distribution) and takes the event at that same
-- relative position in their own history. Every control gets a valid index date
-- that falls on one of their own events, so nobody is indexed at a moment they
-- were not actually present.
--
-- The draw is a hash of user_id, not random(): it is reproducible across runs
-- and independent of row order, which random() is not.

with controls as (

    select
        t.user_id,
        t.lifetime_n_events
    from {{ ref('stg_user_timeline') }} t
    left join {{ ref('int_treated_index') }} ti using (user_id)
    where ti.user_id is null

),

treated_numbered as (

    select
        row_number() over (order by user_id) - 1 as tnum,
        index_rel_position
    from {{ ref('int_treated_index') }}

),

n_treated as (select count(*) as n from treated_numbered),

draw as (

    select
        c.user_id,
        c.lifetime_n_events,
        (hash(c.user_id::varchar || '|{{ var("seed") }}')
            % (select n from n_treated))::bigint as tnum
    from controls c

),

positioned as (

    select
        d.user_id,
        d.lifetime_n_events,
        tn.index_rel_position,
        -- Clamp into [2, n_events] so the index lands on a real event AND
        -- leaves at least one event before it.
        --
        -- The lower bound is 2, not 1, on purpose. A naive greatest(1, ...)
        -- puts low-activity controls at their very first event, which leaves no
        -- pre-index history and gets them dropped by the eligibility filter.
        -- Measured: that hit 5.61% of controls but only 1.47% of treated, and
        -- the dropped controls were markedly less active (median 33 lifetime
        -- events vs 49 kept). So OUR assignment rule -- not user behaviour --
        -- was preferentially removing low-activity controls, shrinking the very
        -- treated-vs-control activity gap the study exists to measure.
        --
        -- least(2, n_events) keeps the bound valid for single-event users, who
        -- have no usable index date either way and are dropped in both arms.
        greatest(
            least(2, d.lifetime_n_events),
            least(
                d.lifetime_n_events,
                cast(ceil(tn.index_rel_position * d.lifetime_n_events) as bigint)
            )
        ) as index_seq
    from draw d
    join treated_numbered tn using (tnum)

)

select
    p.user_id,
    false                   as is_treated,
    e.event_ts              as index_ts,
    p.index_seq,
    p.lifetime_n_events,
    p.index_rel_position
from positioned p
join {{ ref('stg_events') }} e
  on  e.user_id   = p.user_id
  and e.event_seq = p.index_seq
