-- The control index draw must reproduce the treated adoption-timing pattern
-- WITHIN each activity stratum, not just on average across the population.
--
-- This is the test for the bug that motivated stratifying at all. An
-- unconditional draw looks fine in aggregate -- both arms average ~0.37 -- while
-- being badly wrong at both ends: treated in the top activity stratum adopt at
-- rel position 0.19 but controls were assigned 0.37, and the bottom stratum was
-- off the other way. Comparing only pooled means would never surface it.
--
-- Tolerance 0.05 is loose relative to the ~0.001 gaps the stratified draw
-- actually achieves, so this fails on a real regression rather than on sampling
-- noise in a thinly populated stratum.

{# Only meaningful when the stratified draw is actually in use. The
   unconditional draw is a REGISTERED sensitivity specification
   (PREREGISTRATION section 8), and under it a 100% fallback rate and an
   unstratified result are the intended behaviour, not a defect. Without this
   guard the test would block its own sensitivity analysis from running. #}
{% if not var('control_index_stratified') %}
select 1 where false
{% else %}
with by_stratum as (

    select
        activity_stratum,
        avg(index_rel_position) filter (where is_treated)       as treated_rel_pos,
        avg(index_rel_position) filter (where not is_treated)   as control_rel_pos,
        count(*) filter (where is_treated)                      as n_treated,
        count(*) filter (where not is_treated)                  as n_control
    from {{ ref('int_user_index') }}
    group by 1

)

select
    activity_stratum,
    n_treated,
    n_control,
    treated_rel_pos,
    control_rel_pos,
    abs(treated_rel_pos - control_rel_pos) as gap
from by_stratum
where n_treated > 0
  and n_control > 0
  and abs(treated_rel_pos - control_rel_pos) > 0.05

{% endif %}
