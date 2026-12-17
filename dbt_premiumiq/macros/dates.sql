{#- Cross-database date helpers (DuckDB for local runs, BigQuery as primary target). -#}

{% macro date_diff_days(start_date, end_date) -%}
    {{ return(adapter.dispatch('date_diff_days', 'premiumiq')(start_date, end_date)) }}
{%- endmacro %}
{% macro default__date_diff_days(start_date, end_date) -%}
    date_diff('day', {{ start_date }}, {{ end_date }})
{%- endmacro %}
{% macro bigquery__date_diff_days(start_date, end_date) -%}
    date_diff({{ end_date }}, {{ start_date }}, day)
{%- endmacro %}


{% macro add_days(date_expr, days) -%}
    {{ return(adapter.dispatch('add_days', 'premiumiq')(date_expr, days)) }}
{%- endmacro %}
{% macro default__add_days(date_expr, days) -%}
    cast({{ date_expr }} + cast({{ days }} as integer) as date)
{%- endmacro %}
{% macro bigquery__add_days(date_expr, days) -%}
    date_add({{ date_expr }}, interval {{ days }} day)
{%- endmacro %}


{% macro add_months(date_expr, months) -%}
    {{ return(adapter.dispatch('add_months', 'premiumiq')(date_expr, months)) }}
{%- endmacro %}
{% macro default__add_months(date_expr, months) -%}
    cast({{ date_expr }} + to_months(cast({{ months }} as integer)) as date)
{%- endmacro %}
{% macro bigquery__add_months(date_expr, months) -%}
    date_add({{ date_expr }}, interval {{ months }} month)
{%- endmacro %}


{% macro month_start(date_expr) -%}
    {{ return(adapter.dispatch('month_start', 'premiumiq')(date_expr)) }}
{%- endmacro %}
{% macro default__month_start(date_expr) -%}
    cast(date_trunc('month', {{ date_expr }}) as date)
{%- endmacro %}
{% macro bigquery__month_start(date_expr) -%}
    date_trunc({{ date_expr }}, month)
{%- endmacro %}


{#- Date spines rendered inline so unit tests do not need to mock a spine model. -#}
{% macro month_spine(start_date, end_date) -%}
    {{ return(adapter.dispatch('month_spine', 'premiumiq')(start_date, end_date)) }}
{%- endmacro %}
{% macro default__month_spine(start_date, end_date) -%}
    select cast(range as date) as month_start
    from range(date '{{ start_date }}', date '{{ end_date }}' + interval 1 day, interval 1 month)
{%- endmacro %}
{% macro bigquery__month_spine(start_date, end_date) -%}
    select month_start
    from unnest(generate_date_array(date '{{ start_date }}', date '{{ end_date }}', interval 1 month)) as month_start
{%- endmacro %}

{% macro day_spine(start_date, end_date) -%}
    {{ return(adapter.dispatch('day_spine', 'premiumiq')(start_date, end_date)) }}
{%- endmacro %}
{% macro default__day_spine(start_date, end_date) -%}
    select cast(range as date) as date_day
    from range(date '{{ start_date }}', date '{{ end_date }}' + interval 1 day, interval 1 day)
{%- endmacro %}
{% macro bigquery__day_spine(start_date, end_date) -%}
    select date_day
    from unnest(generate_date_array(date '{{ start_date }}', date '{{ end_date }}', interval 1 day)) as date_day
{%- endmacro %}


{#- Accounting month M closes at the end of day `period_close_day` of month M+1. -#}
{% macro period_close_date(period_start) -%}
    {{ add_days(add_months(period_start, 1), var('period_close_day') | int - 1) }}
{%- endmacro %}

{#- Earliest accounting month still open on the given processing date. -#}
{% macro first_open_period(processing_date) -%}
    {{ month_start(add_days(processing_date, -(var('period_close_day') | int))) }}
{%- endmacro %}

{#- Posting month, moved forward to the first open period when already closed. -#}
{% macro accounting_period(posting_date, processing_date) -%}
    greatest({{ month_start(posting_date) }}, {{ first_open_period(processing_date) }})
{%- endmacro %}

{% macro as_of_date() -%}
    date '{{ var("data_as_of_date") }}'
{%- endmacro %}
