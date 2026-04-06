from django.urls import path
from .views import (
    pipeline_prospectos,
    crear_prospecto,
    editar_prospecto,
    detalle_prospecto,
    convertir_prospecto_cliente,
    notas_clientes,
    recordatorios_crm,
    dashboard_gerencial_crm,
    score_clientes,
    alertas_inactividad,
    prediccion_ventas,
    panel_por_rol,
    exportar_pipeline_excel,
    exportar_score_clientes_excel,
    exportar_alertas_excel,
    exportar_dashboard_gerencial_excel,
)

urlpatterns = [
    path('pipeline/', pipeline_prospectos, name='pipeline_prospectos'),
    path('prospecto/nuevo/', crear_prospecto, name='crear_prospecto'),
    path('prospecto/<int:prospecto_id>/editar/', editar_prospecto, name='editar_prospecto'),
    path('prospecto/<int:prospecto_id>/', detalle_prospecto, name='detalle_prospecto'),
    path('prospecto/<int:prospecto_id>/convertir/', convertir_prospecto_cliente, name='convertir_prospecto_cliente'),

    path('notas/', notas_clientes, name='notas_clientes'),
    path('recordatorios/', recordatorios_crm, name='recordatorios_crm'),
    path('dashboard-gerencial/', dashboard_gerencial_crm, name='dashboard_gerencial_crm'),
    path('score-clientes/', score_clientes, name='score_clientes'),
    path('alertas-inactividad/', alertas_inactividad, name='alertas_inactividad'),
    path('prediccion-ventas/', prediccion_ventas, name='prediccion_ventas'),
    path('panel-rol/', panel_por_rol, name='panel_por_rol'),

    path('exportar/pipeline/', exportar_pipeline_excel, name='exportar_pipeline_excel'),
    path('exportar/score-clientes/', exportar_score_clientes_excel, name='exportar_score_clientes_excel'),
    path('exportar/alertas/', exportar_alertas_excel, name='exportar_alertas_excel'),
    path('exportar/dashboard-gerencial/', exportar_dashboard_gerencial_excel, name='exportar_dashboard_gerencial_excel'),
]