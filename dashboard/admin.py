from django.contrib import admin
from .models import IndicadorMercado


@admin.register(IndicadorMercado)
class IndicadorMercadoAdmin(admin.ModelAdmin):
    list_display = ('fecha', 'usd_mxn', 'inflacion', 'demanda', 'costo_insumos')
    list_filter = ('fecha',)
    search_fields = ('fecha',)