from decimal import Decimal
from pathlib import Path

import openpyxl
from django.conf import settings
from django.core.management.base import BaseCommand
from django.utils.dateparse import parse_date
from django.utils.timezone import make_aware
from datetime import datetime

from catalogos.models import (
    Categoria,
    Cliente,
    MetodoPago,
    Producto,
    Sucursal,
    Vendedor,
)
from ventas.models import Venta, DetalleVenta


class Command(BaseCommand):
    help = "Importa ventas desde el archivo Excel al sistema Django, con soporte multimoneda."

    def handle(self, *args, **kwargs):
        archivo_excel = Path(settings.BASE_DIR) / "Dashboard2021_50000_registros.xlsx"

        if not archivo_excel.exists():
            self.stdout.write(self.style.ERROR(f"No se encontró el archivo: {archivo_excel}"))
            return

        wb = openpyxl.load_workbook(archivo_excel, data_only=True)
        ws = wb["BaseDeDatos"]

        self.stdout.write(self.style.WARNING("Iniciando importación..."))

        # Tipos de cambio base para homologación interna
        tipos_cambio = {
            "MXN": Decimal("1.0000"),
            "USD": Decimal("20.0000"),
            "EUR": Decimal("22.2200"),
        }

        registros_procesados = 0
        registros_creados = 0
        errores = 0

        # Saltamos encabezado
        for fila in ws.iter_rows(min_row=3, values_only=True):
            try:
                # Columnas esperadas:
                # Documento, Fecha, id_cliente, Cliente, Ciudad, Provincia, Vendedor,
                # Empresa, Forma de pago, Producto, Categoría, Precio, Cantidad, Ventas, Moneda

                documento = fila[0]
                fecha_excel = fila[1]
                id_cliente_excel = fila[2]
                nombre_cliente = fila[3]
                ciudad = fila[4]
                provincia = fila[5]
                nombre_vendedor = fila[6]
                empresa = fila[7]
                forma_pago = fila[8]
                nombre_producto = fila[9]
                nombre_categoria = fila[10]
                precio = fila[11]
                cantidad = fila[12]
                ventas_total = fila[13]
                moneda = fila[14] or "MXN"

                if not documento or not nombre_cliente or not nombre_producto:
                    continue

                moneda = str(moneda).strip().upper()
                tipo_cambio = tipos_cambio.get(moneda, Decimal("1.0000"))

                # Fecha
                if isinstance(fecha_excel, datetime):
                    fecha_dt = fecha_excel
                else:
                    fecha_parseada = parse_date(str(fecha_excel))
                    if not fecha_parseada:
                        raise ValueError(f"Fecha inválida: {fecha_excel}")
                    fecha_dt = datetime.combine(fecha_parseada, datetime.min.time())

                fecha_dt = make_aware(fecha_dt)

                # Catálogos
                categoria, _ = Categoria.objects.get_or_create(
                    nombre=str(nombre_categoria).strip(),
                    defaults={"activo": True}
                )

                producto, _ = Producto.objects.get_or_create(
                    codigo=f"PROD-{str(nombre_producto).strip().upper().replace(' ', '-')}",
                    defaults={
                        "nombre": str(nombre_producto).strip(),
                        "categoria": categoria,
                        "precio": Decimal(str(precio or 0)),
                        "stock": 100,
                        "activo": True,
                    }
                )

                metodo_pago, _ = MetodoPago.objects.get_or_create(
                    nombre=str(forma_pago).strip(),
                    defaults={"activo": True}
                )

                cliente, _ = Cliente.objects.get_or_create(
                    nombre=str(nombre_cliente).strip(),
                    defaults={
                        "correo": None,
                        "telefono": None,
                        "ciudad": str(ciudad).strip() if ciudad else "",
                        "estado": str(provincia).strip() if provincia else "",
                        "pais": "Internacional",
                        "activo": True,
                    }
                )

                sucursal, _ = Sucursal.objects.get_or_create(
                    nombre=str(empresa).strip(),
                    ciudad=str(ciudad).strip() if ciudad else "",
                    estado=str(provincia).strip() if provincia else "",
                    pais="Internacional",
                    defaults={
                        "direccion": "",
                        "activo": True
                    }
                )

                nombre_vendedor_limpio = str(nombre_vendedor).strip()

                vendedor = Vendedor.objects.filter(
                    nombre__iexact=nombre_vendedor_limpio
                ).first()

                if not vendedor:
                    vendedor = Vendedor.objects.create(
                        nombre=nombre_vendedor_limpio,
                        sucursal=sucursal,
                        correo=None,
                        telefono=None,
                        activo=True,
                    )

                folio = f"VTA-{documento}"

                # Evitar duplicados
                if Venta.objects.filter(folio=folio).exists():
                    registros_procesados += 1
                    continue

                subtotal = Decimal(str(ventas_total or 0))
                impuesto = Decimal("0.00")
                total = subtotal + impuesto

                venta = Venta.objects.create(
                    folio=folio,
                    fecha=fecha_dt,
                    cliente=cliente,
                    sucursal=sucursal,
                    vendedor=vendedor,
                    metodo_pago=metodo_pago,
                    moneda=moneda,
                    tipo_cambio=tipo_cambio,
                    subtotal=subtotal,
                    impuesto=impuesto,
                    total=total,
                    observaciones=f"Importado desde Excel | id_cliente fuente: {id_cliente_excel}"
                )

                DetalleVenta.objects.create(
                    venta=venta,
                    producto=producto,
                    cantidad=int(cantidad or 1),
                    precio_unitario=Decimal(str(precio or 0)),
                    subtotal=Decimal(str(ventas_total or 0))
                )

                registros_creados += 1
                registros_procesados += 1

                if registros_creados % 1000 == 0:
                    self.stdout.write(self.style.SUCCESS(f"{registros_creados} ventas importadas..."))

            except Exception as e:
                errores += 1
                self.stdout.write(self.style.ERROR(f"Error en fila: {fila} | {e}"))

        self.stdout.write(self.style.SUCCESS("Importación finalizada."))
        self.stdout.write(self.style.SUCCESS(f"Registros procesados: {registros_procesados}"))
        self.stdout.write(self.style.SUCCESS(f"Registros creados: {registros_creados}"))
        self.stdout.write(self.style.WARNING(f"Errores: {errores}"))