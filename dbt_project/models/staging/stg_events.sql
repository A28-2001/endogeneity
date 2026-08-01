-- One row per event, with a deterministic per-user sequence number.
--
-- event_seq is ordered by (timestamp, item_id). The item_id tie-break is
-- load-bearing and must match endogeneity/events.py SORT_KEY exactly:
-- MovieLens users submit many ratings sharing one timestamp, and without the
-- tie-break the sequence -- and therefore every control index date derived from
-- it -- would vary between runs.

select
    user_id,
    timestamp                       as event_ts,
    item_id,
    session_idx,
    day_idx,
    is_covariate,
    is_outcome,
    row_number() over (
        partition by user_id
        order by timestamp, item_id
    )                               as event_seq
from {{ source('intermediate', 'events_sessionized') }}
