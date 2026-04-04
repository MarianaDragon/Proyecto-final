from django.urls import path
from .views import analitica_avanzada

urlpatterns = [
    path('analitica-avanzada/', analitica_avanzada, name='analitica_avanzada'),
]