from datetime import datetime, timedelta
from decimal import Decimal, ROUND_HALF_UP
import json

from django.contrib.auth.decorators import login_required
from django.db.models import Sum, Count, Avg, Max, Min
from django.db.models.functions import ExtractYear, ExtractMonth
from django.http import HttpResponse, JsonResponse
from django.shortcuts import render
from openpyxl import Workbook

from catalogos.models import Cliente, Vendedor
from ventas.models import Venta, DetalleVenta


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

    # Clientes compatibles: aplicamos fecha + vendedores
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

    # Vendedores compatibles: aplicamos fecha + clientes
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
# MERCADO EN TIEMPO REAL (SIMULADO)
# =========================================================
@login_required
def mercado_tiempo_real(request):
    datos_mercado = []
    return render(request, 'dashboard/mercado.html', {'datos_mercado': datos_mercado})