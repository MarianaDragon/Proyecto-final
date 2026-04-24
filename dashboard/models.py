from django.db import models


class IndicadorMercado(models.Model):
    fecha = models.DateField(auto_now_add=True)
    usd_mxn = models.DecimalField(max_digits=10, decimal_places=2)
    inflacion = models.DecimalField(max_digits=5, decimal_places=2)
    demanda = models.IntegerField()
    costo_insumos = models.DecimalField(max_digits=10, decimal_places=2)

    class Meta:
        ordering = ['-fecha']
        verbose_name = 'Indicador de mercado'
        verbose_name_plural = 'Indicadores de mercado'

    def __str__(self):
        return f"{self.fecha} | USD {self.usd_mxn} | Inflación {self.inflacion}%"