-- Spec 8.1: "Write a unit test that verifies no outcome observation precedes
-- its index date."
--
-- Immortal time bias enters exactly here. If any outcome event is counted at or
-- before the index date, treated users get credited with activity that happened
-- before they were treated, and the effect is manufactured by the pipeline
-- rather than by the treatment.

select
    user_id,
    is_treated,
    index_ts,
    post_window_min_ts,
    index_ts - post_window_min_ts as ms_before_index
from {{ ref('int_analysis_candidates') }}
where post_window_min_ts is not null
  and post_window_min_ts <= index_ts
