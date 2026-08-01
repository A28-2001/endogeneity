-- The treatment definition must mean what it says: a treated user's index date
-- is their FIRST rating of a movie in the study genre -- no earlier one exists.
--
-- Catches a whole class of join bugs (duplicated movie rows inflating the
-- match, a genre filter applied after the min() instead of before) that would
-- otherwise shift index dates later and quietly corrupt every window.

with earliest_genre_rating as (

    select
        e.user_id,
        min(e.event_ts) as true_first_genre_ts
    from {{ ref('stg_events') }} e
    join {{ ref('stg_movies') }} m using (item_id)
    where m.is_treatment_item
    group by 1

)

select
    t.user_id,
    t.index_ts,
    g.true_first_genre_ts
from {{ ref('int_treated_index') }} t
join earliest_genre_rating g using (user_id)
where t.index_ts != g.true_first_genre_ts
