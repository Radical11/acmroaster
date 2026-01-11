from django.conf import settings
from django.contrib.auth.models import User
from django.shortcuts import get_object_or_404, render
from rest_framework import viewsets, permissions, status
from rest_framework.authtoken.models import Token
from rest_framework.decorators import api_view, permission_classes, throttle_classes
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView
from .models import Resume, UserProfile, RoastLog
from .serializers import ResumeSerializer


# Public pages for the production frontend.
def landing(request):
    return render(request, "resumes/landing.html")


def login_page(request):
    return render(request, "resumes/login.html")


def signup_page(request):
    return render(request, "resumes/signup.html")


def app_dashboard(request):
    """Resumes page (upload + list)."""
    return render(request, "resumes/app.html")


def app_key(request):
    """API key management page."""
    return render(request, "resumes/app_key.html")


def app_roast(request):
    """Roast page with resume picker and roast output."""
    return render(request, "resumes/app_roast.html")


# Legacy single-page frontend (kept for now; can be removed later if unused).
def frontend(request):
    return render(request, "resumes/frontend.html")


def _get_genai_client(api_key: str):
    """Return a Gemini client."""
    import google.genai as genai

    return genai.Client(api_key=api_key)


class ResumeViewSet(viewsets.ModelViewSet):
    serializer_class = ResumeSerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        # Each user only sees their own resumes
        return Resume.objects.filter(user=self.request.user).order_by('-uploaded_at')

    def perform_create(self, serializer):
        # Attach the logged-in user to the resume
        serializer.save(user=self.request.user)


class RegisterView(APIView):
    permission_classes = [permissions.AllowAny]

    def post(self, request):
        username = request.data.get('username')
        email = request.data.get('email', '')
        password = request.data.get('password')
        gemini_api_key = request.data.get('gemini_api_key', '')

        if not username or not password:
            return Response(
                {'error': 'Username and password are required.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        if User.objects.filter(username=username).exists():
            return Response(
                {'error': 'Username is already taken.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        user = User.objects.create_user(username=username, email=email, password=password)
        token, _ = Token.objects.get_or_create(user=user)

        # Optionally store an initial Gemini API key when registering.
        if gemini_api_key:
            profile, _ = UserProfile.objects.get_or_create(user=user)
            profile.gemini_api_key = gemini_api_key
            profile.save()

        return Response({'token': token.key}, status=status.HTTP_201_CREATED)


class GeminiKeyView(APIView):
    """Store a Gemini API key per user."""

    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        profile, _ = UserProfile.objects.get_or_create(user=request.user)
        has_key = bool(profile.gemini_api_key)
        return Response({'has_key': has_key})

    def post(self, request):
        gemini_api_key = request.data.get('gemini_api_key')
        if not gemini_api_key:
            return Response(
                {'error': 'gemini_api_key is required.'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        profile, _ = UserProfile.objects.get_or_create(user=request.user)
        profile.gemini_api_key = gemini_api_key
        profile.save()
        return Response({'detail': 'Gemini API key saved.'}, status=status.HTTP_200_OK)

    def delete(self, request):
        profile, _ = UserProfile.objects.get_or_create(user=request.user)
        profile.gemini_api_key = ''
        profile.save()
        return Response({'detail': 'Gemini API key removed.'}, status=status.HTTP_200_OK)


@api_view(['POST'])
@permission_classes([permissions.IsAuthenticated])
@throttle_classes([ScopedRateThrottle])
def roast_resume(request, pk):
    """Roast a resume using Gemini and log the result."""
    profile, _ = UserProfile.objects.get_or_create(user=request.user)
    api_key = profile.gemini_api_key or request.data.get('api_key') or settings.GEMINI_API_KEY

    if not api_key:
        return Response(
            {
                'error': 'No Gemini API key configured. '
                         'Set your key via POST /api/auth/gemini-key/.',
            },
            status=status.HTTP_400_BAD_REQUEST,
        )

    try:
        client = _get_genai_client(api_key)
        # Only allow the owner's resume
        resume = get_object_or_404(Resume, pk=pk, user=request.user)
        prompt = f"Roast this resume in a funny, constructive way: {resume.resume_text}"
        response = client.models.generate_content(
            model="gemini-2.5-flash",
            contents=prompt,
        )
        roast = response.text
        resume.roast = roast
        resume.save()

        # Audit log: successful roast
        RoastLog.objects.create(
            user=request.user,
            resume=resume,
            success=True,
        )

        return Response({'roast': roast})
    except Exception as e:
        error_str = str(e)
        lowered = error_str.lower()

        error_code = 'internal_error'
        status_code = status.HTTP_500_INTERNAL_SERVER_ERROR
        client_message = 'An unexpected error occurred while roasting the resume.'

        if any(t in lowered for t in ['invalid api key', 'invalid key', 'unauthorized', '401', 'forbidden', '403', 'permission']):
            error_code = 'invalid_api_key'
            status_code = status.HTTP_401_UNAUTHORIZED
            client_message = 'Invalid or unauthorized Gemini API key.'
        elif any(t in lowered for t in ['quota', 'rate limit', 'rate-limit', 'too many requests', '429']):
            error_code = 'quota_exceeded'
            status_code = status.HTTP_429_TOO_MANY_REQUESTS
            client_message = 'Gemini quota or rate limit exceeded. Please try again later.'
        elif 'overloaded' in lowered or '503' in lowered:
            error_code = 'model_overloaded'
            status_code = status.HTTP_503_SERVICE_UNAVAILABLE
            client_message = 'The AI model is currently overloaded. Please try again later.'

        # Try to attach a resume to the log if it exists for this user.
        resume = None
        try:
            resume = get_object_or_404(Resume, pk=pk, user=request.user)
        except Exception:
            resume = None

        RoastLog.objects.create(
            user=request.user,
            resume=resume if resume is not None else Resume.objects.filter(pk=pk).first(),
            success=False,
            error_code=error_code,
            error_message=error_str[:2000],
        )

        return Response({'error': client_message}, status=status_code)
