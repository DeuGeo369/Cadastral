from django import forms
from .models import SheetMap, OldWards

from django import forms

class OldWardsForm(forms.Form):
    district = forms.CharField(widget=forms.Select(attrs={'id': 'id_district'}))
    vdc_name = forms.CharField(widget=forms.Select(attrs={'id': 'id_vdc_name'}))
    ward_no = forms.IntegerField(widget=forms.Select(attrs={'id': 'id_ward_no'}))

class SheetMapForm(forms.ModelForm):
    class Meta:
        model = SheetMap
        fields = ['file','dpi','scale']