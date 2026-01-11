from django.contrib.auth.models import User
from django.urls import reverse
from unittest.mock import patch, MagicMock

from rest_framework import status
from rest_framework.test import APITestCase

from .models import Resume, UserProfile, RoastLog


class AuthTests(APITestCase):
    def test_register_and_login_returns_token(self):
        register_url = reverse('register')
        data = {
            'username': 'testuser',
            'email': 'test@example.com',
            'password': 'pass1234',
        }
        response = self.client.post(register_url, data, format='json')
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertIn('token', response.data)
        token = response.data['token']
        self.assertTrue(token)

        login_url = reverse('login')
        login_resp = self.client.post(
            login_url,
            {'username': 'testuser', 'password': 'pass1234'},
            format='json',
        )
        self.assertEqual(login_resp.status_code, status.HTTP_200_OK)
        self.assertIn('token', login_resp.data)


class GeminiKeyTests(APITestCase):
    def setUp(self):
        self.user = User.objects.create_user(username='user', password='pass1234')
        self.client.force_authenticate(user=self.user)

    def test_set_get_and_delete_gemini_key(self):
        url = reverse('gemini_key')

        # Initially no key
        resp_initial = self.client.get(url)
        self.assertEqual(resp_initial.status_code, status.HTTP_200_OK)
        self.assertFalse(resp_initial.data['has_key'])

        # Set key
        resp_set = self.client.post(url, {'gemini_api_key': 'dummy-key'}, format='json')
        self.assertEqual(resp_set.status_code, status.HTTP_200_OK)

        profile = UserProfile.objects.get(user=self.user)
        self.assertEqual(profile.gemini_api_key, 'dummy-key')

        # Now has_key should be True
        resp_after = self.client.get(url)
        self.assertTrue(resp_after.data['has_key'])

        # Delete key
        resp_del = self.client.delete(url)
        self.assertEqual(resp_del.status_code, status.HTTP_200_OK)
        profile.refresh_from_db()
        self.assertEqual(profile.gemini_api_key, '')


class ResumeAndRoastTests(APITestCase):
    def setUp(self):
        self.user = User.objects.create_user(username='roaster', password='pass1234')
        self.client.force_authenticate(user=self.user)

    def _create_resume(self):
        url = reverse('resume-list')
        data = {
            'name': 'Test User',
            'email': 'test@example.com',
            'resume_text': 'A short resume for testing purposes.',
        }
        resp = self.client.post(url, data, format='json')
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED)
        self.assertIn('id', resp.data)
        return resp.data['id']

    @patch('resumes.views._get_genai_client')
    def test_roast_with_stored_key_creates_roast_and_log(self, mock_get_client):
        # Store a key for the user
        gemini_url = reverse('gemini_key')
        self.client.post(gemini_url, {'gemini_api_key': 'dummy-key'}, format='json')

        resume_id = self._create_resume()

        # Mock Gemini client response
        mock_client = MagicMock()
        mock_response = MagicMock()
        mock_response.text = 'Mock roast text.'
        mock_client.models.generate_content.return_value = mock_response
        mock_get_client.return_value = mock_client

        roast_url = reverse('roast_resume', kwargs={'pk': resume_id})
        resp = self.client.post(roast_url, {}, format='json')
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertEqual(resp.data['roast'], 'Mock roast text.')

        resume = Resume.objects.get(pk=resume_id)
        self.assertEqual(resume.roast, 'Mock roast text.')

        logs = RoastLog.objects.filter(user=self.user, resume=resume, success=True)
        self.assertEqual(logs.count(), 1)

    def test_roast_without_key_returns_error(self):
        resume_id = self._create_resume()
        roast_url = reverse('roast_resume', kwargs={'pk': resume_id})
        resp = self.client.post(roast_url, {}, format='json')
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('error', resp.data)

    @patch('resumes.views._get_genai_client')
    def test_invalid_api_key_is_classified_and_logged(self, mock_get_client):
        # Save a key first
        gemini_url = reverse('gemini_key')
        self.client.post(gemini_url, {'gemini_api_key': 'dummy-key'}, format='json')

        resume_id = self._create_resume()

        # Configure the mock to raise an invalid API key error
        mock_client = MagicMock()
        mock_client.models.generate_content.side_effect = Exception('invalid api key')
        mock_get_client.return_value = mock_client

        roast_url = reverse('roast_resume', kwargs={'pk': resume_id})
        resp = self.client.post(roast_url, {}, format='json')
        self.assertEqual(resp.status_code, status.HTTP_401_UNAUTHORIZED)
        self.assertIn('error', resp.data)

        resume = Resume.objects.get(pk=resume_id)
        log = RoastLog.objects.filter(user=self.user, resume=resume, success=False).first()
        self.assertIsNotNone(log)
        self.assertEqual(log.error_code, 'invalid_api_key')

    def test_unauthenticated_cannot_access_roast_endpoint(self):
        # New client without auth
        client = self.client.__class__()
        resume = Resume.objects.create(
            user=self.user,
            name='Test User',
            email='test@example.com',
            resume_text='Some resume text',
        )
        roast_url = reverse('roast_resume', kwargs={'pk': resume.pk})
        resp = client.post(roast_url, {}, format='json')
        self.assertIn(resp.status_code, (status.HTTP_401_UNAUTHORIZED, status.HTTP_403_FORBIDDEN))
