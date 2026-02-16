from rest_framework import serializers
from .models import CadastralFeature

class CadastralFeatureSerializer(serializers.ModelSerializer):
    class Meta:
        model = CadastralFeature
        fields = '__all__'