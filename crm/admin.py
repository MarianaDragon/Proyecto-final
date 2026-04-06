from django.contrib import admin
from .models import Prospecto, NotaCRM, RecordatorioSeguimiento


class NotaCRMInline(admin.TabularInline):
    model = NotaCRM
    extra = 0


class RecordatorioSeguimientoInline(admin.TabularInline):
    model = RecordatorioSeguimiento
    extra = 0


@admin.register(Prospecto)
class ProspectoAdmin(admin.ModelAdmin):
    list_display = (
        'id', 'nombre', 'empresa', 'telefono', 'correo',
        'vendedor', 'sucursal', 'estatus', 'valor_estimado',
        'proxima_accion', 'activo'
    )
    search_fields = ('nombre', 'empresa', 'telefono', 'correo', 'ciudad', 'estado')
    list_filter = ('estatus', 'activo', 'sucursal', 'vendedor', 'ciudad', 'estado')
    inlines = [NotaCRMInline, RecordatorioSeguimientoInline]


@admin.register(NotaCRM)
class NotaCRMAdmin(admin.ModelAdmin):
    list_display = ('id', 'titulo', 'cliente', 'prospecto', 'vendedor', 'fecha')
    search_fields = ('titulo', 'nota', 'cliente__nombre', 'prospecto__nombre', 'vendedor__nombre')
    list_filter = ('fecha', 'vendedor')


@admin.register(RecordatorioSeguimiento)
class RecordatorioSeguimientoAdmin(admin.ModelAdmin):
    list_display = ('id', 'asunto', 'cliente', 'prospecto', 'vendedor', 'fecha_programada', 'estado')
    search_fields = ('asunto', 'descripcion', 'cliente__nombre', 'prospecto__nombre', 'vendedor__nombre')
    list_filter = ('estado', 'fecha_programada', 'vendedor')