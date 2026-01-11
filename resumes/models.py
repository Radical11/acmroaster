from django.conf import settings
from django.core.validators import MaxLengthValidator
from django.db import models


class UserProfile(models.Model):
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='profile',
    )
    # Store the user's personal Gemini API key.
    # In a real production app you would want to encrypt this.
    gemini_api_key = models.CharField(max_length=255, blank=True, default='')

    def __str__(self):
        return f"Profile for {self.user.username}"


class Resume(models.Model):
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='resumes',
    )
    name = models.CharField(max_length=100)
    email = models.EmailField()
    # Limit size to keep prompts reasonable and avoid abuse.
    resume_text = models.TextField(
        default='',
        validators=[MaxLengthValidator(5000)],
    )
    roast = models.TextField(blank=True, null=True)
    uploaded_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.name


class RoastLog(models.Model):
    """Simple audit log for roast attempts (success and failure)."""

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='roast_logs',
    )
    resume = models.ForeignKey(
        'Resume',
        on_delete=models.CASCADE,
        related_name='roast_logs',
    )
    created_at = models.DateTimeField(auto_now_add=True)
    success = models.BooleanField(default=False)
    error_code = models.CharField(max_length=50, blank=True, default='')
    error_message = models.TextField(blank=True, default='')

    def __str__(self):
        status_label = 'success' if self.success else 'failure'
        return f"Roast {status_label} for {self.user} on resume {self.resume_id} at {self.created_at}"
