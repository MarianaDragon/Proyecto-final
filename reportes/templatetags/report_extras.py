from django import template
from django.contrib.humanize.templatetags.humanize import intcomma
from django.conf import settings

register = template.Library()


def convertir_monto(monto, moneda_origen='MXN', moneda_destino='MXN'):
    try:
        monto = float(monto)

        tasas_base_mxn = {
            'MXN': 1.0,
            'USD': float(getattr(settings, 'TIPO_CAMBIO_USD', 17.20)),
            'EUR': float(getattr(settings, 'TIPO_CAMBIO_EUR', 18.90)),
        }

        if moneda_origen not in tasas_base_mxn or moneda_destino not in tasas_base_mxn:
            return monto

        monto_en_mxn = monto * tasas_base_mxn[moneda_origen]
        monto_convertido = monto_en_mxn / tasas_base_mxn[moneda_destino]

        return monto_convertido
    except (TypeError, ValueError, ZeroDivisionError):
        return 0.0


@register.filter
def currency_symbol(moneda):
    simbolos = {
        'MXN': '$',
        'USD': 'US$',
        'EUR': '€',
    }
    return simbolos.get(moneda, '$')


@register.filter
def currency_label(moneda):
    etiquetas = {
        'MXN': 'Pesos mexicanos',
        'USD': 'Dólares estadounidenses',
        'EUR': 'Euros',
    }
    return etiquetas.get(moneda, 'Pesos mexicanos')


@register.filter
def moneyfmt(value, moneda='MXN'):
    try:
        monto_convertido = convertir_monto(value, 'MXN', moneda)
        return intcomma(f"{monto_convertido:.2f}")
    except (TypeError, ValueError):
        return "0.00"