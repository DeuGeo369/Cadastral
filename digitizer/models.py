from django.contrib.gis.db import models

# Create your models here.

class SheetMap(models.Model):
    file = models.FileField(upload_to='sheet/')
    png_path = models.CharField(max_length=255, blank=True, null=True, help_text="Path to generated PNG preview")
    district = models.CharField(max_length=100, blank=True, null=True)
    vdc_name = models.CharField(max_length=100, blank=True, null=True, help_text="GAPA/NAPA")
    ward_no = models.CharField(max_length=20, blank=True, null=True)
    dpi = models.PositiveIntegerField(default=300, help_text=" (200,300,600)")
    scale = models.PositiveIntegerField(default=2500, help_text="(500,1250,2500)")
    created_at = models.DateTimeField(auto_now_add=True)
    sheetno = models.CharField(max_length=100)

    def __str__(self):
        return f"Sheet {self.sheetno} - {self.vdc_name} (Ward {self.ward_no})"


class OldWards(models.Model):
    id = models.AutoField(primary_key=True)
    ward_no = models.CharField(max_length=20, blank=True, null=True)
    vdc_name = models.CharField(max_length=100)
    district = models.CharField(max_length=100)
    province = models.CharField(max_length=100)
    geometry = models.MultiPolygonField(srid=4326)

    def __str__(self):
        return f"Ward {self.ward_no} - {self.vdc_name}"

    class Meta:
        verbose_name = "Old Ward"
        verbose_name_plural = "Old Wards"
        ordering = ['ward_no']


class NewWards(models.Model):
    id = models.AutoField(primary_key=True)
    ward_no = models.CharField(max_length=100)
    vdc_name = models.CharField(max_length=100)
    district = models.CharField(max_length=100)
    province = models.CharField(max_length=100)
    geometry = models.MultiPolygonField(srid=4326)

    def __str__(self):
        return f"Ward {self.ward_no} - {self.vdc_name}"

    class Meta:
        verbose_name = "New Ward"
        verbose_name_plural = "New Wards"
        ordering = ['ward_no']



class CadastralFeature(models.Model):
    name = models.CharField(max_length=100,null=True, blank=True)
    parcel_no = models.CharField(max_length=50,null=True, blank=True)
    ward_no = models.CharField(max_length=100, null=True, blank=True, default='Unknown')
    vdc_name = models.CharField(max_length=100, null=True, blank=True, default='Unknown')
    district = models.CharField(max_length=100, null=True, blank=True, default='Unknown')
    province = models.CharField(max_length=100, null=True, blank=True, default='Province 3')
    owner = models.CharField(max_length=100, blank=True)
    area_Lalpurga_msq = models.FloatField(null=True, blank=True)
    area_sq_msq = models.FloatField(null=True, blank=True)
    area_sq_rapd= models.CharField(null=True, blank=True)
    geometry = models.PolygonField(srid=4326)

    def __str__(self):
        return f"{self.name} - {self.parcel_no}"