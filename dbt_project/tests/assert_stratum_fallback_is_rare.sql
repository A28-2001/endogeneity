-- Controls in a stratum containing no treated users fall back to a global draw.
-- That fallback is correct behaviour for a rare genre, so it is not an error --
-- but if it fires for a large share of controls, n_activity_strata is too high
-- for the genre under study and the stratification is not doing its job.
--
-- Fails above 5%. Currently 0% for both candidate genres at 10 strata.

{# Only meaningful when the stratified draw is actually in use. The
   unconditional draw is a REGISTERED sensitivity specification
   (PREREGISTRATION section 8), and under it a 100% fallback rate and an
   unstratified result are the intended behaviour, not a defect. Without this
   guard the test would block its own sensitivity analysis from running. #}
{% if not var('control_index_stratified') %}
select 1 where false
{% else %}
with rates as (

    select
        count(*)                                              as n_control,
        count(*) filter (where not drew_within_stratum)       as n_fallback
    from {{ ref('int_control_index') }}

)

select
    n_control,
    n_fallback,
    round(100.0 * n_fallback / nullif(n_control, 0), 3) as pct_fallback
from rates
where 1.0 * n_fallback / nullif(n_control, 0) > 0.05

{% endif %}
