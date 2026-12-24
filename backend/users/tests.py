from django.contrib.auth.models import User
from django.core.management import CommandError, call_command
from django.test import override_settings
from rest_framework.test import APITestCase


class SeedDemoUserTests(APITestCase):
    @override_settings(DEBUG=True)
    def test_readme_steps_give_a_working_demo_login(self):
        call_command('seed_demo_user', verbosity=0)
        call_command('seed_weight_history', verbosity=0)
        res = self.client.post('/api/users/login/', {'username': 'demo', 'password': 'nutriai123'})
        self.assertEqual(res.status_code, 200)
        user = User.objects.get(username='demo')
        self.assertTrue(user.profile.calorie_target)
        self.assertEqual(user.weight_records.count(), 12)

    @override_settings(DEBUG=True)
    def test_existing_demo_user_is_not_changed(self):
        User.objects.create_user('demo', password='my-own-password')
        call_command('seed_demo_user', verbosity=0)
        self.assertTrue(User.objects.get(username='demo').check_password('my-own-password'))

    def test_refuses_outside_debug(self):
        with self.assertRaises(CommandError):
            call_command('seed_demo_user', verbosity=0)
        self.assertFalse(User.objects.exists())
