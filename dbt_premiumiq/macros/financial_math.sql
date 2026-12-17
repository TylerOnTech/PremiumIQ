{#-
    Fixed-precision financial arithmetic.

    Premium recognition is computed in integer cents. A layer's cumulative
    earned premium at a date is round_half_away(amount_cents * elapsed / total),
    and every slice of a schedule is a difference of two cumulative values, so
    a completed schedule always sums exactly to the premium.
-#}

{% macro int_div(numerator, denominator) -%}
    {{ return(adapter.dispatch('int_div', 'premiumiq')(numerator, denominator)) }}
{%- endmacro %}

{% macro default__int_div(numerator, denominator) -%}
    (({{ numerator }}) // ({{ denominator }}))
{%- endmacro %}

{% macro bigquery__int_div(numerator, denominator) -%}
    div({{ numerator }}, {{ denominator }})
{%- endmacro %}


{% macro to_cents(amount) -%}
    cast(round(({{ amount }}) * 100, 0) as {{ dbt.type_bigint() }})
{%- endmacro %}


{% macro cents_to_amount(cents) -%}
    {{ return(adapter.dispatch('cents_to_amount', 'premiumiq')(cents)) }}
{%- endmacro %}

{% macro default__cents_to_amount(cents) -%}
    cast(cast({{ cents }} as decimal(20, 0)) * cast(0.01 as decimal(3, 2)) as decimal(18, 2))
{%- endmacro %}

{% macro bigquery__cents_to_amount(cents) -%}
    cast(cast({{ cents }} as numeric) * numeric '0.01' as numeric)
{%- endmacro %}


{#- round_half_away(amount_cents * elapsed_days / total_days) using integers only. -#}
{% macro prorate_cents(amount_cents, elapsed_days, total_days) -%}
    case
        when ({{ total_days }}) <= 0 then null
        else
            sign({{ amount_cents }})
            * {{ int_div(
                '2 * abs(' ~ amount_cents ~ ') * (' ~ elapsed_days ~ ') + (' ~ total_days ~ ')',
                '2 * (' ~ total_days ~ ')'
            ) }}
    end
{%- endmacro %}


{#- Cumulative cents of a layer allocated to days in [layer_start, as_of_date). -#}
{% macro layer_cumulative_cents(amount_cents, layer_start, layer_total_days, as_of_date) -%}
    {{ prorate_cents(
        amount_cents,
        'least(greatest(' ~ date_diff_days(layer_start, as_of_date) ~ ', 0), ' ~ layer_total_days ~ ')',
        layer_total_days
    ) }}
{%- endmacro %}


{% macro money_tolerance_cents() -%}
    {{ (var('reconciliation_tolerance') | float * 100) | round | int }}
{%- endmacro %}
