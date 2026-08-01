-- Activity strata, assigned on the POOLED distribution across both arms.
--
-- Pooled, not per-arm, on purpose: control users are markedly less active than
-- treated users (median ~49 vs ~90 lifetime ratings), so per-arm ntiles would
-- put wildly different activity ranges in the "same" stratum and defeat the
-- point of stratifying at all.
--
-- Ordering by (lifetime_n_events, user_id) rather than lifetime_n_events alone
-- makes the assignment deterministic when many users share an event count.

select
    user_id,
    lifetime_n_events,
    ntile({{ var('n_activity_strata') }}) over (
        order by lifetime_n_events, user_id
    ) as activity_stratum
from {{ ref('stg_user_timeline') }}
