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
    path('', views.inicio, name='inicio'),
    path('reporte-mensual/', views.reporte_mensual, name='reporte_mensual'),
    path('comparativo/', views.dashboard_comparativo, name='comparativo'),
    path('analitica/', views.analitica, name='analitica'),
    path('agente-guia/', views.asistente_inicio, name='asistente_inicio'),
    path('agente-guia/ejecutar/', views.asistente_ejecutar, name='asistente_ejecutar'),
    path('agente-guia/confirmar/', views.asistente_confirmar, name='asistente_confirmar'),
    path('mercado/', views.mercado_tiempo_real, name='mercado_tiempo_real'),
    path('exportar-excel/', views.exportar_ventas_excel, name='exportar_ventas_excel'),
    path('opciones-filtros/', views.opciones_filtros, name='opciones_filtros'),
    ]

 
 
 
 
 
 
 
 
 