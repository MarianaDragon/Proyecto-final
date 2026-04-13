from django.contrib.auth.decorators import login_required
from django.http import JsonResponse
from django.shortcuts import render

from .services import responder_pregunta


@login_required
def chatbot_guia(request):
    historial = request.session.get('chatbot_historial', [])

    if request.GET.get('limpiar') == '1':
        request.session['chatbot_historial'] = []
        historial = []

    if request.method == 'POST':
        pregunta = request.POST.get('pregunta', '').strip()

        if pregunta:
            respuesta = responder_pregunta(pregunta)

            historial.append({
                'pregunta': pregunta,
                'respuesta': respuesta,
            })

            historial = historial[-12:]
            request.session['chatbot_historial'] = historial

    ejemplos = [
        "¿Qué vendedor tuvo mejor desempeño este mes?",
        "¿Qué categoría cayó respecto al periodo anterior?",
        "Dame una conclusión ejecutiva del trimestre",
        "¿Qué significa el KPI ticket promedio?",
        "¿Dónde veo el pipeline de prospectos?",
        "¿Qué cliente compró más este mes?",
    ]

    return render(request, 'asistente/chatbot_guia.html', {
        'historial': historial,
        'ejemplos': ejemplos,
    })


@login_required
def api_responder_guia(request):
    pregunta = request.GET.get('pregunta', '').strip()
    respuesta = responder_pregunta(pregunta)
    return JsonResponse({
        'pregunta': pregunta,
        'respuesta': respuesta,
    })