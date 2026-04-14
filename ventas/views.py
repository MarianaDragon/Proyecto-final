from django.shortcuts import render, get_object_or_404
from django.db.models import Sum, Count, Q
from .models import Venta
from catalogos.models import Cliente, Vendedor
from datetime import datetime
from django.utils import timezone
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.shortcuts import render



@login_required
def lista_ventas(request):
    ventas_qs = Venta.objects.select_related(
        'cliente', 'sucursal', 'vendedor', 'metodo_pago'
    ).order_by('-fecha')

    paginator = Paginator(ventas_qs, 25)
    page_number = request.GET.get('page')
    ventas = paginator.get_page(page_number)

    return render(request, 'ventas/lista_ventas.html', {'ventas': ventas})


def historial_cliente(request, cliente_id):
    cliente = get_object_or_404(Cliente, id=cliente_id)

    ventas = Venta.objects.filter(cliente=cliente).select_related(
        'sucursal',
        'vendedor',
        'metodo_pago'
    ).order_by('-fecha')

    resumen = ventas.aggregate(
        total=Sum('total'),
        cantidad=Count('id')
    )

    context = {
        'cliente': cliente,
        'ventas': ventas,
        'total_ventas': resumen
    }
    return render(request, 'crm/historial_cliente.html', context)


def desempeno_vendedores(request):
    vendedores = Vendedor.objects.select_related('sucursal').all()

    data = []

    for vendedor in vendedores:
        ventas = Venta.objects.filter(vendedor=vendedor)

        resumen = ventas.aggregate(
            total=Sum('total'),
            cantidad=Count('id')
        )

        data.append({
            'vendedor': vendedor,
            'total': resumen['total'] or 0,
            'cantidad': resumen['cantidad'] or 0
        })

    data = sorted(data, key=lambda x: x['total'], reverse=True)

    return render(request, 'crm/desempeno_vendedores.html', {
        'data': data
    })


def segmentacion_clientes(request):
    clientes = Cliente.objects.all()

    data = []

    for cliente in clientes:
        ventas = Venta.objects.filter(cliente=cliente)

        resumen = ventas.aggregate(
            total=Sum('total'),
            cantidad=Count('id')
        )

        total = resumen['total'] or 0
        cantidad = resumen['cantidad'] or 0

        if total >= 50000:
            segmento = 'Premium'
        elif total >= 15000:
            segmento = 'Frecuente'
        elif total > 0:
            segmento = 'Ocasional'
        else:
            segmento = 'Sin compras'

        data.append({
            'cliente': cliente,
            'total': total,
            'cantidad': cantidad,
            'segmento': segmento
        })

    data = sorted(data, key=lambda x: x['total'], reverse=True)

    return render(request, 'crm/segmentacion_clientes.html', {
        'data': data
    })


def seguimiento_comercial(request):
    q = request.GET.get('q', '').strip()

    clientes = Cliente.objects.all()

    if q:
        clientes = clientes.filter(
            Q(nombre__icontains=q) |
            Q(correo__icontains=q) |
            Q(telefono__icontains=q) |
            Q(ciudad__icontains=q) |
            Q(estado__icontains=q)
        )

    data = []

    for cliente in clientes:
        ventas = Venta.objects.filter(cliente=cliente).order_by('-fecha')

        ultima_venta = ventas.first()
        resumen = ventas.aggregate(
            total=Sum('total'),
            cantidad=Count('id')
        )

        data.append({
            'cliente': cliente,
            'ultima_venta': ultima_venta,
            'cantidad': resumen['cantidad'] or 0,
            'total': resumen['total'] or 0
        })

    fecha_minima=timezone.make_aware(datetime(1900, 1, 1))
    data = sorted(
        data,
        key=lambda x: x['ultima_venta'].fecha if x['ultima_venta'] else fecha_minima,
        reverse=True
    )

    return render(request, 'crm/seguimiento_comercial.html', {
        'data': data,
        'q': q
    })