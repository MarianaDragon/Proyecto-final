from decimal import Decimal
from datetime import datetime
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment
from openpyxl.utils import get_column_letter

from django.shortcuts import render, get_object_or_404, redirect
from django.db.models import Count, Sum, Q, Max
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.utils import timezone
from django.http import HttpResponse

from .models import Prospecto, NotaCRM, RecordatorioSeguimiento
from .forms import ProspectoForm
from catalogos.models import Cliente, Vendedor
from ventas.models import Venta


def _estilo_excel(ws, titulo="Reporte"):
    ws.merge_cells('A1:H1')
    ws['A1'] = titulo
    ws['A1'].font = Font(size=14, bold=True, color="FFFFFF")
    ws['A1'].fill = PatternFill("solid", fgColor="1F4E78")
    ws['A1'].alignment = Alignment(horizontal="center", vertical="center")


def _encabezado_excel(ws, row_num, headers):
    fill = PatternFill("solid", fgColor="D9EAF7")
    font = Font(bold=True)

    for col_num, header in enumerate(headers, start=1):
        cell = ws.cell(row=row_num, column=col_num, value=header)
        cell.font = font
        cell.fill = fill
        cell.alignment = Alignment(horizontal="center", vertical="center")


def _auto_width(ws):
    for col in ws.columns:
        max_length = 0
        column = col[0].column
        column_letter = get_column_letter(column)

        for cell in col:
            try:
                if cell.value:
                    max_length = max(max_length, len(str(cell.value)))
            except Exception:
                pass

        ws.column_dimensions[column_letter].width = min(max_length + 2, 30)


@login_required
def pipeline_prospectos(request):
    q = request.GET.get('q', '').strip()
    estatus = request.GET.get('estatus', '').strip()

    prospectos = Prospecto.objects.select_related('vendedor', 'sucursal', 'cliente').all()

    if q:
        prospectos = prospectos.filter(
            Q(nombre__icontains=q) |
            Q(empresa__icontains=q) |
            Q(correo__icontains=q) |
            Q(telefono__icontains=q) |
            Q(ciudad__icontains=q) |
            Q(estado__icontains=q)
        )

    if estatus:
        prospectos = prospectos.filter(estatus=estatus)

    resumen = {
        'nuevo': Prospecto.objects.filter(estatus='nuevo').count(),
        'contactado': Prospecto.objects.filter(estatus='contactado').count(),
        'interesado': Prospecto.objects.filter(estatus='interesado').count(),
        'propuesta': Prospecto.objects.filter(estatus='propuesta').count(),
        'cerrado': Prospecto.objects.filter(estatus='cerrado').count(),
        'perdido': Prospecto.objects.filter(estatus='perdido').count(),
    }

    return render(request, 'crm/pipeline_prospectos.html', {
        'prospectos': prospectos,
        'q': q,
        'estatus': estatus,
        'resumen': resumen,
        'estatus_opciones': Prospecto.ESTATUS_CHOICES,
    })


@login_required
def crear_prospecto(request):
    if request.method == 'POST':
        form = ProspectoForm(request.POST)
        if form.is_valid():
            form.save()
            messages.success(request, 'Prospecto creado correctamente.')
            return redirect('pipeline_prospectos')
    else:
        form = ProspectoForm()

    return render(request, 'crm/form_prospecto.html', {
        'form': form,
        'titulo': 'Nuevo prospecto'
    })


@login_required
def editar_prospecto(request, prospecto_id):
    prospecto = get_object_or_404(Prospecto, id=prospecto_id)

    if request.method == 'POST':
        form = ProspectoForm(request.POST, instance=prospecto)
        if form.is_valid():
            form.save()
            messages.success(request, 'Prospecto actualizado correctamente.')
            return redirect('detalle_prospecto', prospecto_id=prospecto.id)
    else:
        form = ProspectoForm(instance=prospecto)

    return render(request, 'crm/form_prospecto.html', {
        'form': form,
        'titulo': 'Editar prospecto',
        'prospecto': prospecto
    })


@login_required
def detalle_prospecto(request, prospecto_id):
    prospecto = get_object_or_404(
        Prospecto.objects.select_related('vendedor', 'sucursal', 'cliente'),
        id=prospecto_id
    )

    notas = prospecto.notas.select_related('vendedor').all()
    recordatorios = prospecto.recordatorios.select_related('vendedor').all()

    return render(request, 'crm/detalle_prospecto.html', {
        'prospecto': prospecto,
        'notas': notas,
        'recordatorios': recordatorios,
    })


@login_required
def convertir_prospecto_cliente(request, prospecto_id):
    prospecto = get_object_or_404(Prospecto, id=prospecto_id)

    if prospecto.convertido_a_cliente and prospecto.cliente:
        messages.info(request, 'Este prospecto ya fue convertido a cliente.')
        return redirect('detalle_prospecto', prospecto_id=prospecto.id)

    cliente_existente = None

    if prospecto.correo:
        cliente_existente = Cliente.objects.filter(correo__iexact=prospecto.correo).first()

    if not cliente_existente and prospecto.nombre:
        cliente_existente = Cliente.objects.filter(nombre__iexact=prospecto.nombre).first()

    if cliente_existente:
        prospecto.cliente = cliente_existente
        mensaje = 'Prospecto vinculado a un cliente ya existente.'
    else:
        cliente_existente = Cliente.objects.create(
            nombre=prospecto.nombre,
            telefono=prospecto.telefono,
            correo=prospecto.correo,
            ciudad=prospecto.ciudad,
            estado=prospecto.estado,
            pais='México',
            activo=True
        )
        prospecto.cliente = cliente_existente
        mensaje = 'Prospecto convertido a cliente correctamente.'

    prospecto.convertido_a_cliente = True
    prospecto.fecha_conversion = timezone.now()
    prospecto.estatus = 'cerrado'
    prospecto.save()

    messages.success(request, mensaje)
    return redirect('detalle_prospecto', prospecto_id=prospecto.id)


@login_required
def notas_clientes(request):
    q = request.GET.get('q', '').strip()

    notas = NotaCRM.objects.select_related('cliente', 'prospecto', 'vendedor').all()

    if q:
        notas = notas.filter(
            Q(titulo__icontains=q) |
            Q(nota__icontains=q) |
            Q(cliente__nombre__icontains=q) |
            Q(prospecto__nombre__icontains=q) |
            Q(vendedor__nombre__icontains=q)
        )

    return render(request, 'crm/notas_clientes.html', {
        'notas': notas,
        'q': q,
    })


@login_required
def recordatorios_crm(request):
    hoy = timezone.localdate()

    recordatorios = RecordatorioSeguimiento.objects.select_related(
        'cliente', 'prospecto', 'vendedor'
    ).all()

    pendientes = recordatorios.filter(estado='pendiente')
    vencidos = pendientes.filter(fecha_programada__lt=hoy)
    hoy_list = pendientes.filter(fecha_programada=hoy)
    futuros = pendientes.filter(fecha_programada__gt=hoy)

    return render(request, 'crm/recordatorios_crm.html', {
        'recordatorios': recordatorios,
        'pendientes_count': pendientes.count(),
        'vencidos_count': vencidos.count(),
        'hoy_count': hoy_list.count(),
        'futuros_count': futuros.count(),
        'hoy': hoy,
    })


@login_required
def dashboard_gerencial_crm(request):
    prospectos = Prospecto.objects.all()
    clientes = Cliente.objects.all()
    ventas = Venta.objects.all()
    vendedores = Vendedor.objects.all()

    total_pipeline = prospectos.aggregate(total=Sum('valor_estimado'))['total'] or 0

    ventas_resumen = ventas.aggregate(
        total_ventas=Sum('total'),
        cantidad_ventas=Count('id')
    )

    top_vendedores = []
    for vendedor in vendedores:
        resumen = ventas.filter(vendedor=vendedor).aggregate(
            total=Sum('total'),
            cantidad=Count('id')
        )
        top_vendedores.append({
            'vendedor': vendedor,
            'total': resumen['total'] or 0,
            'cantidad': resumen['cantidad'] or 0
        })

    top_vendedores = sorted(top_vendedores, key=lambda x: x['total'], reverse=True)[:10]

    estatus_data = [
        {'nombre': 'Nuevo', 'valor': prospectos.filter(estatus='nuevo').count()},
        {'nombre': 'Contactado', 'valor': prospectos.filter(estatus='contactado').count()},
        {'nombre': 'Interesado', 'valor': prospectos.filter(estatus='interesado').count()},
        {'nombre': 'Propuesta', 'valor': prospectos.filter(estatus='propuesta').count()},
        {'nombre': 'Cerrado', 'valor': prospectos.filter(estatus='cerrado').count()},
        {'nombre': 'Perdido', 'valor': prospectos.filter(estatus='perdido').count()},
    ]

    return render(request, 'crm/dashboard_gerencial_crm.html', {
        'total_prospectos': prospectos.count(),
        'total_clientes': clientes.count(),
        'total_pipeline': total_pipeline,
        'total_ventas': ventas_resumen['total_ventas'] or 0,
        'cantidad_ventas': ventas_resumen['cantidad_ventas'] or 0,
        'top_vendedores': top_vendedores,
        'estatus_data': estatus_data,
    })


@login_required
def score_clientes(request):
    clientes = Cliente.objects.all()
    data = []

    for cliente in clientes:
        ventas = Venta.objects.filter(cliente=cliente).order_by('-fecha')

        resumen = ventas.aggregate(
            total=Sum('total'),
            cantidad=Count('id'),
            ultima_fecha=Max('fecha')
        )

        total = resumen['total'] or Decimal('0')
        cantidad = resumen['cantidad'] or 0
        ultima_fecha = resumen['ultima_fecha']

        score = 0

        if cantidad >= 20:
            score += 35
        elif cantidad >= 10:
            score += 25
        elif cantidad >= 5:
            score += 15
        elif cantidad > 0:
            score += 10

        if total >= 500000:
            score += 35
        elif total >= 100000:
            score += 25
        elif total >= 30000:
            score += 15
        elif total > 0:
            score += 10

        if ultima_fecha:
            dias_inactivo = (timezone.now() - ultima_fecha).days
            if dias_inactivo <= 30:
                score += 30
            elif dias_inactivo <= 60:
                score += 20
            elif dias_inactivo <= 90:
                score += 10
            else:
                score += 0
        else:
            dias_inactivo = None

        score = min(score, 100)

        if score >= 80:
            nivel = 'A'
        elif score >= 60:
            nivel = 'B'
        elif score >= 40:
            nivel = 'C'
        else:
            nivel = 'D'

        data.append({
            'cliente': cliente,
            'cantidad': cantidad,
            'total': total,
            'ultima_fecha': ultima_fecha,
            'dias_inactivo': dias_inactivo,
            'score': score,
            'nivel': nivel
        })

    data = sorted(data, key=lambda x: x['score'], reverse=True)

    return render(request, 'crm/score_clientes.html', {
        'data': data
    })


@login_required
def alertas_inactividad(request):
    clientes = Cliente.objects.all()
    alertas = []

    for cliente in clientes:
        ultima_venta = Venta.objects.filter(cliente=cliente).order_by('-fecha').first()

        if ultima_venta:
            dias_inactivo = (timezone.now() - ultima_venta.fecha).days
            if dias_inactivo >= 60:
                severidad = 'alta' if dias_inactivo >= 120 else 'media'
                alertas.append({
                    'cliente': cliente,
                    'ultima_venta': ultima_venta,
                    'dias_inactivo': dias_inactivo,
                    'severidad': severidad
                })

    alertas = sorted(alertas, key=lambda x: x['dias_inactivo'], reverse=True)

    return render(request, 'crm/alertas_inactividad.html', {
        'alertas': alertas
    })


@login_required
def prediccion_ventas(request):
    ventas = Venta.objects.order_by('fecha')
    puntos = []

    for i, venta in enumerate(ventas, start=1):
        puntos.append((i, float(venta.total)))

    prediccion = None
    pendiente = 0
    intercepto = 0
    n = len(puntos)

    if n >= 2:
        sum_x = sum(p[0] for p in puntos)
        sum_y = sum(p[1] for p in puntos)
        sum_xy = sum(p[0] * p[1] for p in puntos)
        sum_x2 = sum(p[0] ** 2 for p in puntos)

        denominador = (n * sum_x2) - (sum_x ** 2)

        if denominador != 0:
            pendiente = ((n * sum_xy) - (sum_x * sum_y)) / denominador
            intercepto = (sum_y - (pendiente * sum_x)) / n
            siguiente_x = n + 1
            prediccion = (pendiente * siguiente_x) + intercepto

    ultimas_ventas = ventas.order_by('-fecha')[:20]

    return render(request, 'crm/prediccion_ventas.html', {
        'prediccion': prediccion,
        'pendiente': pendiente,
        'intercepto': intercepto,
        'total_registros': n,
        'ultimas_ventas': ultimas_ventas,
    })


@login_required
def panel_por_rol(request):
    user = request.user

    if user.is_superuser:
        rol = 'admin'
    elif user.groups.filter(name='Gerente').exists():
        rol = 'gerente'
    elif user.groups.filter(name='Vendedor').exists():
        rol = 'vendedor'
    else:
        rol = 'usuario'

    total_prospectos = Prospecto.objects.count()
    total_clientes = Cliente.objects.count()
    total_recordatorios = RecordatorioSeguimiento.objects.filter(estado='pendiente').count()
    total_alertas = 0

    for cliente in Cliente.objects.all():
        ultima_venta = Venta.objects.filter(cliente=cliente).order_by('-fecha').first()
        if ultima_venta:
            dias = (timezone.now() - ultima_venta.fecha).days
            if dias >= 60:
                total_alertas += 1

    return render(request, 'crm/panel_por_rol.html', {
        'rol': rol,
        'total_prospectos': total_prospectos,
        'total_clientes': total_clientes,
        'total_recordatorios': total_recordatorios,
        'total_alertas': total_alertas,
    })


@login_required
def exportar_pipeline_excel(request):
    q = request.GET.get('q', '').strip()
    estatus = request.GET.get('estatus', '').strip()

    prospectos = Prospecto.objects.select_related('vendedor', 'sucursal', 'cliente').all()

    if q:
        prospectos = prospectos.filter(
            Q(nombre__icontains=q) |
            Q(empresa__icontains=q) |
            Q(correo__icontains=q) |
            Q(telefono__icontains=q) |
            Q(ciudad__icontains=q) |
            Q(estado__icontains=q)
        )

    if estatus:
        prospectos = prospectos.filter(estatus=estatus)

    wb = Workbook()
    ws = wb.active
    ws.title = "Pipeline Prospectos"

    _estilo_excel(ws, "Pipeline de Prospectos")
    headers = [
        "Nombre", "Empresa", "Correo", "Teléfono", "Ciudad", "Estado",
        "Vendedor", "Sucursal", "Estatus", "Score", "Valor estimado",
        "Próxima acción", "Convertido", "Cliente generado"
    ]
    _encabezado_excel(ws, 3, headers)

    row = 4
    for p in prospectos:
        ws.cell(row=row, column=1, value=p.nombre)
        ws.cell(row=row, column=2, value=p.empresa or "")
        ws.cell(row=row, column=3, value=p.correo or "")
        ws.cell(row=row, column=4, value=p.telefono or "")
        ws.cell(row=row, column=5, value=p.ciudad or "")
        ws.cell(row=row, column=6, value=p.estado or "")
        ws.cell(row=row, column=7, value=p.vendedor.nombre if p.vendedor else "")
        ws.cell(row=row, column=8, value=p.sucursal.nombre if p.sucursal else "")
        ws.cell(row=row, column=9, value=p.get_estatus_display())
        ws.cell(row=row, column=10, value=p.score_base)
        ws.cell(row=row, column=11, value=float(p.valor_estimado))
        ws.cell(row=row, column=12, value=p.proxima_accion.strftime('%d/%m/%Y') if p.proxima_accion else "")
        ws.cell(row=row, column=13, value="Sí" if p.convertido_a_cliente else "No")
        ws.cell(row=row, column=14, value=p.cliente.nombre if p.cliente else "")
        row += 1

    _auto_width(ws)

    response = HttpResponse(
        content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
    )
    response['Content-Disposition'] = 'attachment; filename="pipeline_prospectos.xlsx"'
    wb.save(response)
    return response


@login_required
def exportar_score_clientes_excel(request):
    clientes = Cliente.objects.all()
    data = []

    for cliente in clientes:
        ventas = Venta.objects.filter(cliente=cliente).order_by('-fecha')

        resumen = ventas.aggregate(
            total=Sum('total'),
            cantidad=Count('id'),
            ultima_fecha=Max('fecha')
        )

        total = resumen['total'] or Decimal('0')
        cantidad = resumen['cantidad'] or 0
        ultima_fecha = resumen['ultima_fecha']

        score = 0

        if cantidad >= 20:
            score += 35
        elif cantidad >= 10:
            score += 25
        elif cantidad >= 5:
            score += 15
        elif cantidad > 0:
            score += 10

        if total >= 500000:
            score += 35
        elif total >= 100000:
            score += 25
        elif total >= 30000:
            score += 15
        elif total > 0:
            score += 10

        if ultima_fecha:
            dias_inactivo = (timezone.now() - ultima_fecha).days
            if dias_inactivo <= 30:
                score += 30
            elif dias_inactivo <= 60:
                score += 20
            elif dias_inactivo <= 90:
                score += 10
        else:
            dias_inactivo = None

        score = min(score, 100)

        if score >= 80:
            nivel = 'A'
        elif score >= 60:
            nivel = 'B'
        elif score >= 40:
            nivel = 'C'
        else:
            nivel = 'D'

        data.append({
            'cliente': cliente,
            'cantidad': cantidad,
            'total': total,
            'ultima_fecha': ultima_fecha,
            'dias_inactivo': dias_inactivo,
            'score': score,
            'nivel': nivel
        })

    data = sorted(data, key=lambda x: x['score'], reverse=True)

    wb = Workbook()
    ws = wb.active
    ws.title = "Score Clientes"

    _estilo_excel(ws, "Score de Clientes")
    headers = [
        "Cliente", "Compras", "Total acumulado",
        "Última compra", "Días inactivo", "Score", "Nivel"
    ]
    _encabezado_excel(ws, 3, headers)

    row = 4
    for d in data:
        ws.cell(row=row, column=1, value=d['cliente'].nombre)
        ws.cell(row=row, column=2, value=d['cantidad'])
        ws.cell(row=row, column=3, value=float(d['total']))
        ws.cell(row=row, column=4, value=d['ultima_fecha'].strftime('%d/%m/%Y %H:%M') if d['ultima_fecha'] else "")
        ws.cell(row=row, column=5, value=d['dias_inactivo'] if d['dias_inactivo'] is not None else "")
        ws.cell(row=row, column=6, value=d['score'])
        ws.cell(row=row, column=7, value=d['nivel'])
        row += 1

    _auto_width(ws)

    response = HttpResponse(
        content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
    )
    response['Content-Disposition'] = 'attachment; filename="score_clientes.xlsx"'
    wb.save(response)
    return response


@login_required
def exportar_alertas_excel(request):
    clientes = Cliente.objects.all()
    alertas = []

    for cliente in clientes:
        ultima_venta = Venta.objects.filter(cliente=cliente).order_by('-fecha').first()

        if ultima_venta:
            dias_inactivo = (timezone.now() - ultima_venta.fecha).days
            if dias_inactivo >= 60:
                severidad = 'Alta' if dias_inactivo >= 120 else 'Media'
                alertas.append({
                    'cliente': cliente,
                    'ultima_venta': ultima_venta,
                    'dias_inactivo': dias_inactivo,
                    'severidad': severidad
                })

    alertas = sorted(alertas, key=lambda x: x['dias_inactivo'], reverse=True)

    wb = Workbook()
    ws = wb.active
    ws.title = "Alertas Inactividad"

    _estilo_excel(ws, "Alertas por Inactividad")
    headers = [
        "Cliente", "Fecha última venta", "Total última venta",
        "Días inactivo", "Severidad"
    ]
    _encabezado_excel(ws, 3, headers)

    row = 4
    for a in alertas:
        ws.cell(row=row, column=1, value=a['cliente'].nombre)
        ws.cell(row=row, column=2, value=a['ultima_venta'].fecha.strftime('%d/%m/%Y %H:%M'))
        ws.cell(row=row, column=3, value=float(a['ultima_venta'].total))
        ws.cell(row=row, column=4, value=a['dias_inactivo'])
        ws.cell(row=row, column=5, value=a['severidad'])
        row += 1

    _auto_width(ws)

    response = HttpResponse(
        content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
    )
    response['Content-Disposition'] = 'attachment; filename="alertas_inactividad.xlsx"'
    wb.save(response)
    return response


@login_required
def exportar_dashboard_gerencial_excel(request):
    prospectos = Prospecto.objects.all()
    clientes = Cliente.objects.all()
    ventas = Venta.objects.all()
    vendedores = Vendedor.objects.all()

    total_pipeline = prospectos.aggregate(total=Sum('valor_estimado'))['total'] or 0
    ventas_resumen = ventas.aggregate(
        total_ventas=Sum('total'),
        cantidad_ventas=Count('id')
    )

    top_vendedores = []
    for vendedor in vendedores:
        resumen = ventas.filter(vendedor=vendedor).aggregate(
            total=Sum('total'),
            cantidad=Count('id')
        )
        top_vendedores.append({
            'vendedor': vendedor.nombre,
            'total': resumen['total'] or 0,
            'cantidad': resumen['cantidad'] or 0
        })

    top_vendedores = sorted(top_vendedores, key=lambda x: x['total'], reverse=True)[:10]

    wb = Workbook()

    ws1 = wb.active
    ws1.title = "Resumen Ejecutivo"
    _estilo_excel(ws1, "Dashboard Gerencial CRM")
    _encabezado_excel(ws1, 3, ["Indicador", "Valor"])

    resumen_data = [
        ["Total prospectos", prospectos.count()],
        ["Total clientes", clientes.count()],
        ["Valor pipeline", float(total_pipeline)],
        ["Ventas acumuladas", float(ventas_resumen['total_ventas'] or 0)],
        ["Cantidad de ventas", ventas_resumen['cantidad_ventas'] or 0],
    ]

    row = 4
    for item in resumen_data:
        ws1.cell(row=row, column=1, value=item[0])
        ws1.cell(row=row, column=2, value=item[1])
        row += 1

    _auto_width(ws1)

    ws2 = wb.create_sheet(title="Top Vendedores")
    _estilo_excel(ws2, "Top Vendedores")
    _encabezado_excel(ws2, 3, ["Vendedor", "Ventas", "Total vendido"])

    row = 4
    for item in top_vendedores:
        ws2.cell(row=row, column=1, value=item['vendedor'])
        ws2.cell(row=row, column=2, value=item['cantidad'])
        ws2.cell(row=row, column=3, value=float(item['total']))
        row += 1

    _auto_width(ws2)

    ws3 = wb.create_sheet(title="Embudo Comercial")
    _estilo_excel(ws3, "Embudo Comercial")
    _encabezado_excel(ws3, 3, ["Estatus", "Cantidad"])

    embudo_data = [
        ["Nuevo", prospectos.filter(estatus='nuevo').count()],
        ["Contactado", prospectos.filter(estatus='contactado').count()],
        ["Interesado", prospectos.filter(estatus='interesado').count()],
        ["Propuesta", prospectos.filter(estatus='propuesta').count()],
        ["Cerrado", prospectos.filter(estatus='cerrado').count()],
        ["Perdido", prospectos.filter(estatus='perdido').count()],
    ]

    row = 4
    for item in embudo_data:
        ws3.cell(row=row, column=1, value=item[0])
        ws3.cell(row=row, column=2, value=item[1])
        row += 1

    _auto_width(ws3)

    response = HttpResponse(
        content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
    )
    response['Content-Disposition'] = 'attachment; filename="dashboard_gerencial_crm.xlsx"'
    wb.save(response)
    return response