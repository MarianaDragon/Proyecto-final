from datetime import datetime, timedelta
from decimal import Decimal, ROUND_HALF_UP
import json
import re

from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.db.models import Sum, Count, Avg, Max
from django.db.models.functions import ExtractYear, ExtractMonth
from django.http import HttpResponse, JsonResponse
from django.shortcuts import render, redirect
from openpyxl import Workbook

from catalogos.models import Cliente, Vendedor
from ventas.models import Venta, DetalleVenta
from django.utils import timezone


# =========================================================
# FUNCIONES AUXILIARES
# =========================================================

def aplicar_filtros_ventas(queryset, fecha_inicio='', fecha_fin='', cliente_id='', vendedor_id=''):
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
    if not total:
        return Decimal('0')
    return (parte / total) * Decimal('100')


def convertir_monto(monto, moneda_origen, moneda_destino):
    tasas_base_mxn = {
        'MXN': Decimal('1.0'),
        'USD': Decimal('20.00'),
        'EUR': Decimal('22.22'),
    }

    monto = Decimal(str(monto or 0))

    if moneda_origen not in tasas_base_mxn:
        raise ValueError(f"Moneda origen no soportada: {moneda_origen}")

    if moneda_destino not in tasas_base_mxn:
        raise ValueError(f"Moneda destino no soportada: {moneda_destino}")

    if moneda_origen == moneda_destino:
        return monto.quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)

    monto_en_mxn = monto * tasas_base_mxn[moneda_origen] if moneda_origen != 'MXN' else monto
    monto_convertido = monto_en_mxn / tasas_base_mxn[moneda_destino] if moneda_destino != 'MXN' else monto_en_mxn

    return monto_convertido.quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)


def calcular_salud_comercial(diagnosticos):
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
# DASHBOARD PRINCIPAL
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
    vendedores = Vendedor.objects.all().order_by('nombre')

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
    fecha_inicio = request.GET.get('fecha_inicio', '')
    fecha_fin = request.GET.get('fecha_fin', '')
    cliente_id = request.GET.get('cliente', '')
    vendedor_id = request.GET.get('vendedor', '')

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
# DASHBOARD COMPARATIVO
# =========================================================

@login_required
def dashboard_comparativo(request):
    moneda = request.GET.get('moneda', 'MXN').strip()

    comparativo_categorias_raw = (
        DetalleVenta.objects
        .values('producto__categoria__nombre')
        .annotate(total=Sum('subtotal'))
        .order_by('-total')
    )

    comparativo_ciudades_raw = (
        Venta.objects
        .values('sucursal__ciudad')
        .annotate(total=Sum('total'))
        .order_by('-total')
    )

    comparativo_metodos_raw = (
        Venta.objects
        .values('metodo_pago__nombre')
        .annotate(total=Sum('total'))
        .order_by('-total')
    )

    comparativo_categorias = [
        {
            'producto__categoria__nombre': row['producto__categoria__nombre'],
            'total': convertir_monto(row['total'] or 0, 'MXN', moneda)
        }
        for row in comparativo_categorias_raw
    ]

    comparativo_ciudades = [
        {
            'sucursal__ciudad': row['sucursal__ciudad'],
            'total': convertir_monto(row['total'] or 0, 'MXN', moneda)
        }
        for row in comparativo_ciudades_raw
    ]

    comparativo_metodos = [
        {
            'metodo_pago__nombre': row['metodo_pago__nombre'],
            'total': convertir_monto(row['total'] or 0, 'MXN', moneda)
        }
        for row in comparativo_metodos_raw
    ]

    return render(request, 'dashboard/comparativo.html', {
        'comparativo_categorias': comparativo_categorias,
        'comparativo_ciudades': comparativo_ciudades,
        'comparativo_metodos': comparativo_metodos,
        'moneda': moneda,
    })


# =========================================================
# MERCADO EN TIEMPO REAL
# =========================================================

@login_required
def mercado_tiempo_real(request):
    hoy = timezone.now()
    hace_30 = hoy - timedelta(days=30)
    hace_60 = hoy - timedelta(days=60)

    ventas_30 = Venta.objects.filter(fecha__gte=hace_30)
    ventas_previas = Venta.objects.filter(fecha__gte=hace_60, fecha__lt=hace_30)

    total_actual = ventas_30.aggregate(total=Sum('total'))['total'] or Decimal('0')
    cantidad_actual = ventas_30.aggregate(cantidad=Count('id'))['cantidad'] or 0
    ticket_promedio = ventas_30.aggregate(promedio=Avg('total'))['promedio'] or Decimal('0')
    total_previo = ventas_previas.aggregate(total=Sum('total'))['total'] or Decimal('0')

    variacion = Decimal('0')
    if total_previo > 0:
        variacion = ((total_actual - total_previo) / total_previo) * Decimal('100')

    top_categorias = (
        DetalleVenta.objects
        .filter(venta__fecha__gte=hace_30)
        .values('producto__categoria__nombre')
        .annotate(total_vendido=Sum('subtotal'), unidades=Sum('cantidad'))
        .order_by('-total_vendido')[:5]
    )

    top_sucursales = (
        Venta.objects
        .filter(fecha__gte=hace_30)
        .values('sucursal__nombre', 'sucursal__ciudad')
        .annotate(total_vendido=Sum('total'), operaciones=Count('id'))
        .order_by('-total_vendido')[:5]
    )

    top_vendedores = (
        Venta.objects
        .filter(fecha__gte=hace_30)
        .values('vendedor__nombre')
        .annotate(total_vendido=Sum('total'), operaciones=Count('id'))
        .order_by('-total_vendido')[:5]
    )

    metodos_pago = (
        Venta.objects
        .filter(fecha__gte=hace_30)
        .values('metodo_pago__nombre')
        .annotate(total_vendido=Sum('total'), operaciones=Count('id'))
        .order_by('-total_vendido')[:5]
    )

    observaciones = []

    if cantidad_actual == 0:
        observaciones.append("No hay ventas recientes en los últimos 30 días.")
    else:
        if variacion > 10:
            observaciones.append(f"Las ventas muestran un crecimiento de {variacion:.2f}% frente al periodo anterior.")
        elif variacion < -10:
            observaciones.append(f"Se detecta una caída de {abs(variacion):.2f}% frente al periodo anterior.")
        else:
            observaciones.append(f"El comportamiento comercial es estable con una variación de {variacion:.2f}%.")

        if top_categorias:
            observaciones.append(f"La categoría líder es {top_categorias[0]['producto__categoria__nombre']}.")
        if top_sucursales:
            observaciones.append(f"La sucursal con mayor resultado es {top_sucursales[0]['sucursal__nombre']}.")
        if metodos_pago:
            observaciones.append(f"El método de pago dominante es {metodos_pago[0]['metodo_pago__nombre']}.")

    context = {
        'total_actual': total_actual,
        'cantidad_actual': cantidad_actual,
        'ticket_promedio': ticket_promedio,
        'variacion': variacion,
        'top_categorias': top_categorias,
        'top_sucursales': top_sucursales,
        'top_vendedores': top_vendedores,
        'metodos_pago': metodos_pago,
        'observaciones': observaciones,
    }

    return render(request, 'dashboard/mercado.html', context)


# =========================================================
# ANALÍTICA PROFESIONAL
# =========================================================

@login_required
def analitica(request):
    fecha_inicio = request.GET.get('fecha_inicio', '')
    fecha_fin = request.GET.get('fecha_fin', '')
    clientes_ids = request.GET.getlist('clientes')
    vendedores_ids = request.GET.getlist('vendedores')
    moneda = request.GET.get('moneda', 'MXN').strip()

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

    clientes = Cliente.objects.all().order_by('nombre')[:3000]
    vendedores = Vendedor.objects.all().order_by('nombre')

    total_ventas_mxn = ventas.aggregate(total=Sum('total'))['total'] or Decimal('0')
    total_operaciones = ventas.count()
    ticket_promedio_mxn = ventas.aggregate(promedio=Avg('total'))['promedio'] or Decimal('0')
    venta_maxima_mxn = ventas.aggregate(maximo=Max('total'))['maximo'] or Decimal('0')
    total_productos = detalles.aggregate(total=Sum('cantidad'))['total'] or 0

    total_ventas = convertir_monto(total_ventas_mxn, 'MXN', moneda)
    ticket_promedio = convertir_monto(ticket_promedio_mxn, 'MXN', moneda)
    venta_maxima = convertir_monto(venta_maxima_mxn, 'MXN', moneda)

    ventas_por_mes_raw = list(
        ventas.annotate(anio=ExtractYear('fecha'), mes=ExtractMonth('fecha'))
        .values('anio', 'mes')
        .annotate(total=Sum('total'), operaciones=Count('id'))
        .order_by('anio', 'mes')
    )

    ventas_por_mes = []
    labels_mes = []
    data_mes = []

    for item in ventas_por_mes_raw:
        total_convertido = convertir_monto(item['total'] or 0, 'MXN', moneda)
        ventas_por_mes.append({
            'anio': item['anio'],
            'mes': item['mes'],
            'total': total_convertido,
            'operaciones': item['operaciones'],
        })
        labels_mes.append(f"{item['mes']:02d}/{item['anio']}")
        data_mes.append(float(total_convertido))

    categorias_raw = list(
        detalles.values('producto__categoria__nombre')
        .annotate(total=Sum('subtotal'), unidades=Sum('cantidad'))
        .order_by('-total')[:8]
    )

    categorias = []
    for row in categorias_raw:
        categorias.append({
            'producto__categoria__nombre': row['producto__categoria__nombre'],
            'total': convertir_monto(row['total'] or 0, 'MXN', moneda),
            'unidades': row['unidades'] or 0,
        })

    ranking_vendedores_raw = list(
        ventas.values('vendedor__nombre')
        .annotate(total=Sum('total'), operaciones=Count('id'))
        .order_by('-total')[:8]
    )

    ranking_vendedores = []
    for row in ranking_vendedores_raw:
        ranking_vendedores.append({
            'vendedor__nombre': row['vendedor__nombre'],
            'total': convertir_monto(row['total'] or 0, 'MXN', moneda),
            'operaciones': row['operaciones'] or 0,
        })

    sucursales_raw = list(
        ventas.values('sucursal__nombre', 'sucursal__ciudad')
        .annotate(total=Sum('total'), operaciones=Count('id'))
        .order_by('-total')[:8]
    )

    sucursales = []
    for row in sucursales_raw:
        sucursales.append({
            'sucursal__nombre': row['sucursal__nombre'],
            'sucursal__ciudad': row['sucursal__ciudad'],
            'total': convertir_monto(row['total'] or 0, 'MXN', moneda),
            'operaciones': row['operaciones'] or 0,
        })

    metodos_raw = list(
        ventas.values('metodo_pago__nombre')
        .annotate(total=Sum('total'), operaciones=Count('id'))
        .order_by('-total')
    )

    metodos = []
    for row in metodos_raw:
        metodos.append({
            'metodo_pago__nombre': row['metodo_pago__nombre'],
            'total': convertir_monto(row['total'] or 0, 'MXN', moneda),
            'operaciones': row['operaciones'] or 0,
        })

    categoria_lider = categorias[0]['producto__categoria__nombre'] if categorias else 'Sin datos'
    vendedor_lider = ranking_vendedores[0]['vendedor__nombre'] if ranking_vendedores else 'Sin datos'
    sucursal_lider = sucursales[0]['sucursal__nombre'] if sucursales else 'Sin datos'
    metodo_lider = metodos[0]['metodo_pago__nombre'] if metodos else 'Sin datos'

    insights = []
    recomendaciones = []

    if total_operaciones == 0:
        insights.append("No existen ventas en el rango seleccionado, por lo que no se puede construir analítica significativa.")
        recomendaciones.append("Amplía el rango de fechas o revisa si los filtros seleccionados dejan sin datos al sistema.")
    else:
        insights.append(
            f"Se registran ventas por {moneda} {total_ventas:,.2f} con {total_operaciones:,} operaciones y ticket promedio de {moneda} {ticket_promedio:,.2f}."
        )
        insights.append(
            f"La categoría líder es {categoria_lider}, el vendedor con mejor desempeño es {vendedor_lider} y la sucursal más fuerte es {sucursal_lider}."
        )
        insights.append(
            f"El método de pago dominante es {metodo_lider}, útil para interpretar comportamiento de cobro y preferencia del cliente."
        )

        if len(ventas_por_mes) >= 2:
            primer_total = Decimal(str(ventas_por_mes[0]['total']))
            ultimo_total = Decimal(str(ventas_por_mes[-1]['total']))
            if primer_total > 0:
                variacion = ((ultimo_total - primer_total) / primer_total) * Decimal('100')
                if variacion > 10:
                    insights.append(f"La tendencia temporal muestra crecimiento de {variacion:.2f}% entre el primer y el último periodo visible.")
                elif variacion < -10:
                    insights.append(f"La tendencia temporal muestra una caída de {abs(variacion):.2f}% entre el primer y el último periodo visible.")
                else:
                    insights.append(f"La tendencia temporal se mantiene estable con una variación de {variacion:.2f}%.")

        recomendaciones.append("Fortalecer la categoría líder con campañas específicas, bundles o mayor visibilidad.")
        recomendaciones.append("Replicar prácticas del vendedor líder en el resto del equipo comercial.")
        recomendaciones.append("Analizar sucursales rezagadas para detectar brechas operativas y comerciales.")
        recomendaciones.append("Usar el comportamiento mensual para anticipar estacionalidad y ajustar metas.")

    context = {
        'fecha_inicio': fecha_inicio,
        'fecha_fin': fecha_fin,
        'filtro_clientes': clientes_ids,
        'filtro_vendedores': vendedores_ids,
        'clientes': clientes,
        'vendedores': vendedores,
        'moneda': moneda,

        'total_ventas': total_ventas,
        'total_operaciones': total_operaciones,
        'ticket_promedio': ticket_promedio,
        'venta_maxima': venta_maxima,
        'total_productos': total_productos,

        'ventas_por_mes': ventas_por_mes,
        'categorias': categorias,
        'ranking_vendedores': ranking_vendedores,
        'sucursales': sucursales,
        'metodos': metodos,
        'insights': insights,
        'recomendaciones': recomendaciones,

        'labels_mes': json.dumps(labels_mes),
        'data_mes': json.dumps(data_mes),
    }

    return render(request, 'dashboard/analitica.html', context)


# =========================================================
# ASISTENTE EJECUTIVO LOCAL
# =========================================================

def _texto_normalizado(texto):
    texto = (texto or '').strip().lower()
    reemplazos = {
        'á': 'a', 'é': 'e', 'í': 'i', 'ó': 'o', 'ú': 'u',
        'ñ': 'n'
    }
    for a, b in reemplazos.items():
        texto = texto.replace(a, b)
    return texto


def _ventas_base_periodo(periodo='30d'):
    hoy = timezone.now()
    if periodo == '90d':
        inicio = hoy - timedelta(days=90)
    elif periodo == '365d':
        inicio = hoy - timedelta(days=365)
    else:
        inicio = hoy - timedelta(days=30)
    return Venta.objects.filter(fecha__gte=inicio)


def _diagnostico_empresa(periodo='30d'):
    ventas = _ventas_base_periodo(periodo).select_related(
        'cliente', 'sucursal', 'vendedor', 'metodo_pago'
    )
    detalles = DetalleVenta.objects.filter(venta__in=ventas).select_related(
        'producto', 'producto__categoria'
    )

    total = ventas.aggregate(total=Sum('total'))['total'] or Decimal('0')
    operaciones = ventas.count()
    ticket = ventas.aggregate(prom=Avg('total'))['prom'] or Decimal('0')

    mejor_vendedor = (
        ventas.values('vendedor__nombre')
        .annotate(total=Sum('total'))
        .order_by('-total')
        .first()
    )

    mejor_categoria = (
        detalles.values('producto__categoria__nombre')
        .annotate(total=Sum('subtotal'))
        .order_by('-total')
        .first()
    )

    mejor_sucursal = (
        ventas.values('sucursal__nombre')
        .annotate(total=Sum('total'))
        .order_by('-total')
        .first()
    )

    metodo = (
        ventas.values('metodo_pago__nombre')
        .annotate(total=Sum('total'))
        .order_by('-total')
        .first()
    )

    if operaciones == 0:
        return {
            'titulo': 'Situación general de la empresa',
            'respuesta': (
                "No se detectan ventas en el periodo analizado. "
                "La prioridad inmediata es validar carga de datos, operación comercial y consistencia del registro."
            ),
            'recomendaciones': [
                "Verificar si existen ventas registradas en el rango consultado.",
                "Revisar si los filtros o fechas están dejando fuera la operación real.",
                "Asegurar que las capturas e importaciones estén funcionando correctamente."
            ]
        }

    vendedor_txt = mejor_vendedor['vendedor__nombre'] if mejor_vendedor else 'Sin datos'
    categoria_txt = mejor_categoria['producto__categoria__nombre'] if mejor_categoria else 'Sin datos'
    sucursal_txt = mejor_sucursal['sucursal__nombre'] if mejor_sucursal else 'Sin datos'
    metodo_txt = metodo['metodo_pago__nombre'] if metodo else 'Sin datos'

    respuesta = (
        f"En el periodo analizado, la empresa registra ${total:,.2f} en ventas, "
        f"{operaciones:,} operaciones y un ticket promedio de ${ticket:,.2f}. "
        f"El mejor vendedor es {vendedor_txt}, la categoría líder es {categoria_txt}, "
        f"la sucursal con mayor desempeño es {sucursal_txt} y el método de pago dominante es {metodo_txt}."
    )

    recomendaciones = [
        f"Fortalecer la categoría líder ({categoria_txt}) con campañas, promoción o mayor disponibilidad.",
        f"Replicar prácticas comerciales del vendedor destacado ({vendedor_txt}) en el resto del equipo.",
        f"Revisar desempeño de sucursales no líderes frente a {sucursal_txt} para detectar brechas operativas.",
        f"Usar el método de pago dominante ({metodo_txt}) para optimizar cobranza y experiencia del cliente."
    ]

    return {
        'titulo': 'Situación general de la empresa',
        'respuesta': respuesta,
        'recomendaciones': recomendaciones
    }


def _analisis_ejecutivo_empresa(periodo='30d'):
    actual = _ventas_base_periodo(periodo)
    hoy = timezone.now()

    if periodo == '90d':
        delta = 90
    elif periodo == '365d':
        delta = 365
    else:
        delta = 30

    anterior_inicio = hoy - timedelta(days=delta * 2)
    anterior_fin = hoy - timedelta(days=delta)
    anterior = Venta.objects.filter(fecha__gte=anterior_inicio, fecha__lt=anterior_fin)

    total_actual = actual.aggregate(total=Sum('total'))['total'] or Decimal('0')
    total_anterior = anterior.aggregate(total=Sum('total'))['total'] or Decimal('0')

    variacion = Decimal('0')
    if total_anterior > 0:
        variacion = ((total_actual - total_anterior) / total_anterior) * Decimal('100')

    base = _diagnostico_empresa(periodo)
    recomendaciones = list(base['recomendaciones'])

    if total_anterior > 0:
        if variacion > 10:
            resumen = f"{base['respuesta']} Frente al periodo anterior, la empresa muestra crecimiento de {variacion:.2f}%."
            recomendaciones.insert(0, "Consolidar el crecimiento actual antes de escalar gasto operativo o promocional.")
        elif variacion < -10:
            resumen = f"{base['respuesta']} Frente al periodo anterior, la empresa presenta una caída de {abs(variacion):.2f}%."
            recomendaciones.insert(0, "Atender de inmediato la caída mediante revisión de categorías, vendedores y sucursales rezagadas.")
        else:
            resumen = f"{base['respuesta']} Frente al periodo anterior, el comportamiento se mantiene estable con una variación de {variacion:.2f}%."
            recomendaciones.insert(0, "Aprovechar la estabilidad para optimizar eficiencia, ticket promedio y conversión comercial.")
    else:
        resumen = f"{base['respuesta']} No existe un periodo anterior comparable con ventas registradas."
        recomendaciones.insert(0, "Construir una línea base histórica mínima para comparar evolución y desempeño.")

    return {
        'titulo': 'Análisis ejecutivo y recomendaciones',
        'respuesta': resumen,
        'recomendaciones': recomendaciones
    }


def _mejor_vendedor_local():
    dato = (
        Venta.objects.values('vendedor__nombre')
        .annotate(total=Sum('total'), operaciones=Count('id'))
        .order_by('-total')
        .first()
    )
    if not dato:
        return "No hay ventas registradas para identificar al mejor vendedor."
    return (
        f"El mejor vendedor es {dato['vendedor__nombre']}, con ${dato['total']:,.2f} "
        f"en {dato['operaciones']} operaciones."
    )


def _resumen_general_local():
    ventas = Venta.objects.all()
    total = ventas.aggregate(total=Sum('total'))['total'] or Decimal('0')
    operaciones = ventas.count()
    ticket = ventas.aggregate(prom=Avg('total'))['prom'] or Decimal('0')
    return (
        f"Resumen general: ${total:,.2f} en ventas acumuladas, {operaciones:,} operaciones "
        f"y ticket promedio de ${ticket:,.2f}."
    )


def _buscar_cliente_unico(nombre):
    if not nombre:
        return None, "No indicaste el nombre del cliente."

    clientes = Cliente.objects.filter(nombre__icontains=nombre).order_by('nombre')
    if not clientes.exists():
        return None, f"No encontré clientes que coincidan con '{nombre}'."
    if clientes.count() > 1:
        sugerencias = ", ".join(clientes.values_list('nombre', flat=True)[:5])
        return None, f"Encontré varias coincidencias: {sugerencias}. Especifica mejor el nombre."
    return clientes.first(), None


def _interpretar_consulta_local(texto):
    t = _texto_normalizado(texto)

    if not t:
        return {'accion': 'vacia'}

    if (
        'situacion de la empresa' in t or
        'estado de la empresa' in t or
        'como va la empresa' in t or
        'dime la situacion' in t
    ):
        return {'accion': 'diagnostico_empresa', 'periodo': '30d'}

    if (
        'analiza la situacion de la empresa' in t or
        'analiza la empresa' in t or
        'recomiendame acciones' in t or
        'analiza la situacion de la empresa y recomiendame acciones concretas' in t
    ):
        return {'accion': 'analisis_ejecutivo', 'periodo': '30d'}

    if 'abre comparativo' in t or 'ir a comparativo' in t or t == 'comparativo':
        return {'accion': 'abrir_comparativo'}

    if 'abre mercado' in t or 'ir a mercado' in t or t == 'mercado':
        return {'accion': 'abrir_mercado'}

    if 'abre analitica' in t or 'ir a analitica' in t or t == 'analitica':
        return {'accion': 'abrir_analitica'}

    if 'exporta ventas' in t or 'exportar ventas' in t or 'descarga ventas' in t:
        return {'accion': 'exportar_ventas'}

    if 'mejor vendedor' in t or 'quien vende mas' in t or 'top vendedor' in t:
        return {'accion': 'mejor_vendedor'}

    if 'resumen general' in t or 'resumen ejecutivo' in t:
        return {'accion': 'resumen_general'}

    m = re.search(r'crear cliente\s+(.+)', t)
    if m:
        return {'accion': 'crear_cliente', 'nombre': m.group(1).strip()}

    m = re.search(r'desactivar cliente\s+(.+)', t)
    if m:
        return {'accion': 'desactivar_cliente', 'nombre': m.group(1).strip()}

    m = re.search(r'activar cliente\s+(.+)', t)
    if m:
        return {'accion': 'activar_cliente', 'nombre': m.group(1).strip()}

    return {'accion': 'desconocida'}


@login_required
def asistente_inicio(request):
    respuesta = request.session.pop('asistente_respuesta', '')
    titulo = request.session.pop('asistente_titulo', 'Asistente ejecutivo local')
    recomendaciones = request.session.pop('asistente_recomendaciones', [])
    confirmacion_pendiente = request.session.get('accion_pendiente')

    return render(request, 'dashboard/asistente_inicio.html', {
        'respuesta': respuesta,
        'titulo_respuesta': titulo,
        'recomendaciones': recomendaciones,
        'confirmacion_pendiente': confirmacion_pendiente,
    })


@login_required
def asistente_ejecutar(request):
    if request.method != 'POST':
        return redirect('asistente_inicio')

    consulta = request.POST.get('consulta', '').strip()
    interpretacion = _interpretar_consulta_local(consulta)
    accion = interpretacion.get('accion')

    if accion == 'vacia':
        request.session['asistente_titulo'] = 'Asistente ejecutivo local'
        request.session['asistente_respuesta'] = "Escribe una consulta o instrucción para comenzar."
        request.session['asistente_recomendaciones'] = []
        return redirect('asistente_inicio')

    if accion == 'desconocida':
        request.session['asistente_titulo'] = 'Consulta no reconocida'
        request.session['asistente_respuesta'] = (
            "No identifiqué la intención. Prueba con frases como: "
            "'Dime la situación de la empresa', "
            "'Analiza la situación de la empresa y recomiéndame acciones concretas', "
            "'exportar ventas', 'abre comparativo', 'mejor vendedor', "
            "'crear cliente Nombre', 'desactivar cliente Nombre'."
        )
        request.session['asistente_recomendaciones'] = []
        return redirect('asistente_inicio')

    if accion == 'abrir_comparativo':
        return redirect('comparativo')

    if accion == 'abrir_mercado':
        return redirect('mercado_tiempo_real')

    if accion == 'abrir_analitica':
        return redirect('analitica')

    if accion == 'exportar_ventas':
        return redirect('exportar_ventas_excel')

    if accion == 'resumen_general':
        request.session['asistente_titulo'] = 'Resumen general'
        request.session['asistente_respuesta'] = _resumen_general_local()
        request.session['asistente_recomendaciones'] = []
        return redirect('asistente_inicio')

    if accion == 'mejor_vendedor':
        request.session['asistente_titulo'] = 'Desempeño comercial'
        request.session['asistente_respuesta'] = _mejor_vendedor_local()
        request.session['asistente_recomendaciones'] = []
        return redirect('asistente_inicio')

    if accion == 'diagnostico_empresa':
        data = _diagnostico_empresa(interpretacion.get('periodo', '30d'))
        request.session['asistente_titulo'] = data['titulo']
        request.session['asistente_respuesta'] = data['respuesta']
        request.session['asistente_recomendaciones'] = data['recomendaciones']
        return redirect('asistente_inicio')

    if accion == 'analisis_ejecutivo':
        data = _analisis_ejecutivo_empresa(interpretacion.get('periodo', '30d'))
        request.session['asistente_titulo'] = data['titulo']
        request.session['asistente_respuesta'] = data['respuesta']
        request.session['asistente_recomendaciones'] = data['recomendaciones']
        return redirect('asistente_inicio')

    if accion == 'crear_cliente':
        nombre = interpretacion.get('nombre', '').strip()
        if not nombre:
            request.session['asistente_titulo'] = 'Creación de cliente'
            request.session['asistente_respuesta'] = "Indica el nombre del cliente que deseas crear."
            request.session['asistente_recomendaciones'] = []
            return redirect('asistente_inicio')

        cliente = Cliente.objects.create(nombre=nombre, activo=True)
        request.session['asistente_titulo'] = 'Creación de cliente'
        request.session['asistente_respuesta'] = f"El cliente '{cliente.nombre}' fue creado correctamente."
        request.session['asistente_recomendaciones'] = []
        return redirect('asistente_inicio')

    if accion in ['desactivar_cliente', 'activar_cliente']:
        cliente, error = _buscar_cliente_unico(interpretacion.get('nombre', '').strip())

        if error:
            request.session['asistente_titulo'] = 'Acción sobre cliente'
            request.session['asistente_respuesta'] = error
            request.session['asistente_recomendaciones'] = []
            return redirect('asistente_inicio')

        request.session['accion_pendiente'] = {
            'accion': accion,
            'cliente_id': cliente.id,
            'cliente_nombre': cliente.nombre,
        }

        verbo = 'desactivar' if accion == 'desactivar_cliente' else 'activar'
        request.session['asistente_titulo'] = 'Confirmación requerida'
        request.session['asistente_respuesta'] = f"¿Deseas {verbo} al cliente '{cliente.nombre}'?"
        request.session['asistente_recomendaciones'] = []
        return redirect('asistente_inicio')

    request.session['asistente_titulo'] = 'Acción no implementada'
    request.session['asistente_respuesta'] = "La intención fue detectada, pero todavía no está implementada."
    request.session['asistente_recomendaciones'] = []
    return redirect('asistente_inicio')


@login_required
def asistente_confirmar(request):
    if request.method != 'POST':
        return redirect('asistente_inicio')

    decision = request.POST.get('decision', '').strip().lower()
    pendiente = request.session.get('accion_pendiente')

    if not pendiente:
        request.session['asistente_titulo'] = 'Confirmación'
        request.session['asistente_respuesta'] = "No hay ninguna acción pendiente por confirmar."
        request.session['asistente_recomendaciones'] = []
        return redirect('asistente_inicio')

    if decision == 'cancelar':
        request.session.pop('accion_pendiente', None)
        request.session['asistente_titulo'] = 'Confirmación'
        request.session['asistente_respuesta'] = "La acción fue cancelada."
        request.session['asistente_recomendaciones'] = []
        return redirect('asistente_inicio')

    try:
        cliente = Cliente.objects.get(id=pendiente['cliente_id'])
    except Cliente.DoesNotExist:
        request.session.pop('accion_pendiente', None)
        request.session['asistente_titulo'] = 'Confirmación'
        request.session['asistente_respuesta'] = "El cliente ya no existe."
        request.session['asistente_recomendaciones'] = []
        return redirect('asistente_inicio')

    if pendiente['accion'] == 'desactivar_cliente':
        cliente.activo = False
        cliente.save(update_fields=['activo'])
        mensaje = f"El cliente '{cliente.nombre}' fue desactivado correctamente."
    elif pendiente['accion'] == 'activar_cliente':
        cliente.activo = True
        cliente.save(update_fields=['activo'])
        mensaje = f"El cliente '{cliente.nombre}' fue activado correctamente."
    else:
        mensaje = "La acción pendiente no es válida."

    request.session.pop('accion_pendiente', None)
    request.session['asistente_titulo'] = 'Acción ejecutada'
    request.session['asistente_respuesta'] = mensaje
    request.session['asistente_recomendaciones'] = []
    return redirect('asistente_inicio')