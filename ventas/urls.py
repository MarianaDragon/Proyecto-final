from django.urls import path
from .views import (
    lista_ventas,
    historial_cliente,
    desempeno_vendedores,
    segmentacion_clientes,
    seguimiento_comercial,
)

urlpatterns = [
    path('', lista_ventas, name='lista_ventas'),
    path('cliente/<int:cliente_id>/', historial_cliente, name='historial_cliente'),
    path('crm/desempeno-vendedores/', desempeno_vendedores, name='desempeno_vendedores'),
    path('crm/segmentacion-clientes/', segmentacion_clientes, name='segmentacion_clientes'),
    path('crm/seguimiento-comercial/', seguimiento_comercial, name='seguimiento_comercial'),
]