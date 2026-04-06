from django import forms
from .models import Prospecto


class ProspectoForm(forms.ModelForm):
    class Meta:
        model = Prospecto
        fields = [
            'nombre',
            'empresa',
            'telefono',
            'correo',
            'ciudad',
            'estado',
            'vendedor',
            'sucursal',
            'estatus',
            'valor_estimado',
            'origen',
            'proxima_accion',
            'observaciones',
            'activo',
        ]
        widgets = {
            'nombre': forms.TextInput(attrs={'class': 'form-control'}),
            'empresa': forms.TextInput(attrs={'class': 'form-control'}),
            'telefono': forms.TextInput(attrs={'class': 'form-control'}),
            'correo': forms.EmailInput(attrs={'class': 'form-control'}),
            'ciudad': forms.TextInput(attrs={'class': 'form-control'}),
            'estado': forms.TextInput(attrs={'class': 'form-control'}),
            'vendedor': forms.Select(attrs={'class': 'form-control'}),
            'sucursal': forms.Select(attrs={'class': 'form-control'}),
            'estatus': forms.Select(attrs={'class': 'form-control'}),
            'valor_estimado': forms.NumberInput(attrs={'class': 'form-control', 'step': '0.01'}),
            'origen': forms.TextInput(attrs={'class': 'form-control'}),
            'proxima_accion': forms.DateInput(attrs={'class': 'form-control', 'type': 'date'}),
            'observaciones': forms.Textarea(attrs={'class': 'form-control', 'rows': 4}),
            'activo': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
        }