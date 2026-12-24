"""
Management command to create the demo user from the README (demo / nutriai123).
Profile matches seed_weight_history: maintain_weight at 70.0 kg
Run with: python manage.py seed_demo_user
"""
from django.conf import settings
from django.contrib.auth.models import User
from django.core.management.base import BaseCommand, CommandError
from users.models import UserProfile


class Command(BaseCommand):
    help = 'Create the demo user (local development only, the password is public)'

    def handle(self, *args, **kwargs):
        if not settings.DEBUG:
            raise CommandError('The demo password is public, so this only runs with DEBUG=True.')

        if User.objects.filter(username='demo').exists():
            self.stdout.write('User "demo" already exists. Nothing changed.')
            return

        user = User.objects.create_user('demo', password='nutriai123')
        UserProfile.objects.create(
            user=user, age=22, gender='male', height_cm=172, weight_kg=70.0, goal_weight_kg=70.0,
            activity_level='lightly_active', health_goal='maintain_weight',
        )
        self.stdout.write(self.style.SUCCESS('Created user demo / nutriai123'))
