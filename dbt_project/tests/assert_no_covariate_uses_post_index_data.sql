-- Spec Phase 1 / 8.1: the singular test asserting no covariate uses post-index
-- data. This is the test whose absence a reviewer would notice immediately, and
-- the bug it catches is silent -- covariate leakage inflates every downstream
-- estimate while every diagnostic still looks healthy.
--
-- The covariate window materialises pre_window_max_ts (the latest event that
-- fed any covariate). If that is ever at or after the index date, information
-- from the index moment or later reached the covariates.
--
-- Returns offending rows; dbt fails the test if any come back.

select
    user_id,
    is_treated,
    index_ts,
    pre_window_max_ts,
    pre_window_max_ts - index_ts as ms_of_leakage
from {{ ref('int_analysis_candidates') }}
where pre_window_max_ts is not null
  and pre_window_max_ts >= index_ts
