from rest_framework import serializers
from .models import Resume


class ResumeSerializer(serializers.ModelSerializer):
    class Meta:
        model = Resume
        fields = ['id', 'user', 'name', 'email', 'resume_text', 'roast', 'uploaded_at']
        read_only_fields = ['id', 'user', 'roast', 'uploaded_at']
