from django.urls import path
from .views import chatbot_guia, api_responder_guia

urlpatterns = [
    path('', chatbot_guia, name='chatbot_guia'),
    path('api/responder/', api_responder_guia, name='api_responder_guia'),
]