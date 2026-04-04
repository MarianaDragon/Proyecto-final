from django.shortcuts import render
from ventas.models import Venta, DetalleVenta

import pandas as pd
import numpy as np
import json

from scipy.stats import f_oneway
from sklearn.linear_model import LinearRegression


def _safe_float(value):
    try:
        return float(value)
    except (TypeError, ValueError):
        return 0.0


def _factor_denominacion(denominacion):
    factores = {
        'unidad': 1,
        'mil': 1_000,
        'millon': 1_000_000,
    }
    return factores.get(denominacion, 1)


def _escalar_lista(valores, denominacion):
    factor = _factor_denominacion(denominacion)
    return [round(float(v) / factor, 2) for v in valores]


def _obtener_dataframe_ventas():
    ventas = Venta.objects.select_related(
        'cliente',
        'vendedor',
        'sucursal',
        'metodo_pago'
    ).all().order_by('fecha')

    data = []
    for v in ventas:
        data.append({
            'id': v.id,
            'folio': v.folio,
            'fecha': v.fecha,
            'cliente': v.cliente.nombre if v.cliente else 'Sin cliente',
            'vendedor': v.vendedor.nombre if v.vendedor else 'Sin vendedor',
            'sucursal': v.sucursal.nombre if v.sucursal else 'Sin sucursal',
            'ciudad': v.sucursal.ciudad if v.sucursal else 'Sin ciudad',
            'metodo_pago': v.metodo_pago.nombre if v.metodo_pago else 'Sin método',
            'subtotal': _safe_float(v.subtotal),
            'impuesto': _safe_float(v.impuesto),
            'total': _safe_float(v.total),
        })

    df = pd.DataFrame(data)

    if not df.empty:
        df['fecha'] = pd.to_datetime(df['fecha'])
        df['anio'] = df['fecha'].dt.year
        df['mes'] = df['fecha'].dt.month
        df['periodo'] = df['fecha'].dt.to_period('M').astype(str)

    return df


def _obtener_dataframe_detalles():
    detalles = DetalleVenta.objects.select_related(
        'venta',
        'producto',
        'producto__categoria',
        'venta__cliente',
        'venta__vendedor',
        'venta__metodo_pago',
        'venta__sucursal',
    ).all().order_by('venta__fecha')

    data = []
    for d in detalles:
        data.append({
            'venta_id': d.venta.id if d.venta else None,
            'folio': d.venta.folio if d.venta else '',
            'fecha': d.venta.fecha if d.venta else None,
            'cliente': d.venta.cliente.nombre if d.venta and d.venta.cliente else 'Sin cliente',
            'vendedor': d.venta.vendedor.nombre if d.venta and d.venta.vendedor else 'Sin vendedor',
            'sucursal': d.venta.sucursal.nombre if d.venta and d.venta.sucursal else 'Sin sucursal',
            'ciudad': d.venta.sucursal.ciudad if d.venta and d.venta.sucursal else 'Sin ciudad',
            'metodo_pago': d.venta.metodo_pago.nombre if d.venta and d.venta.metodo_pago else 'Sin método',
            'producto': d.producto.nombre if d.producto else 'Sin producto',
            'categoria': d.producto.categoria.nombre if d.producto and d.producto.categoria else 'Sin categoría',
            'cantidad': int(d.cantidad) if d.cantidad else 0,
            'precio_unitario': _safe_float(d.precio_unitario),
            'subtotal': _safe_float(d.subtotal),
        })

    df = pd.DataFrame(data)

    if not df.empty:
        df['fecha'] = pd.to_datetime(df['fecha'])
        df['anio'] = df['fecha'].dt.year
        df['mes'] = df['fecha'].dt.month
        df['periodo'] = df['fecha'].dt.to_period('M').astype(str)

    return df


def _aplicar_filtros(df_ventas, df_detalles, filtros):
    fecha_inicio = filtros.get('fecha_inicio')
    fecha_fin = filtros.get('fecha_fin')

    clientes = filtros.get('clientes', [])
    vendedores = filtros.get('vendedores', [])
    categorias = filtros.get('categorias', [])
    metodos_pago = filtros.get('metodos_pago', [])

    if not df_ventas.empty:
        if fecha_inicio:
            df_ventas = df_ventas[df_ventas['fecha'] >= pd.to_datetime(fecha_inicio)]
        if fecha_fin:
            df_ventas = df_ventas[df_ventas['fecha'] <= pd.to_datetime(fecha_fin) + pd.Timedelta(days=1) - pd.Timedelta(seconds=1)]
        if clientes:
            df_ventas = df_ventas[df_ventas['cliente'].isin(clientes)]
        if vendedores:
            df_ventas = df_ventas[df_ventas['vendedor'].isin(vendedores)]
        if metodos_pago:
            df_ventas = df_ventas[df_ventas['metodo_pago'].isin(metodos_pago)]

    if not df_detalles.empty:
        if fecha_inicio:
            df_detalles = df_detalles[df_detalles['fecha'] >= pd.to_datetime(fecha_inicio)]
        if fecha_fin:
            df_detalles = df_detalles[df_detalles['fecha'] <= pd.to_datetime(fecha_fin) + pd.Timedelta(days=1) - pd.Timedelta(seconds=1)]
        if clientes:
            df_detalles = df_detalles[df_detalles['cliente'].isin(clientes)]
        if vendedores:
            df_detalles = df_detalles[df_detalles['vendedor'].isin(vendedores)]
        if categorias:
            df_detalles = df_detalles[df_detalles['categoria'].isin(categorias)]
        if metodos_pago:
            df_detalles = df_detalles[df_detalles['metodo_pago'].isin(metodos_pago)]

        if not df_ventas.empty:
            ventas_ids = set(df_ventas['id'].tolist())
            df_detalles = df_detalles[df_detalles['venta_id'].isin(ventas_ids)]

    return df_ventas, df_detalles


def _build_filter_options(df_ventas_base, df_detalles_base, filtros_actuales):
    def opciones_para(dimension):
        filtros_tmp = {
            'fecha_inicio': filtros_actuales.get('fecha_inicio', ''),
            'fecha_fin': filtros_actuales.get('fecha_fin', ''),
            'clientes': list(filtros_actuales.get('clientes', [])),
            'vendedores': list(filtros_actuales.get('vendedores', [])),
            'categorias': list(filtros_actuales.get('categorias', [])),
            'metodos_pago': list(filtros_actuales.get('metodos_pago', [])),
        }

        if dimension == 'clientes':
            filtros_tmp['clientes'] = []
        elif dimension == 'vendedores':
            filtros_tmp['vendedores'] = []
        elif dimension == 'categorias':
            filtros_tmp['categorias'] = []
        elif dimension == 'metodos_pago':
            filtros_tmp['metodos_pago'] = []

        dv, dd = _aplicar_filtros(df_ventas_base.copy(), df_detalles_base.copy(), filtros_tmp)

        return {
            'clientes': sorted(dv['cliente'].dropna().unique().tolist()) if not dv.empty else [],
            'vendedores': sorted(dv['vendedor'].dropna().unique().tolist()) if not dv.empty else [],
            'metodos_pago': sorted(dv['metodo_pago'].dropna().unique().tolist()) if not dv.empty else [],
            'categorias': sorted(dd['categoria'].dropna().unique().tolist()) if not dd.empty else [],
        }

    base_clientes = opciones_para('clientes')
    base_vendedores = opciones_para('vendedores')
    base_categorias = opciones_para('categorias')
    base_metodos = opciones_para('metodos_pago')

    return {
        'clientes': base_clientes['clientes'],
        'vendedores': base_vendedores['vendedores'],
        'categorias': base_categorias['categorias'],
        'metodos_pago': base_metodos['metodos_pago'],
    }


def _estadistica_descriptiva(df_ventas):
    if df_ventas.empty:
        return {
            'conteo': 0,
            'suma': 0,
            'promedio': 0,
            'mediana': 0,
            'minimo': 0,
            'maximo': 0,
            'desviacion': 0,
        }

    serie = df_ventas['total']

    return {
        'conteo': int(serie.count()),
        'suma': round(float(serie.sum()), 2),
        'promedio': round(float(serie.mean()), 2),
        'mediana': round(float(serie.median()), 2),
        'minimo': round(float(serie.min()), 2),
        'maximo': round(float(serie.max()), 2),
        'desviacion': round(float(serie.std(ddof=1)) if len(serie) > 1 else 0, 2),
    }


def _tendencia_mensual(df_ventas):
    if df_ventas.empty:
        return [], []

    mensual = df_ventas.groupby('periodo', as_index=False)['total'].sum().sort_values('periodo')
    return mensual['periodo'].tolist(), mensual['total'].tolist()


def _estacionalidad(df_ventas):
    if df_ventas.empty:
        return [], []

    nombres_meses = {
        1: 'Enero', 2: 'Febrero', 3: 'Marzo', 4: 'Abril',
        5: 'Mayo', 6: 'Junio', 7: 'Julio', 8: 'Agosto',
        9: 'Septiembre', 10: 'Octubre', 11: 'Noviembre', 12: 'Diciembre'
    }

    estacionalidad = df_ventas.groupby('mes', as_index=False)['total'].mean().sort_values('mes')
    etiquetas = [nombres_meses.get(int(m), str(m)) for m in estacionalidad['mes'].tolist()]
    valores = estacionalidad['total'].tolist()
    return etiquetas, valores


def _anova_por_categoria(df_detalles):
    if df_detalles.empty:
        return {
            'f_stat': None,
            'p_value': None,
            'grupos': 0,
            'interpretacion': 'No hay datos suficientes para ANOVA con los filtros aplicados.'
        }

    grupos = []

    for _, grupo in df_detalles.groupby('categoria'):
        valores = grupo['subtotal'].dropna().tolist()
        if len(valores) >= 2:
            grupos.append(valores)

    if len(grupos) < 2:
        return {
            'f_stat': None,
            'p_value': None,
            'grupos': len(grupos),
            'interpretacion': 'Se requieren al menos 2 categorías compatibles con 2 o más registros cada una.'
        }

    f_stat, p_value = f_oneway(*grupos)

    return {
        'f_stat': round(float(f_stat), 4),
        'p_value': round(float(p_value), 6),
        'grupos': len(grupos),
        'interpretacion': (
            'Sí existen diferencias estadísticamente significativas entre categorías del subconjunto filtrado.'
            if p_value < 0.05 else
            'No se detectan diferencias estadísticamente significativas entre categorías del subconjunto filtrado.'
        )
    }


def _regresion_y_prediccion(df_ventas):
    if df_ventas.empty:
        return {
            'labels_historico': [],
            'historico': [],
            'labels_prediccion': [],
            'prediccion': [],
            'pendiente': 0,
            'intercepto': 0,
            'r2': 0,
            'mensaje': 'No hay datos para generar regresión.'
        }

    mensual = df_ventas.groupby('periodo', as_index=False)['total'].sum().sort_values('periodo').reset_index(drop=True)

    if len(mensual) < 2:
        return {
            'labels_historico': mensual['periodo'].tolist(),
            'historico': mensual['total'].tolist(),
            'labels_prediccion': [],
            'prediccion': [],
            'pendiente': 0,
            'intercepto': 0,
            'r2': 0,
            'mensaje': 'Se necesitan al menos 2 periodos distintos para predicción.'
        }

    X = np.arange(len(mensual)).reshape(-1, 1)
    y = mensual['total'].values

    modelo = LinearRegression()
    modelo.fit(X, y)

    r2 = modelo.score(X, y)

    futuros_x = np.arange(len(mensual), len(mensual) + 3).reshape(-1, 1)
    predicciones = modelo.predict(futuros_x)
    predicciones = [round(float(max(0, p)), 2) for p in predicciones]

    ultimo_periodo = pd.Period(mensual['periodo'].iloc[-1], freq='M')
    labels_prediccion = [(ultimo_periodo + i).strftime('%Y-%m') for i in range(1, 4)]

    return {
        'labels_historico': mensual['periodo'].tolist(),
        'historico': mensual['total'].tolist(),
        'labels_prediccion': labels_prediccion,
        'prediccion': predicciones,
        'pendiente': round(float(modelo.coef_[0]), 4),
        'intercepto': round(float(modelo.intercept_), 4),
        'r2': round(float(r2), 4),
        'mensaje': 'Predicción generada correctamente con los filtros actuales.'
    }


def _proyecciones(df_ventas, df_detalles):
    resultado = {
        'clientes': [],
        'vendedores': [],
        'categorias': [],
        'metodos_pago': [],
        'sucursales': [],
    }

    if not df_ventas.empty:
        top_clientes = df_ventas.groupby('cliente', as_index=False)['total'].sum().sort_values('total', ascending=False).head(10)
        resultado['clientes'] = [{'nombre': r['cliente'], 'total': round(float(r['total']), 2)} for _, r in top_clientes.iterrows()]

        top_vendedores = df_ventas.groupby('vendedor', as_index=False)['total'].sum().sort_values('total', ascending=False).head(10)
        resultado['vendedores'] = [{'nombre': r['vendedor'], 'total': round(float(r['total']), 2)} for _, r in top_vendedores.iterrows()]

        top_metodos = df_ventas.groupby('metodo_pago', as_index=False)['total'].sum().sort_values('total', ascending=False)
        resultado['metodos_pago'] = [{'nombre': r['metodo_pago'], 'total': round(float(r['total']), 2)} for _, r in top_metodos.iterrows()]

        top_sucursales = df_ventas.groupby('sucursal', as_index=False)['total'].sum().sort_values('total', ascending=False).head(10)
        resultado['sucursales'] = [{'nombre': r['sucursal'], 'total': round(float(r['total']), 2)} for _, r in top_sucursales.iterrows()]

    if not df_detalles.empty:
        top_categorias = df_detalles.groupby('categoria', as_index=False)['subtotal'].sum().sort_values('subtotal', ascending=False)
        resultado['categorias'] = [{'nombre': r['categoria'], 'total': round(float(r['subtotal']), 2)} for _, r in top_categorias.iterrows()]

    return resultado


def _alertas_inteligentes(df_ventas, df_detalles, filtros):
    alertas = []

    if not df_ventas.empty:
        mensual = df_ventas.groupby('periodo', as_index=False)['total'].sum().sort_values('periodo').reset_index(drop=True)

        if len(mensual) >= 3:
            ultimo = float(mensual.iloc[-1]['total'])
            promedio_previos = float(mensual.iloc[:-1]['total'].mean())

            if ultimo < promedio_previos * 0.85:
                alertas.append("Alerta: el último periodo cayó más de 15% frente al promedio reciente del subconjunto filtrado.")
            elif ultimo > promedio_previos * 1.20:
                alertas.append("Alerta positiva: el último periodo superó en más de 20% el promedio reciente del subconjunto filtrado.")

        top_vendedor = df_ventas.groupby('vendedor', as_index=False)['total'].sum().sort_values('total', ascending=False)
        if not top_vendedor.empty:
            r = top_vendedor.iloc[0]
            alertas.append(f"Liderazgo actual: {r['vendedor']} encabeza el resultado con ${round(float(r['total']), 2)}.")

        top_metodo = df_ventas.groupby('metodo_pago', as_index=False)['total'].sum().sort_values('total', ascending=False)
        if not top_metodo.empty:
            r = top_metodo.iloc[0]
            alertas.append(f"El método de pago dominante en esta selección es {r['metodo_pago']}.")

    if not df_detalles.empty:
        top_categoria = df_detalles.groupby('categoria', as_index=False)['subtotal'].sum().sort_values('subtotal', ascending=False)
        if not top_categoria.empty:
            r = top_categoria.iloc[0]
            alertas.append(f"La categoría con mayor peso dentro de los filtros actuales es {r['categoria']}.")

    if filtros.get('clientes'):
        alertas.append(f"Clientes activos en filtro: {', '.join(filtros['clientes'])}.")
    if filtros.get('vendedores'):
        alertas.append(f"Vendedores activos en filtro: {', '.join(filtros['vendedores'])}.")
    if filtros.get('categorias'):
        alertas.append(f"Categorías activas en filtro: {', '.join(filtros['categorias'])}.")
    if filtros.get('metodos_pago'):
        alertas.append(f"Métodos activos en filtro: {', '.join(filtros['metodos_pago'])}.")

    if not alertas:
        alertas.append("Sin alertas relevantes por el momento.")

    return alertas


def _hallazgos_y_recomendaciones(df_ventas, df_detalles, filtros):
    hallazgos = []
    recomendaciones = []

    if df_ventas.empty:
        hallazgos.append("No hay datos suficientes para generar hallazgos con la combinación actual.")
        recomendaciones.append("Relaja uno o más filtros para ampliar la muestra analizada.")
        return hallazgos, recomendaciones

    cliente_top = df_ventas.groupby('cliente', as_index=False)['total'].sum().sort_values('total', ascending=False)
    if not cliente_top.empty:
        r = cliente_top.iloc[0]
        hallazgos.append(f"El cliente con mayor aportación en esta selección es {r['cliente']} con ${round(float(r['total']), 2)}.")

    vendedor_top = df_ventas.groupby('vendedor', as_index=False)['total'].sum().sort_values('total', ascending=False)
    if not vendedor_top.empty:
        r = vendedor_top.iloc[0]
        hallazgos.append(f"El vendedor con mejor desempeño filtrado es {r['vendedor']} con ${round(float(r['total']), 2)}.")

    metodo_top = df_ventas.groupby('metodo_pago', as_index=False)['total'].sum().sort_values('total', ascending=False)
    if not metodo_top.empty:
        r = metodo_top.iloc[0]
        hallazgos.append(f"El método de pago más fuerte para esta vista es {r['metodo_pago']}.")

    if not df_detalles.empty:
        categoria_top = df_detalles.groupby('categoria', as_index=False)['subtotal'].sum().sort_values('subtotal', ascending=False)
        if not categoria_top.empty:
            r = categoria_top.iloc[0]
            hallazgos.append(f"La categoría líder bajo los filtros activos es {r['categoria']} con ${round(float(r['subtotal']), 2)}.")

    if len(df_ventas['mes'].unique()) >= 2:
        est = df_ventas.groupby('mes', as_index=False)['total'].mean().sort_values('total', ascending=False)
        if not est.empty:
            mejor_mes = int(est.iloc[0]['mes'])
            nombres_meses = {
                1: 'Enero', 2: 'Febrero', 3: 'Marzo', 4: 'Abril',
                5: 'Mayo', 6: 'Junio', 7: 'Julio', 8: 'Agosto',
                9: 'Septiembre', 10: 'Octubre', 11: 'Noviembre', 12: 'Diciembre'
            }
            hallazgos.append(f"El mes con mejor promedio dentro del subconjunto actual es {nombres_meses.get(mejor_mes, mejor_mes)}.")

    recomendaciones.append("Usa la multiselección para construir subconjuntos precisos y reducir ruido estadístico.")

    if filtros.get('vendedores'):
        recomendaciones.append("Compara el comportamiento temporal del grupo de vendedores seleccionado para detectar estabilidad, caída o concentración.")
    else:
        recomendaciones.append("Selecciona varios vendedores para comparar desempeño colectivo contra el total.")

    if filtros.get('clientes'):
        recomendaciones.append("Explora si el grupo de clientes elegido concentra gran parte del ingreso o depende de pocas categorías.")
    else:
        recomendaciones.append("Selecciona varios clientes estratégicos para evaluar concentración comercial.")

    if filtros.get('categorias'):
        recomendaciones.append("Valida si las categorías elegidas sostienen la tendencia o reaccionan distinto ante el tiempo.")
    else:
        recomendaciones.append("Selecciona múltiples categorías para contrastar mix, ticket y estacionalidad.")

    if filtros.get('metodos_pago'):
        recomendaciones.append("Mide si los métodos elegidos favorecen mejores montos o mayor regularidad de cobranza.")
    else:
        recomendaciones.append("Selecciona varios métodos de pago para comparar su peso real en el resultado.")

    return hallazgos, recomendaciones


def analitica_avanzada(request):
    filtros = {
        'fecha_inicio': request.GET.get('fecha_inicio', '').strip(),
        'fecha_fin': request.GET.get('fecha_fin', '').strip(),
        'clientes': request.GET.getlist('cliente'),
        'vendedores': request.GET.getlist('vendedor'),
        'categorias': request.GET.getlist('categoria'),
        'metodos_pago': request.GET.getlist('metodo_pago'),
    }

    moneda = request.GET.get('moneda', 'MXN').strip()

    df_ventas_base = _obtener_dataframe_ventas()
    df_detalles_base = _obtener_dataframe_detalles()

    fecha_min = ''
    fecha_max = ''
    if not df_ventas_base.empty:
        fecha_min = df_ventas_base['fecha'].min().strftime('%Y-%m-%d')
        fecha_max = df_ventas_base['fecha'].max().strftime('%Y-%m-%d')

    opciones = _build_filter_options(df_ventas_base, df_detalles_base, filtros)

    df_ventas, df_detalles = _aplicar_filtros(df_ventas_base.copy(), df_detalles_base.copy(), filtros)

    estadistica = _estadistica_descriptiva(df_ventas)
    tendencia_labels, tendencia_valores = _tendencia_mensual(df_ventas)
    estacionalidad_labels, estacionalidad_valores = _estacionalidad(df_ventas)
    anova = _anova_por_categoria(df_detalles)
    regresion = _regresion_y_prediccion(df_ventas)
    proyecciones = _proyecciones(df_ventas, df_detalles)
    alertas = _alertas_inteligentes(df_ventas, df_detalles, filtros)
    hallazgos, recomendaciones = _hallazgos_y_recomendaciones(df_ventas, df_detalles, filtros)

    predicciones_tabla = list(zip(regresion['labels_prediccion'], regresion['prediccion']))

    filtros_activos = []
    if filtros['clientes']:
        filtros_activos.append(f"Clientes: {', '.join(filtros['clientes'])}")
    if filtros['vendedores']:
        filtros_activos.append(f"Vendedores: {', '.join(filtros['vendedores'])}")
    if filtros['categorias']:
        filtros_activos.append(f"Categorías: {', '.join(filtros['categorias'])}")
    if filtros['metodos_pago']:
        filtros_activos.append(f"Métodos: {', '.join(filtros['metodos_pago'])}")
    if filtros['fecha_inicio'] or filtros['fecha_fin']:
        filtros_activos.append(f"Fechas: {filtros['fecha_inicio'] or fecha_min} a {filtros['fecha_fin'] or fecha_max}")

    context = {
        'estadistica': estadistica,
        'anova': anova,
        'regresion': regresion,
        'predicciones_tabla': predicciones_tabla,
        'proyecciones': proyecciones,
        'alertas': alertas,
        'hallazgos': hallazgos,
        'recomendaciones': recomendaciones,

        'tendencia_labels_json': json.dumps(tendencia_labels, ensure_ascii=False),
        'tendencia_valores_json': json.dumps(tendencia_valores, ensure_ascii=False),
        'estacionalidad_labels_json': json.dumps(estacionalidad_labels, ensure_ascii=False),
        'estacionalidad_valores_json': json.dumps(estacionalidad_valores, ensure_ascii=False),

        'clientes': opciones['clientes'],
        'vendedores': opciones['vendedores'],
        'categorias': opciones['categorias'],
        'metodos_pago': opciones['metodos_pago'],

        'filtros': filtros,
        'filtros_activos': filtros_activos,
        'fecha_min': fecha_min,
        'fecha_max': fecha_max,
        'sin_resultados': df_ventas.empty and df_detalles.empty,
        'moneda': moneda,
    }

    return render(request, 'reportes/analitica_avanzada.html', context)