{# Esquema exacto ("gold"), salvo en el target pr: pr_<n>_gold (aislado por PR). #}
{% macro generate_schema_name(custom_schema_name, node) -%}
  {%- if target.name == 'pr' -%}{{ target.schema }}_{{ custom_schema_name or 'gold' }}
  {%- else -%}{{ custom_schema_name or target.schema }}{%- endif -%}
{%- endmacro %}

{# Horas entre dos timestamps (con decimales), portable Databricks / DuckDB #}
{% macro horas_entre(a, b) -%}{{ return(adapter.dispatch('horas_entre')(a, b)) }}{%- endmacro %}
{% macro default__horas_entre(a, b) -%}((unix_timestamp({{ b }}) - unix_timestamp({{ a }})) / 3600.0){%- endmacro %}
{% macro duckdb__horas_entre(a, b) -%}(date_diff('second', {{ a }}, {{ b }}) / 3600.0){%- endmacro %}

{# UTC → hora local de Argentina (UTC-3 todo el año, sin horario de verano) #}
{% macro a_local_ar(ts) -%}({{ ts }} - INTERVAL 3 HOURS){%- endmacro %}

{# Mes "YYYY-MM" #}
{% macro mes(ts) -%}{{ return(adapter.dispatch('mes')(ts)) }}{%- endmacro %}
{% macro default__mes(ts) -%}date_format({{ ts }}, 'yyyy-MM'){%- endmacro %}
{% macro duckdb__mes(ts) -%}strftime({{ ts }}, '%Y-%m'){%- endmacro %}

{# Horas HÁBILES entre a y b (locales): descuenta 24 h por cada día no hábil estrictamente entre las dos fechas.
   Usa el acumulado de días no hábiles de dim_calendario (dos joins por igualdad, sin subconsultas correlacionadas).
   Misma regla que rutas_del_sur.tiempo.horas_habiles (los contratos: "sin computar domingos ni feriados"). #}
{% macro horas_habiles(a_local, b_local, cal_a, cal_b) -%}
  ({{ horas_entre(a_local, b_local) }} - 24 * greatest(0, ({{ cal_b }}.no_habiles_acum - case when {{ cal_b }}.es_habil then 0 else 1 end) - {{ cal_a }}.no_habiles_acum))
{%- endmacro %}

{% macro serie_fechas(desde, hasta) -%}{{ return(adapter.dispatch('serie_fechas')(desde, hasta)) }}{%- endmacro %}
{% macro default__serie_fechas(desde, hasta) -%}
  select explode(sequence(date'{{ desde }}', date'{{ hasta }}', interval 1 day)) as fecha
{%- endmacro %}
{% macro duckdb__serie_fechas(desde, hasta) -%}
  select cast(generate_series as date) as fecha from generate_series(date '{{ desde }}', date '{{ hasta }}', interval 1 day)
{%- endmacro %}

{% macro dia_semana_iso(d) -%}{{ return(adapter.dispatch('dia_semana_iso')(d)) }}{%- endmacro %}
{% macro default__dia_semana_iso(d) -%}(weekday({{ d }}) + 1){%- endmacro %}
{% macro duckdb__dia_semana_iso(d) -%}isodow({{ d }}){%- endmacro %}

{% macro horas_intervalo(n) -%}{{ return(adapter.dispatch('horas_intervalo')(n)) }}{%- endmacro %}
{% macro default__horas_intervalo(n) -%}make_interval(0, 0, 0, 0, cast({{ n }} as int), 0, 0){%- endmacro %}
{% macro duckdb__horas_intervalo(n) -%}to_hours(cast({{ n }} as integer)){%- endmacro %}
