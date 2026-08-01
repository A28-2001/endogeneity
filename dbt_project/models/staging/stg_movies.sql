-- item_id -> genre list, plus the treatment flag for the genre under study.
-- The genre is a var, so switching it re-runs this small model and everything
-- downstream, but never the 32M-row sessionization.

select
    item_id,
    genres,
    list_contains(genres, '{{ var("genre") }}') as is_treatment_item
from {{ source('intermediate', 'movies') }}
