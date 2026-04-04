from django.urls import path
from . import views
from .views import (
    inicio, 
    reporte_mensual, 
    exportar_ventas_excel, 
    dashboard_comparativo, 
    mercado_tiempo_real, 
    opciones_filtros,
)


urlpatterns = [
    path('', inicio, name='inicio'),
    path('reporte-mensual/', reporte_mensual, name='reporte_mensual'),
    path('exportar-excel/', exportar_ventas_excel, name='exportar_ventas_excel'),
    path('comparativo/', dashboard_comparativo, name='dashboard_comparativo'),
    path('mercado/', mercado_tiempo_real, name='mercado_tiempo_real'),
    path('api/opciones-filtros/', opciones_filtros, name='opciones_filtros'),
]