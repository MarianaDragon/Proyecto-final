from django.urls import path
from .views import (
    inicio,
    opciones_filtros,
    reporte_mensual,
    exportar_ventas_excel,
    importar_ventas_excel,
    dashboard_comparativo,
    mercado_tiempo_real,
    chatbot_dashboard,
)

urlpatterns = [
    path('', inicio, name='inicio'),
    path('opciones-filtros/', opciones_filtros, name='opciones_filtros'),
    path('reporte-mensual/', reporte_mensual, name='reporte_mensual'),
    path('exportar-excel/', exportar_ventas_excel, name='exportar_ventas_excel'),
    path('importar-excel/', importar_ventas_excel, name='importar_ventas_excel'),
    path('comparativo/', dashboard_comparativo, name='dashboard_comparativo'),
    path('mercado/', mercado_tiempo_real, name='mercado_tiempo_real'),
    path('chatbot/', chatbot_dashboard, name='chatbot_dashboard'),
]