from django.db import models
from django.utils import timezone
from catalogos.models import Cliente, Vendedor, Sucursal


class Prospecto(models.Model):
    ESTATUS_CHOICES = [
        ('nuevo', 'Nuevo'),
        ('contactado', 'Contactado'),
        ('interesado', 'Interesado'),
        ('propuesta', 'Propuesta'),
        ('cerrado', 'Cerrado'),
        ('perdido', 'Perdido'),
    ]

    nombre = models.CharField(max_length=150)
    empresa = models.CharField(max_length=150, blank=True, null=True)
    telefono = models.CharField(max_length=20, blank=True, null=True)
    correo = models.EmailField(blank=True, null=True)
    ciudad = models.CharField(max_length=100, blank=True, null=True)
    estado = models.CharField(max_length=100, blank=True, null=True)

    vendedor = models.ForeignKey(
        Vendedor,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='prospectos'
    )

    sucursal = models.ForeignKey(
        Sucursal,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='prospectos'
    )

    estatus = models.CharField(
        max_length=20,
        choices=ESTATUS_CHOICES,
        default='nuevo'
    )

    valor_estimado = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    origen = models.CharField(max_length=100, blank=True, null=True)
    fecha_creacion = models.DateTimeField(auto_now_add=True)
    proxima_accion = models.DateField(blank=True, null=True)
    observaciones = models.TextField(blank=True, null=True)
    activo = models.BooleanField(default=True)

    convertido_a_cliente = models.BooleanField(default=False)
    fecha_conversion = models.DateTimeField(blank=True, null=True)
    cliente = models.ForeignKey(
        Cliente,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='prospectos_origen'
    )

    class Meta:
        verbose_name = 'Prospecto'
        verbose_name_plural = 'Prospectos'
        ordering = ['-fecha_creacion']

    def __str__(self):
        return f"{self.nombre} - {self.get_estatus_display()}"

    @property
    def score_base(self):
        score = 0

        if self.correo:
            score += 10
        if self.telefono:
            score += 10
        if self.empresa:
            score += 10
        if self.vendedor:
            score += 10
        if self.sucursal:
            score += 10
        if self.valor_estimado >= 100000:
            score += 25
        elif self.valor_estimado >= 30000:
            score += 15
        elif self.valor_estimado > 0:
            score += 10

        if self.estatus == 'nuevo':
            score += 5
        elif self.estatus == 'contactado':
            score += 10
        elif self.estatus == 'interesado':
            score += 20
        elif self.estatus == 'propuesta':
            score += 30
        elif self.estatus == 'cerrado':
            score += 40

        return min(score, 100)


class NotaCRM(models.Model):
    cliente = models.ForeignKey(
        Cliente,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name='notas_crm'
    )
    prospecto = models.ForeignKey(
        Prospecto,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name='notas'
    )
    vendedor = models.ForeignKey(
        Vendedor,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='notas_crm'
    )

    titulo = models.CharField(max_length=150)
    nota = models.TextField()
    fecha = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = 'Nota CRM'
        verbose_name_plural = 'Notas CRM'
        ordering = ['-fecha']

    def __str__(self):
        return self.titulo


class RecordatorioSeguimiento(models.Model):
    ESTADO_CHOICES = [
        ('pendiente', 'Pendiente'),
        ('realizado', 'Realizado'),
        ('cancelado', 'Cancelado'),
    ]

    cliente = models.ForeignKey(
        Cliente,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name='recordatorios'
    )
    prospecto = models.ForeignKey(
        Prospecto,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name='recordatorios'
    )
    vendedor = models.ForeignKey(
        Vendedor,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='recordatorios'
    )

    asunto = models.CharField(max_length=150)
    descripcion = models.TextField(blank=True, null=True)
    fecha_programada = models.DateField()
    estado = models.CharField(max_length=20, choices=ESTADO_CHOICES, default='pendiente')
    creado_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = 'Recordatorio de seguimiento'
        verbose_name_plural = 'Recordatorios de seguimiento'
        ordering = ['fecha_programada', '-creado_en']

    def __str__(self):
        return self.asunto

    @property
    def vencido(self):
        return self.estado == 'pendiente' and self.fecha_programada < timezone.localdate()