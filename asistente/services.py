import unicodedata
from datetime import date, timedelta
from decimal import Decimal

from django.db.models import Sum, Count
from django.utils import timezone

from ventas.models import Venta, DetalleVenta
from crm.models import Prospecto


def normalizar_texto(texto):
    texto = (texto or "").strip().lower()
    texto = unicodedata.normalize("NFKD", texto).encode("ascii", "ignore").decode("utf-8")
    return " ".join(texto.split())


def dinero(valor):
    valor = valor or 0
    try:
        valor = float(valor)
    except Exception:
        valor = 0
    return f"${valor:,.2f}"


def porcentaje(valor):
    try:
        return f"{float(valor):.2f}%"
    except Exception:
        return "0.00%"


def rango_mes(fecha_base):
    inicio = fecha_base.replace(day=1)
    if fecha_base.month == 12:
        fin = date(fecha_base.year + 1, 1, 1)
    else:
        fin = date(fecha_base.year, fecha_base.month + 1, 1)
    return inicio, fin


def rango_mes_anterior(fecha_base):
    inicio_actual, _ = rango_mes(fecha_base)
    ultimo_dia_mes_anterior = inicio_actual - timedelta(days=1)
    return rango_mes(ultimo_dia_mes_anterior)


def rango_trimestre(fecha_base):
    trimestre = ((fecha_base.month - 1) // 3) + 1
    mes_inicio = (trimestre - 1) * 3 + 1
    inicio = date(fecha_base.year, mes_inicio, 1)

    if mes_inicio + 3 > 12:
        fin = date(fecha_base.year + 1, 1, 1)
    else:
        fin = date(fecha_base.year, mes_inicio + 3, 1)

    return inicio, fin


def rango_trimestre_anterior(fecha_base):
    inicio_actual, _ = rango_trimestre(fecha_base)
    fecha_referencia = inicio_actual - timedelta(days=1)
    return rango_trimestre(fecha_referencia)


def ventas_periodo(inicio, fin):
    return Venta.objects.filter(
        fecha__date__gte=inicio,
        fecha__date__lt=fin
    )


def detalles_periodo(inicio, fin):
    return DetalleVenta.objects.filter(
        venta__fecha__date__gte=inicio,
        venta__fecha__date__lt=fin
    )


def mejor_vendedor_mes():
    hoy = timezone.localdate()
    inicio, fin = rango_mes(hoy)

    ranking = (
        ventas_periodo(inicio, fin)
        .values('vendedor__nombre')
        .annotate(
            total_vendido=Sum('total'),
            operaciones=Count('id')
        )
        .order_by('-total_vendido', '-operaciones')
    )

    if not ranking:
        return (
            "No encontré ventas registradas en el mes actual, así que todavía no puedo determinar "
            "qué vendedor tuvo mejor desempeño este mes."
        )

    top = ranking[0]
    nombre = top['vendedor__nombre'] or 'Sin vendedor'
    total = top['total_vendido'] or 0
    operaciones = top['operaciones'] or 0

    respuesta = (
        f"El vendedor con mejor desempeño este mes es **{nombre}**, con ventas acumuladas por "
        f"**{dinero(total)}** en **{operaciones}** operaciones."
    )

    if len(ranking) > 1:
        segundo = ranking[1]
        brecha = (top['total_vendido'] or 0) - (segundo['total_vendido'] or 0)
        respuesta += (
            f" La ventaja frente al segundo lugar es de **{dinero(brecha)}**, así que va encabezando "
            f"el periodo con una diferencia clara."
        )

    return respuesta


def mejor_cliente_mes():
    hoy = timezone.localdate()
    inicio, fin = rango_mes(hoy)

    ranking = (
        ventas_periodo(inicio, fin)
        .values('cliente__nombre')
        .annotate(
            total_comprado=Sum('total'),
            compras=Count('id')
        )
        .order_by('-total_comprado', '-compras')
    )

    if not ranking:
        return "No hay ventas registradas este mes para identificar al cliente con mayor compra."

    top = ranking[0]
    nombre = top['cliente__nombre'] or 'Sin cliente'
    total = top['total_comprado'] or 0
    compras = top['compras'] or 0

    return (
        f"El cliente con mayor compra este mes es **{nombre}**, con **{dinero(total)}** acumulados "
        f"en **{compras}** compras."
    )


def categoria_caida_periodo_anterior():
    hoy = timezone.localdate()
    inicio_actual, fin_actual = rango_mes(hoy)
    inicio_anterior, fin_anterior = rango_mes_anterior(hoy)

    actual = (
        detalles_periodo(inicio_actual, fin_actual)
        .values('producto__categoria__nombre')
        .annotate(total_actual=Sum('subtotal'))
    )

    anterior = (
        detalles_periodo(inicio_anterior, fin_anterior)
        .values('producto__categoria__nombre')
        .annotate(total_anterior=Sum('subtotal'))
    )

    mapa_actual = {
        item['producto__categoria__nombre'] or 'Sin categoría': item['total_actual'] or Decimal('0')
        for item in actual
    }

    mapa_anterior = {
        item['producto__categoria__nombre'] or 'Sin categoría': item['total_anterior'] or Decimal('0')
        for item in anterior
    }

    categorias = set(mapa_actual.keys()) | set(mapa_anterior.keys())

    if not categorias:
        return (
            "No encontré suficientes ventas por categoría para comparar el periodo actual contra el anterior."
        )

    peor_categoria = None
    peor_caida = Decimal('0')
    total_actual_peor = Decimal('0')
    total_anterior_peor = Decimal('0')

    for categoria in categorias:
        actual_total = mapa_actual.get(categoria, Decimal('0'))
        anterior_total = mapa_anterior.get(categoria, Decimal('0'))
        diferencia = actual_total - anterior_total

        if diferencia < peor_caida:
            peor_caida = diferencia
            peor_categoria = categoria
            total_actual_peor = actual_total
            total_anterior_peor = anterior_total

    if peor_categoria is None:
        return (
            "No detecté una categoría con caída respecto al periodo anterior. En este corte, ninguna categoría "
            "presenta disminución neta."
        )

    variacion_pct = 0
    if total_anterior_peor > 0:
        variacion_pct = (peor_caida / total_anterior_peor) * 100

    return (
        f"La categoría que más cayó respecto al periodo anterior es **{peor_categoria}**. "
        f"Pasó de **{dinero(total_anterior_peor)}** a **{dinero(total_actual_peor)}**, "
        f"con una variación de **{dinero(peor_caida)}** ({porcentaje(variacion_pct)})."
    )


def conclusion_ejecutiva_trimestre():
    hoy = timezone.localdate()
    inicio_actual, fin_actual = rango_trimestre(hoy)
    inicio_anterior, fin_anterior = rango_trimestre_anterior(hoy)

    ventas_actual = ventas_periodo(inicio_actual, fin_actual)
    ventas_anterior = ventas_periodo(inicio_anterior, fin_anterior)

    total_actual = ventas_actual.aggregate(total=Sum('total'))['total'] or Decimal('0')
    total_anterior = ventas_anterior.aggregate(total=Sum('total'))['total'] or Decimal('0')

    operaciones_actual = ventas_actual.count()
    operaciones_anterior = ventas_anterior.count()

    ticket_actual = (total_actual / operaciones_actual) if operaciones_actual else Decimal('0')
    ticket_anterior = (total_anterior / operaciones_anterior) if operaciones_anterior else Decimal('0')

    crecimiento = Decimal('0')
    if total_anterior > 0:
        crecimiento = ((total_actual - total_anterior) / total_anterior) * 100

    top_vendedor = (
        ventas_actual.values('vendedor__nombre')
        .annotate(total=Sum('total'))
        .order_by('-total')
        .first()
    )

    top_categoria = (
        detalles_periodo(inicio_actual, fin_actual)
        .values('producto__categoria__nombre')
        .annotate(total=Sum('subtotal'))
        .order_by('-total')
        .first()
    )

    prospectos_actual = Prospecto.objects.filter(
        fecha_creacion__date__gte=inicio_actual,
        fecha_creacion__date__lt=fin_actual
    )

    total_prospectos = prospectos_actual.count()
    convertidos = prospectos_actual.filter(convertido_a_cliente=True).count()
    conversion = (convertidos / total_prospectos * 100) if total_prospectos else 0

    vendedor_txt = top_vendedor['vendedor__nombre'] if top_vendedor else 'Sin datos'
    categoria_txt = top_categoria['producto__categoria__nombre'] if top_categoria else 'Sin datos'

    tono = "muestra avance" if total_actual >= total_anterior else "requiere atención"
    lectura = "crecimiento" if crecimiento >= 0 else "contracción"

    return (
        f"**Conclusión ejecutiva del trimestre:** el sistema {tono}. "
        f"Se acumulan **{dinero(total_actual)}** en ventas, con **{operaciones_actual}** operaciones "
        f"y un ticket promedio de **{dinero(ticket_actual)}**. Frente al trimestre anterior, el comportamiento "
        f"presenta **{lectura}** de **{porcentaje(crecimiento)}**. "
        f"El vendedor con mayor aporte es **{vendedor_txt}** y la categoría dominante es **{categoria_txt}**. "
        f"En CRM se registran **{total_prospectos}** prospectos durante el trimestre, con una conversión a cliente "
        f"de **{porcentaje(conversion)}**. La lectura general es clara: el negocio ya no solo reporta números, "
        f"sino que empieza a contar una historia operativa completa."
    )


def alertas_inactividad_resumen():
    hoy = timezone.localdate()
    limite = hoy - timedelta(days=30)

    clientes_inactivos = (
        Venta.objects.values('cliente__nombre')
        .annotate(ultima_fecha=Sum('id'))  # solo para forzar evaluación y no usar subqueries complejas
    )

    clientes_con_ultima_venta = (
        Venta.objects.values('cliente__nombre', 'cliente_id')
        .annotate(ultima_fecha=Sum('id'))
    )

    total_recordatorios = Prospecto.objects.filter(
        proxima_accion__isnull=False,
        proxima_accion__lt=hoy,
        convertido_a_cliente=False
    ).count()

    return (
        f"Actualmente detecto **{total_recordatorios}** prospectos con próxima acción vencida. "
        f"Para clientes inactivos, la vista especializada sigue siendo **CRM > Alertas de inactividad**, "
        f"que es donde conviene validar el detalle operativo."
    )


def explicacion_kpi(texto):
    t = normalizar_texto(texto)

    mapa = {
        'ticket promedio': (
            "El **ticket promedio** indica cuánto ingresa en promedio cada venta. "
            "Se calcula dividiendo el total vendido entre el número de operaciones. "
            "Sirve para saber si el crecimiento viene por más ventas o por ventas de mayor valor."
        ),
        'conversion': (
            "La **conversión** mide cuántos prospectos terminan convirtiéndose en clientes. "
            "Es clave en CRM porque conecta seguimiento comercial con resultado real."
        ),
        'kpi': (
            "Un **KPI** es un indicador clave de desempeño. En tu sistema, los KPIs sirven para leer salud comercial, "
            "avance de ventas, desempeño de vendedores, comportamiento de categorías y seguimiento de prospectos."
        ),
        'regresion': (
            "La **regresión** permite proyectar comportamiento futuro a partir de datos históricos. "
            "En tu sistema se usa para predicción de ventas y apoyo a decisiones."
        ),
        'anova': (
            "El **ANOVA** compara medias entre grupos para identificar si existen diferencias significativas. "
            "En analítica avanzada te ayuda a validar si ciertas categorías o segmentos realmente se comportan distinto."
        ),
        'score': (
            "El **score de cliente o prospecto** resume prioridad comercial. "
            "Te ayuda a enfocar esfuerzos donde existe mayor probabilidad o valor potencial."
        ),
        'inactividad': (
            "La **inactividad** detecta clientes o prospectos sin movimiento reciente. "
            "Es importante porque muchas fugas comerciales no hacen ruido: simplemente dejan de moverse."
        ),
        'pipeline': (
            "El **pipeline** muestra en qué etapa del proceso comercial se encuentra cada prospecto. "
            "Es la tubería del negocio: entrada, avance, oportunidad y cierre."
        ),
    }

    for clave, respuesta in mapa.items():
        if clave in t:
            return respuesta

    return (
        "Puedo explicarte KPIs como **ticket promedio, conversión, score, pipeline, ANOVA, regresión** "
        "o indicadores de **inactividad**. Escríbeme el nombre del KPI y te lo interpreto en lenguaje ejecutivo."
    )


def orientacion_sistema(texto):
    t = normalizar_texto(texto)

    rutas = [
        (['ventas', 'lista de ventas'], "La sección **Ventas** está en el menú superior, opción **Ventas**. Ahí ves el histórico operativo."),
        (['reporte mensual', 'mensual'], "La vista **Reporte mensual** resume desempeño del periodo y exportación a Excel."),
        (['comparativo', 'comparar'], "La sección **Comparativo** sirve para contrastar categorías, vendedores, ciudades y métodos de pago."),
        (['analitica', 'anova', 'regresion'], "La vista **Analítica** es la zona estadística del sistema: tendencia, estacionalidad, ANOVA y predicción."),
        (['cliente', 'clientes'], "La sección **Clientes** te muestra catálogo y apoyo para seguimiento comercial."),
        (['producto', 'productos'], "La sección **Productos** concentra catálogo y categorías relacionadas."),
        (['vendedor', 'vendedores'], "La sección **Vendedores** te ayuda a revisar responsables comerciales."),
        (['sucursal', 'sucursales'], "La sección **Sucursales** organiza el análisis geográfico y operativo."),
        (['metodo de pago', 'metodos de pago'], "La sección **Métodos de pago** permite revisar cómo se distribuye el cobro."),
        (['pipeline', 'prospecto', 'prospectos'], "En **CRM > Pipeline** puedes ver el flujo de prospectos y su etapa comercial."),
        (['score'], "En **CRM > Score de clientes** puedes revisar prioridad comercial y enfoque de seguimiento."),
        (['alerta', 'inactividad'], "En **CRM > Alertas de inactividad** puedes detectar cuentas que requieren reactivación."),
        (['panel por rol', 'rol'], "En **CRM > Panel por rol** tienes una lectura segmentada para admin, gerente y vendedor."),
    ]

    for claves, respuesta in rutas:
        if any(clave in t for clave in claves):
            return respuesta

    return (
        "Puedo orientarte dentro del sistema. Pregúntame cosas como: "
        "**¿dónde veo prospectos?**, **¿dónde está analítica avanzada?** o **¿en qué módulo veo alertas de inactividad?**"
    )


def ayuda_general():
    return (
        "Puedo ayudarte en cuatro frentes: "
        "**1)** responder consultas de negocio con datos reales, "
        "**2)** explicar KPIs e indicadores, "
        "**3)** darte conclusiones ejecutivas, y "
        "**4)** orientarte dentro del sistema. "
        "Prueba con preguntas como: "
        "**¿Qué vendedor tuvo mejor desempeño este mes?**, "
        "**¿Qué categoría cayó respecto al periodo anterior?**, "
        "**Dame una conclusión ejecutiva del trimestre**, "
        "**¿Qué significa el ticket promedio?**"
    )


def responder_pregunta(pregunta):
    t = normalizar_texto(pregunta)

    if not t:
        return "Escribe una pregunta y te respondo con base en la información del sistema."

    if any(x in t for x in ['ayuda', 'que puedes hacer', 'que haces', 'help']):
        return ayuda_general()

    if ('vendedor' in t or 'asesor' in t) and any(x in t for x in ['mejor', 'mejor desempeño', 'desempeno']) and 'mes' in t:
        return mejor_vendedor_mes()

    if ('cliente' in t) and any(x in t for x in ['mas compro', 'compro mas', 'mayor compra', 'mejor']) and 'mes' in t:
        return mejor_cliente_mes()

    if 'categoria' in t and any(x in t for x in ['cayo', 'bajo', 'descendio', 'disminuyo']) and any(x in t for x in ['periodo anterior', 'mes anterior', 'anterior']):
        return categoria_caida_periodo_anterior()

    if any(x in t for x in ['conclusion ejecutiva', 'resumen ejecutivo']) and 'trimestre' in t:
        return conclusion_ejecutiva_trimestre()

    if 'trimestre' in t and any(x in t for x in ['conclusion', 'resumen']):
        return conclusion_ejecutiva_trimestre()

    if any(x in t for x in ['kpi', 'ticket promedio', 'conversion', 'regresion', 'anova', 'score', 'pipeline', 'inactividad']):
        return explicacion_kpi(t)

    if any(x in t for x in ['donde', 'como veo', 'en que modulo', 'en que seccion', 'ir a', 'ubico']):
        return orientacion_sistema(t)

    if 'alerta' in t and 'inactividad' in t:
        return alertas_inactividad_resumen()

    return (
        "Todavía no tengo una intención exacta para esa pregunta, pero sí puedo ayudarte. "
        "Prueba con una formulación como: "
        "**¿Qué vendedor tuvo mejor desempeño este mes?**, "
        "**¿Qué categoría cayó respecto al periodo anterior?**, "
        "**Dame una conclusión ejecutiva del trimestre** o "
        "**¿Qué significa el KPI ticket promedio?**"
    )