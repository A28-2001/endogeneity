-- Treated users and their index date.
--
-- Treatment = the user's FIRST rating of a movie tagged with the study genre.
-- index_rel_position is where that fell through their own history (0, 1]; it is
-- the empirical distribution that control index dates are drawn from, so that
-- controls get a comparable exposure position rather than an arbitrary date.

with treatment_events as (

    select
        e.user_id,
        e.event_ts,
        e.event_seq
    from {{ ref('stg_events') }} e
    join {{ ref('stg_movies') }} m using (item_id)
    where m.is_treatment_item

),

first_treatment as (

    select
        user_id,
        min(event_ts)  as index_ts,
        min(event_seq) as index_seq
    from treatment_events
    group by 1

)

select
    ft.user_id,
    true                                                    as is_treated,
    ft.index_ts,
    ft.index_seq,
    t.lifetime_n_events,
    ft.index_seq::double / t.lifetime_n_events              as index_rel_position
from first_treatment ft
join {{ ref('stg_user_timeline') }} t using (user_id)
