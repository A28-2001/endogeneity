-- Both arms, one index date each. The single spine every window is measured
-- from. Exactly one row per user.

select user_id, is_treated, index_ts, index_seq, lifetime_n_events, index_rel_position
from {{ ref('int_treated_index') }}

union all

select user_id, is_treated, index_ts, index_seq, lifetime_n_events, index_rel_position
from {{ ref('int_control_index') }}
