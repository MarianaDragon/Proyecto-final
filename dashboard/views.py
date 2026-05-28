from datetime import datetime, timedelta, date
from decimal import Decimal, ROUND_HALF_UP
import json
import django
import requests
import re
from io import BytesIO


from django.contrib.auth.decorators import login_required
from django.db.models import Sum, Count, Avg, Max, Min
from django.db.models.functions import ExtractYear, ExtractMonth
from django.http import HttpResponse, JsonResponse
from django.shortcuts import render, redirect
from django.views.decorators.http import require_POST
from openpyxl import Workbook, load_workbook
from .models import IndicadorMercado

from catalogos.models import Cliente, Vendedor, Producto, Categoria, Sucursal, MetodoPago
from ventas.models import Venta, DetalleVenta


# =========================================================
# FUNCIONES AUXILIARES
# =========================================================

def aplicar_filtros_ventas(queryset, fecha_inicio='', fecha_fin='', cliente_id='', vendedor_id=''):
    """
    Aplica filtros simples sobre ventas.
    Esta versión se usa cuando el filtro es único (no múltiple).
    """
    if fecha_inicio:
        queryset = queryset.filter(fecha__date__gte=fecha_inicio)

    if fecha_fin:
        queryset = queryset.filter(fecha__date__lte=fecha_fin)

    if cliente_id:
        queryset = queryset.filter(cliente_id=cliente_id)

    if vendedor_id:
        queryset = queryset.filter(vendedor_id=vendedor_id)

    return queryset


def porcentaje(parte, total):
    """
    Calcula porcentaje con protección ante división entre cero.
    """
    if not total:
        return Decimal('0')
    return (parte / total) * Decimal('100')


def calcular_salud_comercial(diagnosticos):
    """
    Genera una puntuación simple de salud comercial
    con base en alertas, avisos y fortalezas.
    """
    puntuacion = 100

    for d in diagnosticos:
        if d['tipo'] == 'alerta':
            puntuacion -= 20
        elif d['tipo'] == 'aviso':
            puntuacion -= 10
        elif d['tipo'] == 'fortaleza':
            puntuacion += 5

    puntuacion = max(0, min(100, puntuacion))

    if puntuacion >= 85:
        nivel = "Excelente"
        color = "#10b981"
    elif puntuacion >= 70:
        nivel = "Bueno"
        color = "#3b82f6"
    elif puntuacion >= 50:
        nivel = "Regular"
        color = "#f59e0b"
    else:
        nivel = "Crítico"
        color = "#ef4444"

    return puntuacion, nivel, color


def generar_diagnostico_inteligente(ventas_filtradas):
    """
    Genera observaciones automáticas sobre el comportamiento comercial.
    """
    diagnosticos = []

    total_actual = ventas_filtradas.aggregate(total=Sum('total'))['total'] or Decimal('0')
    cantidad_actual = ventas_filtradas.count()

    if cantidad_actual == 0:
        diagnosticos.append({
            'tipo': 'aviso',
            'titulo': 'Sin datos',
            'mensaje': 'No hay ventas en el periodo seleccionado, por lo que no se puede generar diagnóstico.'
        })
        return diagnosticos

    fechas = ventas_filtradas.order_by('fecha').values_list('fecha', flat=True)
    fecha_min = fechas.first()
    fecha_max = fechas.last()

    if fecha_min and fecha_max:
        dias_periodo = (fecha_max.date() - fecha_min.date()).days + 1
        fecha_inicio_anterior = fecha_min.date() - timedelta(days=dias_periodo)
        fecha_fin_anterior = fecha_min.date() - timedelta(days=1)

        ventas_periodo_anterior = Venta.objects.filter(
            fecha__date__gte=fecha_inicio_anterior,
            fecha__date__lte=fecha_fin_anterior
        )

        total_anterior_diag = ventas_periodo_anterior.aggregate(total=Sum('total'))['total'] or Decimal('0')

        if total_anterior_diag > 0:
            variacion_diag = ((total_actual - total_anterior_diag) / total_anterior_diag) * Decimal('100')

            if variacion_diag < Decimal('-10'):
                diagnosticos.append({
                    'tipo': 'alerta',
                    'titulo': 'Caída de ventas',
                    'mensaje': f'Las ventas del periodo actual cayeron {variacion_diag:.2f}% respecto al periodo anterior.'
                })
            elif variacion_diag > Decimal('10'):
                diagnosticos.append({
                    'tipo': 'fortaleza',
                    'titulo': 'Crecimiento comercial',
                    'mensaje': f'Las ventas del periodo actual crecieron {variacion_diag:.2f}% respecto al periodo anterior.'
                })
            else:
                diagnosticos.append({
                    'tipo': 'aviso',
                    'titulo': 'Comportamiento estable',
                    'mensaje': f'La variación de ventas fue de {variacion_diag:.2f}% respecto al periodo anterior.'
                })

    metodos = list(
        ventas_filtradas.values('metodo_pago__nombre').annotate(
            total=Sum('total')
        ).order_by('-total')
    )

    if metodos and total_actual > 0:
        metodo_top = metodos[0]
        porcentaje_metodo = (metodo_top['total'] / total_actual) * Decimal('100')
        diagnosticos.append({
            'tipo': 'fortaleza',
            'titulo': 'Diversificación de cobro',
            'mensaje': f"El método principal es '{metodo_top['metodo_pago__nombre']}' con {porcentaje_metodo:.2f}% del total."
        })

    vendedores_diag = list(
        ventas_filtradas.values('vendedor__nombre').annotate(
            total=Sum('total')
        ).order_by('-total')
    )

    if vendedores_diag:
        promedio_vendedores = sum(v['total'] for v in vendedores_diag) / len(vendedores_diag)

        mejor_vendedor_diag = vendedores_diag[0]
        mejor_vendedor_total_fmt = f"{float(mejor_vendedor_diag['total']):,.2f}"

        diagnosticos.append({
            'tipo': 'fortaleza',
            'titulo': 'Vendedor destacado',
            'mensaje': f"{mejor_vendedor_diag['vendedor__nombre']} supera el promedio con ${mejor_vendedor_total_fmt}."
        })

        peor_vendedor = vendedores_diag[-1]
        if peor_vendedor['total'] < promedio_vendedores:
            diagnosticos.append({
                'tipo': 'aviso',
                'titulo': 'Seguimiento comercial',
                'mensaje': f"{peor_vendedor['vendedor__nombre']} se encuentra muy por debajo del promedio de ventas."
            })

    categorias = list(
        DetalleVenta.objects.filter(venta__in=ventas_filtradas).values(
            'producto__categoria__nombre'
        ).annotate(
            total=Sum('subtotal')
        ).order_by('-total')
    )

    if categorias:
        mejor_categoria_diag = categorias[0]
        mejor_categoria_total_fmt = f"{float(mejor_categoria_diag['total']):,.2f}"

        diagnosticos.append({
            'tipo': 'fortaleza',
            'titulo': 'Categoría líder',
            'mensaje': f"La categoría más fuerte es '{mejor_categoria_diag['producto__categoria__nombre']}' con ${mejor_categoria_total_fmt}."
        })

        peor_categoria = categorias[-1]
        if peor_categoria['producto__categoria__nombre'] != mejor_categoria_diag['producto__categoria__nombre']:
            diagnosticos.append({
                'tipo': 'aviso',
                'titulo': 'Categoría con oportunidad',
                'mensaje': f"La categoría '{peor_categoria['producto__categoria__nombre']}' presenta bajo desempeño frente a la categoría líder."
            })

    return diagnosticos


def obtener_resumen_para_chat(ventas, detalles):
    """
    Construye un diccionario con resultados exactos para que el chatbot
    responda métricas concretas sin inventar datos.
    """
    total_ventas = ventas.aggregate(total=Sum('total'))['total'] or Decimal('0')
    total_documentos = ventas.count()
    ticket_promedio = ventas.aggregate(promedio=Avg('total'))['promedio'] or Decimal('0')
    venta_maxima = ventas.aggregate(maximo=Max('total'))['maximo'] or Decimal('0')
    total_productos_vendidos = detalles.aggregate(total=Sum('cantidad'))['total'] or 0

    ventas_por_metodo = list(
        ventas.values('metodo_pago__nombre')
        .annotate(total=Sum('total'))
        .order_by('-total')
    )

    ventas_por_vendedor = list(
        ventas.values('vendedor__nombre')
        .annotate(total=Sum('total'))
        .order_by('-total')
    )

    ventas_por_categoria = list(
        detalles.values('producto__categoria__nombre')
        .annotate(total=Sum('subtotal'))
        .order_by('-total')
    )

    productos_mas_vendidos = list(
        detalles.values('producto__nombre')
        .annotate(total_cantidad=Sum('cantidad'))
        .order_by('-total_cantidad')
    )

    return {
        'total_ventas': float(total_ventas),
        'total_documentos': total_documentos,
        'ticket_promedio': float(ticket_promedio),
        'venta_maxima': float(venta_maxima),
        'total_productos_vendidos': int(total_productos_vendidos or 0),
        'ventas_por_metodo': ventas_por_metodo,
        'ventas_por_vendedor': ventas_por_vendedor,
        'ventas_por_categoria': ventas_por_categoria,
        'productos_mas_vendidos': productos_mas_vendidos,
    }

def obtener_rango_mes_actual():
    hoy = date.today()
    inicio = hoy.replace(day=1)
    if hoy.month == 12:
        siguiente = hoy.replace(year=hoy.year + 1, month=1, day=1)
    else:
        siguiente = hoy.replace(month=hoy.month + 1, day=1)
    fin = siguiente - timedelta(days=1)
    return inicio, fin


def obtener_rango_mes_pasado():
    hoy = date.today()
    inicio_mes_actual = hoy.replace(day=1)
    fin_mes_pasado = inicio_mes_actual - timedelta(days=1)
    inicio_mes_pasado = fin_mes_pasado.replace(day=1)
    return inicio_mes_pasado, fin_mes_pasado


def obtener_rango_anio(anio):
    inicio = date(anio, 1, 1)
    fin = date(anio, 12, 31)
    return inicio, fin


def aplicar_filtros_conversacionales(ventas, mensaje):
    """
    Permite que el chatbot haga consultas independientes de los filtros visibles
    del dashboard. Si detecta filtros dentro del mensaje, los aplica sobre una
    copia del queryset base.
    """
    texto = (mensaje or '').lower().strip()

    # ---------------------------------------------------------
    # FILTROS TEMPORALES
    # ---------------------------------------------------------
    if 'este mes' in texto:
        inicio, fin = obtener_rango_mes_actual()
        ventas = ventas.filter(fecha__date__gte=inicio, fecha__date__lte=fin)

    elif 'mes pasado' in texto:
        inicio, fin = obtener_rango_mes_pasado()
        ventas = ventas.filter(fecha__date__gte=inicio, fecha__date__lte=fin)

    elif 'este año' in texto or 'este anio' in texto:
        anio_actual = date.today().year
        inicio, fin = obtener_rango_anio(anio_actual)
        ventas = ventas.filter(fecha__date__gte=inicio, fecha__date__lte=fin)

    else:
        # Detectar años como 2023, 2024, etc.
        anios = re.findall(r'\b(20\d{2})\b', texto)
        if anios:
            # Si encuentra uno o más años, toma el primero como filtro simple
            anio = int(anios[0])
            inicio, fin = obtener_rango_anio(anio)
            ventas = ventas.filter(fecha__date__gte=inicio, fecha__date__lte=fin)

    # ---------------------------------------------------------
    # CLIENTES
    # ---------------------------------------------------------
    clientes = Cliente.objects.values('id', 'nombre')
    clientes_detectados = []
    for cliente in clientes:
        nombre = (cliente['nombre'] or '').strip().lower()
        if nombre and nombre in texto:
            clientes_detectados.append(cliente['id'])

    if clientes_detectados:
        ventas = ventas.filter(cliente_id__in=clientes_detectados)

    # ---------------------------------------------------------
    # VENDEDORES
    # ---------------------------------------------------------
    vendedores = Vendedor.objects.values('id', 'nombre')
    vendedores_detectados = []
    for vendedor in vendedores:
        nombre = (vendedor['nombre'] or '').strip().lower()
        if nombre and nombre in texto:
            vendedores_detectados.append(vendedor['id'])

    if vendedores_detectados:
        ventas = ventas.filter(vendedor_id__in=vendedores_detectados)

    # ---------------------------------------------------------
    # MÉTODOS DE PAGO
    # ---------------------------------------------------------
    metodos = MetodoPago.objects.values('id', 'nombre')
    metodos_detectados = []
    for metodo in metodos:
        nombre = (metodo['nombre'] or '').strip().lower()
        if nombre and nombre in texto:
            metodos_detectados.append(metodo['id'])

    if metodos_detectados:
        ventas = ventas.filter(metodo_pago_id__in=metodos_detectados)

    return ventas


def enriquecer_resumen_para_chat(resumen, ventas):
    """
    Añade algunos datos extra útiles para analítica avanzada.
    """
    clientes_top = list(
        ventas.values('cliente__nombre')
        .annotate(total=Sum('total'))
        .order_by('-total')[:10]
    )

    ventas_por_ciudad = list(
        ventas.values('sucursal__ciudad')
        .annotate(total=Sum('total'))
        .order_by('-total')[:10]
    )

    resumen['clientes_top'] = clientes_top
    resumen['ventas_por_ciudad'] = ventas_por_ciudad
    return resumen


def construir_grafica_desde_clave(clave, resumen):
    """
    Devuelve una gráfica estructurada a partir de una clave interna.
    """
    if clave == 'ventas':
        return {
            'chart_type': 'bar',
            'title': 'Resumen general de ventas',
            'labels': ['Total ventas', 'Ticket promedio', 'Venta máxima'],
            'data': [
                float(resumen['total_ventas']),
                float(resumen['ticket_promedio']),
                float(resumen['venta_maxima']),
            ]
        }

    if clave == 'vendedores':
        lista = resumen['ventas_por_vendedor'][:10]
        if not lista:
            return None
        return {
            'chart_type': 'bar',
            'title': 'Ventas por vendedor',
            'labels': [item['vendedor__nombre'] for item in lista],
            'data': [float(item['total']) for item in lista]
        }

    if clave == 'categorias':
        lista = resumen['ventas_por_categoria'][:10]
        if not lista:
            return None
        return {
            'chart_type': 'pie',
            'title': 'Ventas por categoría',
            'labels': [item['producto__categoria__nombre'] for item in lista],
            'data': [float(item['total']) for item in lista]
        }

    if clave == 'metodos':
        lista = resumen['ventas_por_metodo'][:10]
        if not lista:
            return None
        return {
            'chart_type': 'doughnut',
            'title': 'Ventas por método de pago',
            'labels': [item['metodo_pago__nombre'] for item in lista],
            'data': [float(item['total']) for item in lista]
        }

    if clave == 'productos':
        lista = resumen['productos_mas_vendidos'][:10]
        if not lista:
            return None
        return {
            'chart_type': 'bar',
            'title': 'Productos más vendidos',
            'labels': [item['producto__nombre'] for item in lista],
            'data': [int(item['total_cantidad']) for item in lista]
        }

    if clave == 'clientes':
        lista = resumen.get('clientes_top', [])[:10]
        if not lista:
            return None
        return {
            'chart_type': 'bar',
            'title': 'Clientes top',
            'labels': [item['cliente__nombre'] for item in lista],
            'data': [float(item['total']) for item in lista]
        }

    if clave == 'ciudades':
        lista = resumen.get('ventas_por_ciudad', [])[:10]
        if not lista:
            return None
        return {
            'chart_type': 'bar',
            'title': 'Ventas por ciudad',
            'labels': [item['sucursal__ciudad'] or 'Sin ciudad' for item in lista],
            'data': [float(item['total']) for item in lista]
        }

    return None


def detectar_clave_grafica(texto):
    """
    Detecta qué gráfica pide el usuario.
    """
    texto = (texto or '').lower().strip()

    if 'vendedor' in texto:
        return 'vendedores'
    if 'categor' in texto:
        return 'categorias'
    if 'método' in texto or 'metodo' in texto or 'pago' in texto:
        return 'metodos'
    if 'producto' in texto:
        return 'productos'
    if 'cliente' in texto:
        return 'clientes'
    if 'ciudad' in texto or 'sucursal' in texto:
        return 'ciudades'
    if 'venta' in texto:
        return 'ventas'

    return None


def detectar_comparativa_graficas(texto):
    """
    Detecta peticiones tipo:
    - compara ventas por vendedor vs categoría
    - comparativa de métodos y productos
    """
    texto = (texto or '').lower().strip()

    activadores = ['compar', ' vs ', 'versus', 'contra']
    if not any(a in texto for a in activadores):
        return None

    claves_posibles = {
        'vendedores': ['vendedor', 'vendedores'],
        'categorias': ['categoría', 'categoria', 'categorías', 'categorias'],
        'metodos': ['método', 'metodo', 'métodos', 'metodos', 'pago', 'pagos'],
        'productos': ['producto', 'productos'],
        'clientes': ['cliente', 'clientes'],
        'ciudades': ['ciudad', 'ciudades', 'sucursal', 'sucursales'],
        'ventas': ['venta', 'ventas'],
    }

    encontradas = []
    for clave, aliases in claves_posibles.items():
        if any(alias in texto for alias in aliases):
            encontradas.append(clave)

    # Eliminar duplicados sin perder orden
    unicas = []
    for item in encontradas:
        if item not in unicas:
            unicas.append(item)

    if len(unicas) >= 2:
        return unicas[:2]

    return None


def generar_interpretacion_grafica(grafica):
    """
    Devuelve una interpretación breve de una sola gráfica.
    """
    if not grafica or not grafica.get('labels') or not grafica.get('data'):
        return "No hay suficientes datos para interpretar la gráfica."

    labels = grafica['labels']
    data = grafica['data']

    if not data:
        return "No hay datos disponibles para interpretar la gráfica."

    max_idx = data.index(max(data))
    min_idx = data.index(min(data))

    return (
        f"En '{grafica['title']}', el valor más alto corresponde a '{labels[max_idx]}' "
        f"con {data[max_idx]:,.2f}, mientras que el valor más bajo corresponde a "
        f"'{labels[min_idx]}' con {data[min_idx]:,.2f}."
    )


def generar_interpretacion_comparativa(grafica_1, grafica_2):
    """
    Interpreta dos gráficas comparadas.
    """
    if not grafica_1 or not grafica_2:
        return "No hay suficiente información para elaborar una comparativa."

    total_1 = sum(grafica_1.get('data', []))
    total_2 = sum(grafica_2.get('data', []))

    if total_1 > total_2:
        dominante = grafica_1['title']
    elif total_2 > total_1:
        dominante = grafica_2['title']
    else:
        dominante = 'ambas tienen el mismo peso agregado'

    return (
        f"Comparando '{grafica_1['title']}' con '{grafica_2['title']}', "
        f"la mayor concentración agregada se observa en {dominante}. "
        f"Además, la primera muestra: {generar_interpretacion_grafica(grafica_1)} "
        f"La segunda muestra: {generar_interpretacion_grafica(grafica_2)}"
    )

def construir_grafica_desde_texto(texto, resumen):
    """
    Detecta si el usuario pidió una gráfica y devuelve
    la configuración necesaria para renderizarla en frontend.
    """
    texto = (texto or '').lower().strip()

    if (
        'gráfica de ventas' in texto or
        'grafica de ventas' in texto or
        'genera la gráfica de ventas' in texto or
        'genera la grafica de ventas' in texto or
        'muéstrame la gráfica de ventas' in texto or
        'muestrame la grafica de ventas' in texto
    ):
        return {
            'chart_type': 'bar',
            'title': 'Resumen general de ventas',
            'labels': ['Total ventas', 'Ticket promedio', 'Venta máxima'],
            'data': [
                float(resumen['total_ventas']),
                float(resumen['ticket_promedio']),
                float(resumen['venta_maxima']),
            ]
        }

    if (
        'gráfica de vendedores' in texto or
        'grafica de vendedores' in texto or
        'ventas por vendedor' in texto or
        'genera gráfica de vendedores' in texto or
        'genera grafica de vendedores' in texto
    ):
        lista = resumen['ventas_por_vendedor'][:10]
        if not lista:
            return None

        return {
            'chart_type': 'bar',
            'title': 'Ventas por vendedor',
            'labels': [item['vendedor__nombre'] for item in lista],
            'data': [float(item['total']) for item in lista]
        }

    if (
        'gráfica de categorías' in texto or
        'grafica de categorias' in texto or
        'ventas por categoría' in texto or
        'ventas por categoria' in texto or
        'genera gráfica de categorías' in texto or
        'genera grafica de categorias' in texto
    ):
        lista = resumen['ventas_por_categoria'][:10]
        if not lista:
            return None

        return {
            'chart_type': 'pie',
            'title': 'Ventas por categoría',
            'labels': [item['producto__categoria__nombre'] for item in lista],
            'data': [float(item['total']) for item in lista]
        }

    if (
        'gráfica de métodos' in texto or
        'grafica de metodos' in texto or
        'métodos de pago' in texto or
        'metodos de pago' in texto or
        'genera gráfica de métodos de pago' in texto or
        'genera grafica de metodos de pago' in texto
    ):
        lista = resumen['ventas_por_metodo'][:10]
        if not lista:
            return None

        return {
            'chart_type': 'doughnut',
            'title': 'Ventas por método de pago',
            'labels': [item['metodo_pago__nombre'] for item in lista],
            'data': [float(item['total']) for item in lista]
        }

    if (
        'gráfica de productos' in texto or
        'grafica de productos' in texto or
        'productos más vendidos' in texto or
        'productos mas vendidos' in texto or
        'genera gráfica de productos' in texto or
        'genera grafica de productos' in texto
    ):
        lista = resumen['productos_mas_vendidos'][:10]
        if not lista:
            return None

        return {
            'chart_type': 'bar',
            'title': 'Productos más vendidos',
            'labels': [item['producto__nombre'] for item in lista],
            'data': [int(item['total_cantidad']) for item in lista]
        }

    return None


def responder_chat_usuario(mensaje, resumen):
    """
    Motor base del chatbot.
    Puede responder texto, generar una gráfica o devolver comparativa de gráficas.
    """
    texto_original = (mensaje or '').strip()
    texto = texto_original.lower()

    if not texto:
        return {
            'tipo': 'texto',
            'respuesta': (
                "Escríbeme una pregunta sobre ventas, vendedores, categorías, métodos de pago, "
                "gráficas, comparativas, importación o exportación de Excel."
            )
        }

    # ---------------------------------------------------------
    # COMPARATIVA DE DOS GRÁFICAS
    # ---------------------------------------------------------
    claves_comparativa = detectar_comparativa_graficas(texto)
    if claves_comparativa:
        grafica_1 = construir_grafica_desde_clave(claves_comparativa[0], resumen)
        grafica_2 = construir_grafica_desde_clave(claves_comparativa[1], resumen)

        if grafica_1 and grafica_2:
            return {
                'tipo': 'comparativa_graficas',
                'respuesta': generar_interpretacion_comparativa(grafica_1, grafica_2),
                'graficas': [grafica_1, grafica_2]
            }

    # ---------------------------------------------------------
    # PETICIÓN DE UNA SOLA GRÁFICA
    # ---------------------------------------------------------
    if 'gráfica' in texto or 'grafica' in texto or 'genera' in texto or 'muéstrame' in texto or 'muestrame' in texto:
        clave = detectar_clave_grafica(texto)
        grafica = construir_grafica_desde_clave(clave, resumen) if clave else None

        if grafica:
            return {
                'tipo': 'grafica',
                'respuesta': (
                    f"Aquí tienes la gráfica solicitada: {grafica['title']}. "
                    f"{generar_interpretacion_grafica(grafica)}"
                ),
                'grafica': grafica
            }

    # ---------------------------------------------------------
    # SALUDOS
    # ---------------------------------------------------------
    saludos = ['hola', 'buenas', 'qué tal', 'que tal', 'oye', 'ayuda', 'help']
    if any(s in texto for s in saludos):
        return {
            'tipo': 'texto',
            'respuesta': (
                "Hola. Soy tu asistente del dashboard. "
                "Puedo darte resultados exactos, generar gráficas, hacer comparativas "
                "y trabajar incluso con consultas independientes a los filtros visibles."
            )
        }

    # ---------------------------------------------------------
    # TOTALES GENERALES
    # ---------------------------------------------------------
    if 'total de ventas' in texto or 'ventas totales' in texto or 'cuánto se vendió' in texto or 'cuanto se vendio' in texto:
        return {
            'tipo': 'texto',
            'respuesta': f"El total de ventas del contexto consultado es de ${resumen['total_ventas']:,.2f}."
        }

    if 'cuántas ventas' in texto or 'cuantas ventas' in texto or 'cuántos documentos' in texto or 'cuantos documentos' in texto:
        return {
            'tipo': 'texto',
            'respuesta': f"En el contexto consultado hay {resumen['total_documentos']:,} ventas registradas."
        }

    if 'ticket promedio' in texto or 'promedio de venta' in texto or 'venta promedio' in texto:
        return {
            'tipo': 'texto',
            'respuesta': f"El ticket promedio actual es de ${resumen['ticket_promedio']:,.2f}."
        }

    if 'venta máxima' in texto or 'venta maxima' in texto or 'venta más alta' in texto or 'venta mas alta' in texto:
        return {
            'tipo': 'texto',
            'respuesta': f"La venta más alta del contexto consultado es de ${resumen['venta_maxima']:,.2f}."
        }

    # ---------------------------------------------------------
    # CLIENTES
    # ---------------------------------------------------------
    if 'cliente top' in texto or 'mejor cliente' in texto or 'cliente que más compró' in texto or 'cliente que mas compro' in texto:
        lista = resumen.get('clientes_top', [])
        if not lista:
            return {'tipo': 'texto', 'respuesta': "No hay datos suficientes para identificar al cliente top."}

        top = lista[0]
        return {
            'tipo': 'texto',
            'respuesta': f"El cliente con mayor compra es {top['cliente__nombre']} con ${float(top['total']):,.2f}."
        }

    # ---------------------------------------------------------
    # VENDEDORES
    # ---------------------------------------------------------
    if 'mejor vendedor' in texto or 'quién vende más' in texto or 'quien vende mas' in texto or 'vendedor top' in texto:
        lista = resumen['ventas_por_vendedor']
        if not lista:
            return {'tipo': 'texto', 'respuesta': "No hay ventas registradas para identificar al mejor vendedor."}

        top = lista[0]
        return {
            'tipo': 'texto',
            'respuesta': f"El mejor vendedor del contexto consultado es {top['vendedor__nombre']} con ${float(top['total']):,.2f}."
        }

    # ---------------------------------------------------------
    # CATEGORÍAS
    # ---------------------------------------------------------
    if 'mejor categoría' in texto or 'mejor categoria' in texto or 'categoría líder' in texto or 'categoria lider' in texto:
        lista = resumen['ventas_por_categoria']
        if not lista:
            return {'tipo': 'texto', 'respuesta': "No hay categorías con ventas en el contexto consultado."}

        top = lista[0]
        return {
            'tipo': 'texto',
            'respuesta': f"La categoría líder es {top['producto__categoria__nombre']} con ${float(top['total']):,.2f}."
        }

    # ---------------------------------------------------------
    # MÉTODOS DE PAGO
    # ---------------------------------------------------------
    if 'resultado de métodos de pago' in texto or 'resultado de metodos de pago' in texto:
        lista = resumen['ventas_por_metodo'][:10]
        if not lista:
            return {'tipo': 'texto', 'respuesta': "No hay datos de métodos de pago para el contexto consultado."}

        respuesta = ["Resultado exacto de métodos de pago:"]
        for i, item in enumerate(lista, start=1):
            respuesta.append(f"{i}. {item['metodo_pago__nombre']}: ${float(item['total']):,.2f}")
        return {'tipo': 'texto', 'respuesta': "\n".join(respuesta)}

    # ---------------------------------------------------------
    # EXCEL
    # ---------------------------------------------------------
    if 'exportar' in texto and 'excel' in texto:
        return {
            'tipo': 'texto',
            'respuesta': "Puedes exportar la información a Excel desde este módulo. Si la consulta fue independiente, la exportación visual sigue respetando los filtros visibles de la pantalla."
        }

    if 'importar' in texto and 'excel' in texto:
        return {
            'tipo': 'texto',
            'respuesta': (
                "Puedes importar ventas desde Excel. El formato esperado incluye columnas como: "
                "folio, fecha, cliente, sucursal, vendedor, metodo_pago, subtotal, impuesto y total."
            )
        }

    # ---------------------------------------------------------
    # ANÁLISIS GENERAL
    # ---------------------------------------------------------
    if 'analiza' in texto or 'análisis' in texto or 'analisis' in texto or 'situación' in texto or 'situacion' in texto:
        total = resumen['total_ventas']
        docs = resumen['total_documentos']
        ticket = resumen['ticket_promedio']

        partes = [
            f"Actualmente el sistema registra ${total:,.2f} en ventas sobre {docs:,} operaciones.",
            f"El ticket promedio es de ${ticket:,.2f}.",
        ]

        if resumen['ventas_por_vendedor']:
            top_vendedor = resumen['ventas_por_vendedor'][0]
            partes.append(
                f"El vendedor con mejor desempeño es {top_vendedor['vendedor__nombre']} con ${float(top_vendedor['total']):,.2f}."
            )

        if resumen['ventas_por_categoria']:
            top_categoria = resumen['ventas_por_categoria'][0]
            partes.append(
                f"La categoría con mejor desempeño es {top_categoria['producto__categoria__nombre']} con ${float(top_categoria['total']):,.2f}."
            )

        partes.append(
            "También puedo generar una gráfica o una comparativa si me dices, por ejemplo, "
            "'compara ventas por vendedor vs categoría en 2024'."
        )
        return {'tipo': 'texto', 'respuesta': " ".join(partes)}

    # ---------------------------------------------------------
    # RESPUESTA DE RESPALDO
    # ---------------------------------------------------------
    return {
        'tipo': 'texto',
        'respuesta': (
            "Puedo ayudarte con consultas como: "
            "'¿Cuál es el total de ventas en 2024?', "
            "'¿Quién es el mejor vendedor este mes?', "
            "'Genera la gráfica de categorías para 2023', "
            "'Compara ventas por vendedor vs categoría', "
            "'Cliente top en 2025', "
            "'Ventas por método de pago en mes pasado'."
        )
    }


# =========================================================
# CHATBOT DEL DASHBOARD
# =========================================================

@login_required
@require_POST
def chatbot_dashboard(request):
    """
    Endpoint AJAX del chatbot.
    Soporta:
    - filtros visibles del dashboard
    - consultas independientes embebidas en el mensaje
    - generación de una gráfica
    - comparativa de dos gráficas
    """
    try:
        data = json.loads(request.body)
    except Exception:
        return JsonResponse({'ok': False, 'respuesta': 'No pude leer el mensaje enviado.'}, status=400)

    mensaje = data.get('mensaje', '')
    fecha_inicio = data.get('fecha_inicio', '')
    fecha_fin = data.get('fecha_fin', '')
    clientes_ids = data.get('clientes', [])
    vendedores_ids = data.get('vendedores', [])

    ventas = Venta.objects.select_related(
        'cliente', 'sucursal', 'vendedor', 'metodo_pago'
    ).all()

    if fecha_inicio:
        ventas = ventas.filter(fecha__date__gte=fecha_inicio)

    if fecha_fin:
        ventas = ventas.filter(fecha__date__lte=fecha_fin)

    if clientes_ids:
        ventas = ventas.filter(cliente_id__in=clientes_ids)

    if vendedores_ids:
        ventas = ventas.filter(vendedor_id__in=vendedores_ids)

    ventas = aplicar_filtros_conversacionales(ventas, mensaje)

    detalles = DetalleVenta.objects.select_related(
        'producto', 'producto__categoria'
    ).filter(venta__in=ventas)

    resumen = obtener_resumen_para_chat(ventas, detalles)
    resumen = enriquecer_resumen_para_chat(resumen, ventas)

    resultado = responder_chat_usuario(mensaje, resumen)

    respuesta_json = {
        'ok': True,
        'tipo': resultado.get('tipo', 'texto'),
        'respuesta': resultado.get('respuesta', '')
    }

    if resultado.get('tipo') == 'grafica':
        respuesta_json['grafica'] = resultado.get('grafica', {})

    if resultado.get('tipo') == 'comparativa_graficas':
        respuesta_json['graficas'] = resultado.get('graficas', [])

    return JsonResponse(respuesta_json)

# =========================================================
# API DE FILTROS DINÁMICOS
# =========================================================

@login_required
def opciones_filtros(request):
    fecha_inicio = request.GET.get('fecha_inicio', '')
    fecha_fin = request.GET.get('fecha_fin', '')
    clientes_ids = request.GET.getlist('clientes')
    vendedores_ids = request.GET.getlist('vendedores')

    base_ventas = Venta.objects.select_related(
        'cliente',
        'vendedor',
        'sucursal',
        'metodo_pago'
    ).all()

    ventas_para_clientes = base_ventas
    if fecha_inicio:
        ventas_para_clientes = ventas_para_clientes.filter(fecha__date__gte=fecha_inicio)
    if fecha_fin:
        ventas_para_clientes = ventas_para_clientes.filter(fecha__date__lte=fecha_fin)
    if vendedores_ids:
        ventas_para_clientes = ventas_para_clientes.filter(vendedor_id__in=vendedores_ids)

    clientes_compatibles_ids = list(
        ventas_para_clientes.values_list('cliente_id', flat=True).distinct()
    )

    clientes_compatibles = list(
        Cliente.objects.filter(id__in=clientes_compatibles_ids)
        .order_by('nombre')
        .values('id', 'nombre')
    )

    ventas_para_vendedores = base_ventas
    if fecha_inicio:
        ventas_para_vendedores = ventas_para_vendedores.filter(fecha__date__gte=fecha_inicio)
    if fecha_fin:
        ventas_para_vendedores = ventas_para_vendedores.filter(fecha__date__lte=fecha_fin)
    if clientes_ids:
        ventas_para_vendedores = ventas_para_vendedores.filter(cliente_id__in=clientes_ids)

    vendedores_compatibles_ids = list(
        ventas_para_vendedores.values_list('vendedor_id', flat=True).distinct()
    )

    vendedores_compatibles = list(
        Vendedor.objects.filter(id__in=vendedores_compatibles_ids)
        .order_by('nombre')
        .values('id', 'nombre')
    )

    return JsonResponse({
        'clientes': clientes_compatibles,
        'vendedores': vendedores_compatibles,
    })


# =========================================================
# VISTA PRINCIPAL
# =========================================================

@login_required
def inicio(request):
    fecha_inicio = request.GET.get('fecha_inicio', '')
    fecha_fin = request.GET.get('fecha_fin', '')
    clientes_ids = request.GET.getlist('clientes')
    vendedores_ids = request.GET.getlist('vendedores')

    ventas = Venta.objects.select_related(
        'cliente',
        'sucursal',
        'vendedor',
        'metodo_pago'
    ).all()

    ventas = aplicar_filtros_ventas(
        ventas,
        fecha_inicio=fecha_inicio,
        fecha_fin=fecha_fin,
        cliente_id='',
        vendedor_id=''
    )

    if clientes_ids:
        ventas = ventas.filter(cliente_id__in=clientes_ids)

    if vendedores_ids:
        ventas = ventas.filter(vendedor_id__in=vendedores_ids)

    detalles = DetalleVenta.objects.select_related(
        'producto',
        'producto__categoria'
    ).filter(venta__in=ventas)

    primera_venta = Venta.objects.order_by('fecha').values_list('fecha', flat=True).first()
    ultima_venta = Venta.objects.order_by('-fecha').values_list('fecha', flat=True).first()

    fecha_primer_registro = primera_venta.strftime('%Y-%m-%d') if primera_venta else ''
    fecha_ultimo_registro = ultima_venta.strftime('%Y-%m-%d') if ultima_venta else ''

    total_ventas = ventas.aggregate(total=Sum('total'))['total'] or Decimal('0')
    total_documentos = ventas.count()
    ticket_promedio = ventas.aggregate(promedio=Avg('total'))['promedio'] or Decimal('0')
    venta_maxima = ventas.aggregate(maximo=Max('total'))['maximo'] or Decimal('0')
    total_productos_vendidos = detalles.aggregate(total=Sum('cantidad'))['total'] or Decimal('0')
    metodos_utilizados = ventas.values('metodo_pago').distinct().count()

    total_anterior = Decimal('0')
    variacion = Decimal('0')
    tendencia = "="
    color_tendencia = "#94a3b8"

    periodo_actual_label = "Todo el historial"
    periodo_anterior_label = "No disponible"
    dias_periodo = 0
    comparacion_habilitada = False
    comparacion_mensaje = "Selecciona fecha de inicio y fecha fin para habilitar la comparación contra el periodo anterior."

    if fecha_inicio and fecha_fin:
        fecha_inicio_dt = datetime.strptime(fecha_inicio, "%Y-%m-%d").date()
        fecha_fin_dt = datetime.strptime(fecha_fin, "%Y-%m-%d").date()

        if fecha_fin_dt >= fecha_inicio_dt:
            dias_periodo = (fecha_fin_dt - fecha_inicio_dt).days + 1
            fecha_inicio_anterior = fecha_inicio_dt - timedelta(days=dias_periodo)
            fecha_fin_anterior = fecha_inicio_dt - timedelta(days=1)

            periodo_actual_label = f"{fecha_inicio_dt.strftime('%d/%m/%Y')} al {fecha_fin_dt.strftime('%d/%m/%Y')}"
            periodo_anterior_label = f"{fecha_inicio_anterior.strftime('%d/%m/%Y')} al {fecha_fin_anterior.strftime('%d/%m/%Y')}"

            ventas_anterior = Venta.objects.select_related(
                'cliente',
                'sucursal',
                'vendedor',
                'metodo_pago'
            ).filter(
                fecha__date__gte=fecha_inicio_anterior,
                fecha__date__lte=fecha_fin_anterior
            )

            if clientes_ids:
                ventas_anterior = ventas_anterior.filter(cliente_id__in=clientes_ids)

            if vendedores_ids:
                ventas_anterior = ventas_anterior.filter(vendedor_id__in=vendedores_ids)

            total_anterior = ventas_anterior.aggregate(total=Sum('total'))['total'] or Decimal('0')
            comparacion_habilitada = True
            comparacion_mensaje = (
                f"Comparando {dias_periodo} día(s) del periodo actual contra "
                f"{dias_periodo} día(s) inmediatamente anteriores."
            )

            if total_anterior > 0:
                variacion = ((total_ventas - total_anterior) / total_anterior) * Decimal('100')
            else:
                variacion = Decimal('0')
                comparacion_mensaje += " El periodo anterior no tiene ventas registradas."

        else:
            periodo_actual_label = "Rango inválido"
            periodo_anterior_label = "No disponible"
            comparacion_mensaje = "La fecha fin no puede ser menor que la fecha inicio."

    if variacion > 0:
        tendencia = "↑"
        color_tendencia = "#10b981"
    elif variacion < 0:
        tendencia = "↓"
        color_tendencia = "#ef4444"
    else:
        tendencia = "="
        color_tendencia = "#94a3b8"

    ventas_por_metodo = list(
        ventas.values('metodo_pago__nombre')
        .annotate(total=Sum('total'))
        .order_by('-total')
    )

    ventas_por_vendedor = list(
        ventas.values('vendedor__nombre')
        .annotate(total=Sum('total'))
        .order_by('-total')[:5]
    )

    productos_mas_vendidos = list(
        detalles.values('producto__nombre')
        .annotate(total_cantidad=Sum('cantidad'))
        .order_by('-total_cantidad')[:5]
    )

    ventas_por_categoria = list(
        detalles.values('producto__categoria__nombre')
        .annotate(total=Sum('subtotal'))
        .order_by('-total')[:5]
    )

    mejor_categoria = (
        ventas_por_categoria[0]['producto__categoria__nombre']
        if ventas_por_categoria else 'Sin datos por el momento'
    )

    mejor_vendedor = (
        ventas_por_vendedor[0]['vendedor__nombre']
        if ventas_por_vendedor else 'Sin datos por el momento'
    )

    resumen_ejecutivo = (
        f"En el período seleccionado, se registraron ventas por un total de ${total_ventas:,.2f} "
        f"a través de {total_documentos:,} transacciones. "
        f"El ticket promedio fue de ${ticket_promedio:,.2f}, con una venta máxima de ${venta_maxima:,.2f}. "
        f"Se vendieron un total de {int(total_productos_vendidos):,} productos utilizando {metodos_utilizados:,} métodos de pago diferentes. "
        f"En comparación con el período anterior, la variación fue del {variacion:.2f}% {tendencia}."
    )

    diagnosticos = generar_diagnostico_inteligente(ventas)
    puntuacion_salud, nivel_salud, color_salud = calcular_salud_comercial(diagnosticos)

    clientes = Cliente.objects.all().order_by('nombre')[:3000]

    vendedores = (
        Vendedor.objects
        .values('nombre')
        .annotate(id_unico=Min('id'))
        .order_by('nombre')
    )

    categorias_labels = [x['producto__categoria__nombre'] for x in ventas_por_categoria]
    categorias_data = [float(x['total']) for x in ventas_por_categoria]

    metodos_labels = [x['metodo_pago__nombre'] for x in ventas_por_metodo]
    metodos_data = [float(x['total']) for x in ventas_por_metodo]

    vendedores_labels = [x['vendedor__nombre'] for x in ventas_por_vendedor]
    vendedores_data = [float(x['total']) for x in ventas_por_vendedor]

    context = {
        'total_ventas': total_ventas,
        'total_documentos': total_documentos,
        'ventas_por_metodo': ventas_por_metodo,
        'ventas_por_vendedor': ventas_por_vendedor,
        'productos_mas_vendidos': productos_mas_vendidos,
        'ventas_por_categoria': ventas_por_categoria,
        'clientes': clientes,
        'vendedores': vendedores,
        'filtro_fecha_inicio': fecha_inicio,
        'filtro_fecha_fin': fecha_fin,
        'filtro_clientes': clientes_ids,
        'filtro_vendedores': vendedores_ids,
        'categorias_labels': json.dumps(categorias_labels),
        'categorias_data': json.dumps(categorias_data),
        'metodos_labels': json.dumps(metodos_labels),
        'metodos_data': json.dumps(metodos_data),
        'vendedores_labels': json.dumps(vendedores_labels),
        'vendedores_data': json.dumps(vendedores_data),
        'ticket_promedio': ticket_promedio,
        'venta_maxima': venta_maxima,
        'total_productos_vendidos': total_productos_vendidos,
        'metodos_utilizados': metodos_utilizados,
        'total_anterior': total_anterior,
        'variacion': variacion,
        'tendencia': tendencia,
        'color_tendencia': color_tendencia,
        'resumen_ejecutivo': resumen_ejecutivo,
        'mejor_categoria': mejor_categoria,
        'mejor_vendedor': mejor_vendedor,
        'diagnosticos': diagnosticos,
        'puntuacion_salud': puntuacion_salud,
        'nivel_salud': nivel_salud,
        'color_salud': color_salud,
        'fecha_primer_registro': fecha_primer_registro,
        'fecha_ultimo_registro': fecha_ultimo_registro,
        'periodo_actual_label': periodo_actual_label,
        'periodo_anterior_label': periodo_anterior_label,
        'dias_periodo': dias_periodo,
        'comparacion_habilitada': comparacion_habilitada,
        'comparacion_mensaje': comparacion_mensaje,
    }

    return render(request, 'dashboard/inicio.html', context)


# =========================================================
# CHATBOT DEL DASHBOARD
# =========================================================

@login_required
@require_POST
def chatbot_dashboard(request):
    """
    Endpoint AJAX del chatbot.
    Ahora puede devolver texto o una gráfica.
    """
    try:
        data = json.loads(request.body)
    except Exception:
        return JsonResponse({'ok': False, 'respuesta': 'No pude leer el mensaje enviado.'}, status=400)

    mensaje = data.get('mensaje', '')
    fecha_inicio = data.get('fecha_inicio', '')
    fecha_fin = data.get('fecha_fin', '')
    clientes_ids = data.get('clientes', [])
    vendedores_ids = data.get('vendedores', [])

    ventas = Venta.objects.select_related(
        'cliente', 'sucursal', 'vendedor', 'metodo_pago'
    ).all()

    if fecha_inicio:
        ventas = ventas.filter(fecha__date__gte=fecha_inicio)

    if fecha_fin:
        ventas = ventas.filter(fecha__date__lte=fecha_fin)

    if clientes_ids:
        ventas = ventas.filter(cliente_id__in=clientes_ids)

    if vendedores_ids:
        ventas = ventas.filter(vendedor_id__in=vendedores_ids)

    detalles = DetalleVenta.objects.select_related(
        'producto', 'producto__categoria'
    ).filter(venta__in=ventas)

    resumen = obtener_resumen_para_chat(ventas, detalles)
    resultado = responder_chat_usuario(mensaje, resumen)

    respuesta_json = {
        'ok': True,
        'tipo': resultado.get('tipo', 'texto'),
        'respuesta': resultado.get('respuesta', '')
    }

    if resultado.get('tipo') == 'grafica':
        respuesta_json['grafica'] = resultado.get('grafica', {})

    return JsonResponse(respuesta_json)


# =========================================================
# REPORTE MENSUAL
# =========================================================

@login_required
def reporte_mensual(request):
    reporte = (
        Venta.objects
        .annotate(anio=ExtractYear('fecha'), mes=ExtractMonth('fecha'))
        .values('anio', 'mes')
        .annotate(
            total_ventas=Sum('total'),
            total_documentos=Count('id')
        )
        .order_by('anio', 'mes')
    )

    return render(request, 'dashboard/reporte_mensual.html', {
        'reporte': reporte
    })


# =========================================================
# EXPORTACIÓN A EXCEL
# =========================================================

@login_required
def exportar_ventas_excel(request):
    """
    Exporta ventas en Excel respetando filtros.
    Acepta tanto filtros simples como múltiples.
    """
    fecha_inicio = request.GET.get('fecha_inicio', '')
    fecha_fin = request.GET.get('fecha_fin', '')
    cliente_id = request.GET.get('cliente', '')
    vendedor_id = request.GET.get('vendedor', '')
    clientes_ids = request.GET.getlist('clientes')
    vendedores_ids = request.GET.getlist('vendedores')

    ventas = Venta.objects.select_related(
        'cliente',
        'sucursal',
        'vendedor',
        'metodo_pago'
    ).all()

    ventas = aplicar_filtros_ventas(
        ventas,
        fecha_inicio=fecha_inicio,
        fecha_fin=fecha_fin,
        cliente_id=cliente_id,
        vendedor_id=vendedor_id
    )

    if clientes_ids:
        ventas = ventas.filter(cliente_id__in=clientes_ids)

    if vendedores_ids:
        ventas = ventas.filter(vendedor_id__in=vendedores_ids)

    wb = Workbook()
    ws = wb.active
    ws.title = 'Ventas'

    encabezados = [
        'Folio', 'Fecha', 'Cliente', 'Sucursal',
        'Vendedor', 'Metodo de pago', 'Subtotal',
        'Impuesto', 'Total'
    ]
    ws.append(encabezados)

    for venta in ventas:
        ws.append([
            venta.folio,
            venta.fecha.strftime('%Y-%m-%d %H:%M:%S') if venta.fecha else '',
            venta.cliente.nombre if venta.cliente else '',
            venta.sucursal.nombre if venta.sucursal else '',
            venta.vendedor.nombre if venta.vendedor else '',
            venta.metodo_pago.nombre if venta.metodo_pago else '',
            float(venta.subtotal),
            float(venta.impuesto),
            float(venta.total),
        ])

    response = HttpResponse(
        content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
    )
    response['Content-Disposition'] = 'attachment; filename="reporte_ventas.xlsx"'

    wb.save(response)
    return response


# =========================================================
# IMPORTACIÓN DE VENTAS DESDE EXCEL
# =========================================================

@login_required
@require_POST
def importar_ventas_excel(request):
    """
    Importa ventas desde un archivo Excel.
    Espera columnas:
    folio | fecha | cliente | sucursal | vendedor | metodo_pago | subtotal | impuesto | total
    """
    archivo = request.FILES.get('archivo_excel')

    if not archivo:
        return JsonResponse({
            'ok': False,
            'mensaje': 'No se recibió ningún archivo Excel.'
        }, status=400)

    try:
        wb = load_workbook(filename=BytesIO(archivo.read()), data_only=True)
        ws = wb.active

        filas_importadas = 0
        filas_omitidas = 0
        errores = []

        # Se asume fila 1 = encabezados
        for idx, fila in enumerate(ws.iter_rows(min_row=2, values_only=True), start=2):
            try:
                folio, fecha, cliente_nombre, sucursal_nombre, vendedor_nombre, metodo_nombre, subtotal, impuesto, total = fila[:9]

                if not folio:
                    filas_omitidas += 1
                    continue

                if Venta.objects.filter(folio=str(folio).strip()).exists():
                    filas_omitidas += 1
                    continue

                cliente = Cliente.objects.filter(nombre=str(cliente_nombre).strip()).first()
                sucursal = Sucursal.objects.filter(nombre=str(sucursal_nombre).strip()).first()
                vendedor = Vendedor.objects.filter(nombre=str(vendedor_nombre).strip()).first()
                metodo_pago = MetodoPago.objects.filter(nombre=str(metodo_nombre).strip()).first()

                if not cliente or not sucursal or not vendedor or not metodo_pago:
                    errores.append(f"Fila {idx}: cliente, sucursal, vendedor o método de pago no encontrado.")
                    continue

                if isinstance(fecha, datetime):
                    fecha_final = fecha
                else:
                    fecha_final = datetime.strptime(str(fecha).strip(), '%Y-%m-%d %H:%M:%S')

                Venta.objects.create(
                    folio=str(folio).strip(),
                    fecha=fecha_final,
                    cliente=cliente,
                    sucursal=sucursal,
                    vendedor=vendedor,
                    metodo_pago=metodo_pago,
                    subtotal=Decimal(str(subtotal or 0)),
                    impuesto=Decimal(str(impuesto or 0)),
                    total=Decimal(str(total or 0)),
                )

                filas_importadas += 1

            except Exception as e:
                errores.append(f"Fila {idx}: {str(e)}")

        return JsonResponse({
            'ok': True,
            'mensaje': 'Importación finalizada.',
            'filas_importadas': filas_importadas,
            'filas_omitidas': filas_omitidas,
            'errores': errores[:20]
        })

    except Exception as e:
        return JsonResponse({
            'ok': False,
            'mensaje': f'Error al procesar el archivo: {str(e)}'
        }, status=500)


# =========================================================
# DASHBOARD COMPARATIVO
# =========================================================

@login_required
def dashboard_comparativo(request):
    moneda = request.GET.get('moneda', 'MXN').strip()

    comparativo_categorias = (
        DetalleVenta.objects
        .values('producto__categoria__nombre')
        .annotate(total=Sum('subtotal'))
        .order_by('-total')
    )

    comparativo_ciudades = (
        Venta.objects
        .values('sucursal__ciudad')
        .annotate(total=Sum('total'))
        .order_by('-total')
    )

    comparativo_metodos = (
        Venta.objects
        .values('metodo_pago__nombre')
        .annotate(total=Sum('total'))
        .order_by('-total')
    )

    return render(request, 'dashboard/comparativo.html', {
        'comparativo_categorias': comparativo_categorias,
        'comparativo_ciudades': comparativo_ciudades,
        'comparativo_metodos': comparativo_metodos,
        'moneda': moneda,
    })


# =========================================================
# CAMBIO DE MONEDA SIMULADO
# =========================================================

def convertir_monto(monto, moneda_origen, moneda_destino):
    """
    Conversión simple simulada entre monedas.
    """
    tasas_base_mxn = {
        'MXN': Decimal('1.0'),
        'USD': Decimal('20.00'),
        'EUR': Decimal('22.22'),
    }

    monto = Decimal(str(monto))

    if moneda_origen not in tasas_base_mxn:
        raise ValueError(f"Moneda origen no soportada: {moneda_origen}")

    if moneda_destino not in tasas_base_mxn:
        raise ValueError(f"Moneda destino no soportada: {moneda_destino}")

    if moneda_origen == moneda_destino:
        return monto.quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)

    monto_en_mxn = monto * tasas_base_mxn[moneda_origen] if moneda_origen != 'MXN' else monto
    monto_convertido = monto_en_mxn / tasas_base_mxn[moneda_destino] if moneda_destino != 'MXN' else monto_en_mxn

    return monto_convertido.quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)

# =========================================================
#indicadores de mercado postgresql
# =========================================================

def guardar_indicador_mercado_si_no_existe(usd_mxn, inflacion, demanda, costo_insumos):
    """
    Guarda una captura diaria del mercado.
    Si ya existe una fila para hoy, no duplica.
    """
    hoy = date.today()

    existe = IndicadorMercado.objects.filter(fecha=hoy).exists()
    if not existe:
        IndicadorMercado.objects.create(
            usd_mxn=Decimal(str(usd_mxn)),
            inflacion=Decimal(str(inflacion)),
            demanda=int(demanda),
            costo_insumos=Decimal(str(costo_insumos)),
        )



# =========================================================
# MERCADO EN TIEMPO REAL (SIMULADO + IA LOCAL)
# =========================================================

@login_required
def mercado_tiempo_real(request):
    """
    Módulo de mercado con histórico en PostgreSQL + IA local.
    """

    # ---------------------------------------------------------
    # DATOS BASE DEL DÍA
    # Aquí luego podrás sustituir estos valores por APIs reales
    # ---------------------------------------------------------
    usd_mxn = Decimal('20.15')
    inflacion = Decimal('4.2')
    demanda = 85
    costo_insumos = Decimal('500')

    # ---------------------------------------------------------
    # GUARDAR HISTÓRICO DIARIO
    # ---------------------------------------------------------
    guardar_indicador_mercado_si_no_existe(
        usd_mxn=usd_mxn,
        inflacion=inflacion,
        demanda=demanda,
        costo_insumos=costo_insumos
    )

    # ---------------------------------------------------------
    # CONSULTAR HISTÓRICO
    # ---------------------------------------------------------
    historico = IndicadorMercado.objects.order_by('fecha')

    tendencia_labels = [item.fecha.strftime('%d/%m') for item in historico]
    tendencia_valores = [float(item.demanda) for item in historico]

    # ---------------------------------------------------------
    # KPI ACTUALES
    # ---------------------------------------------------------
    indicadores = [
        {
            'titulo': 'USD/MXN',
            'valor': f'{usd_mxn}',
            'variacion': '+0.5%',
            'tipo': 'sube',
            'descripcion': 'Ligera presión cambiaria.'
        },
        {
            'titulo': 'Inflación anual',
            'valor': f'{inflacion}%',
            'variacion': '-0.1%',
            'tipo': 'baja',
            'descripcion': 'Señal de estabilización moderada.'
        },
        {
            'titulo': 'Índice de demanda',
            'valor': f'{demanda}',
            'variacion': '+2%',
            'tipo': 'sube',
            'descripcion': 'La demanda del sector muestra crecimiento.'
        },
        {
            'titulo': 'Costo de insumos',
            'valor': f'${costo_insumos}',
            'variacion': '+3%',
            'tipo': 'sube',
            'descripcion': 'Incremento en costos operativos externos.'
        },
    ]

    señales_mercado = [
        {
            'factor': 'Demanda',
            'estado': 'Alta',
            'impacto': 'Alto',
            'detalle': 'Crecimiento sostenido'
        },
        {
            'factor': 'Tipo de cambio',
            'estado': 'Volátil',
            'impacto': 'Medio',
            'detalle': 'Riesgo en importaciones'
        },
        {
            'factor': 'Costos',
            'estado': 'En alza',
            'impacto': 'Medio',
            'detalle': 'Presión en márgenes'
        },
        {
            'factor': 'Competencia',
            'estado': 'Intensa',
            'impacto': 'Alto',
            'detalle': 'Guerra de precios'
        },
        {
            'factor': 'Regulación',
            'estado': 'Incierta',
            'impacto': 'Medio',
            'detalle': 'Posibles cambios fiscales'
        },
        {
            'factor': 'Tendencias de consumo',
            'estado': 'Cambiante',
            'impacto': 'Alto',
            'detalle': 'Preferencias volátiles'
        },
    ]

    contexto_competitivo = [
        "Mercado en expansión moderada.",
        "Competencia activa en promociones.",
        "Aumento en costos operativos.",
    ]

    observaciones_estrategicas = [
        "Momento favorable para crecimiento.",
        "Riesgo en margen por insumos.",
        "Conviene optimizar costos.",
    ]

    resumen_ejecutivo = (
        "El entorno externo presenta una demanda en crecimiento, acompañada de presión moderada "
        "en costos y volatilidad cambiaria. La lectura estratégica sugiere aprovechar el impulso "
        "comercial del mercado, manteniendo control sobre márgenes, abastecimiento y respuesta competitiva."
    )

    # ---------------------------------------------------------
    # IA LOCAL
    # ---------------------------------------------------------
    indicadores_ia = {
        "usd_mxn": str(usd_mxn),
        "inflacion": f"{inflacion}%",
        "demanda": str(demanda),
        "costos": f"${costo_insumos}",
        "senales": [
            "Demanda en crecimiento",
            "Presión en costos",
            "Competencia activa",
            "Tipo de cambio volátil"
        ]
    }

    resumen_ia = generar_lectura_mercado_local(indicadores_ia)

    context = {
        'indicadores': indicadores,
        'resumen_ia': resumen_ia,
        'resumen_ejecutivo': resumen_ejecutivo,
        'tendencia_labels_json': json.dumps(tendencia_labels, ensure_ascii=False),
        'tendencia_valores_json': json.dumps(tendencia_valores, ensure_ascii=False),
        'señales_mercado': señales_mercado,
        'contexto_competitivo': contexto_competitivo,
        'observaciones_estrategicas': observaciones_estrategicas,
        'historico': historico,
    }

    return render(request, 'dashboard/mercado.html', context)

# =========================================================
#Ollama
# =========================================================
def generar_lectura_mercado_local(resumen_datos):
    """
    Usa Ollama local para generar una interpretación ejecutiva del mercado.
    """

    prompt = f"""
    Actúa como un analista senior de negocios.

    Analiza el siguiente contexto de mercado:

    Tipo de cambio USD/MXN: {resumen_datos['usd_mxn']}
    Inflación: {resumen_datos['inflacion']}
    Índice de demanda: {resumen_datos['demanda']}
    Costo de insumos: {resumen_datos['costos']}

    Señales detectadas:
    {", ".join(resumen_datos['senales'])}

    Genera:

    1. Resumen ejecutivo (máximo 4 líneas)
    2. 2 riesgos
    3. 2 oportunidades
    4. 1 recomendación estratégica clara

    Responde en texto claro, profesional y directo.
    """

    try:
        response = requests.post(
            "http://localhost:11434/api/generate",
            json={
                "model": "llama3.2",  # puedes cambiar a phi si quieres más rápido
                "prompt": prompt,
                "stream": False
            },
            timeout=120
        )

        data = response.json()
        return data.get("response", "No se pudo generar el análisis.")

    except Exception as e:
        return f"Error generando análisis con IA local: {str(e)}"