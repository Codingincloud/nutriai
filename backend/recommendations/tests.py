from unittest import mock

from django.contrib.auth.models import User
from django.core.management import call_command
from rest_framework.test import APITestCase

from nutrition.models import Food
from users.models import UserProfile
from .ml.recommender import get_recommendations


class RecommendationAllergyTests(APITestCase):
    @classmethod
    def setUpTestData(cls):
        call_command('import_foods', verbosity=0)
        cls.user = User.objects.create_user('sita')
        cls.profile = UserProfile.objects.create(user=cls.user)

    def setUp(self):
        # The trained .pkl files are not in git, so score without them
        for name, value in (('_load', lambda path: None), ('XGB_MODEL', None), ('RF_MODEL', None)):
            patcher = mock.patch(f'recommendations.views.{name}', value)
            patcher.start()
            self.addCleanup(patcher.stop)
        self.client.force_authenticate(self.user)

    def recommend(self, allergies):
        self.profile.allergies = allergies
        self.profile.save()
        self.user.refresh_from_db()
        data = self.client.get('/api/recommendations/generate/').data
        return data if isinstance(data, list) else data['results']

    def test_allergens_are_never_recommended(self):
        dals = {'Masoor Dal', 'Mung Dal', 'Masoor Dal Cooked', 'Kwati'}
        for food in Food.objects.filter(name__in=dals):
            self.client.post(f'/api/recommendations/{food.id}/feedback/', {'feedback': 'liked'})
        self.assertTrue(dals <= {f['name'] for f in self.recommend('')})
        for allergies in ('lentils', 'Lentil', 'LEGUMES', 'dal'):
            names = {f['name'] for f in self.recommend(allergies)}
            self.assertTrue(names)
            self.assertFalse(dals & names, allergies)

    def test_flagged_allergens_are_excluded_even_when_liked(self):
        for allergies, flag in (('Eggs', 'contains_egg'), ('milk', 'contains_dairy'),
                                ('Wheat', 'contains_gluten'), ('peanuts', 'contains_nuts')):
            bad = Food.objects.filter(**{flag: True})
            for food in bad:
                self.client.post(f'/api/recommendations/{food.id}/feedback/', {'feedback': 'liked'})
            names = {f['name'] for f in self.recommend(allergies)}
            self.assertTrue(names)
            self.assertFalse(names & set(bad.values_list('name', flat=True)), allergies)

    def test_nothing_is_recommended_when_allergy_is_not_understood(self):
        self.assertEqual(self.recommend('penuts'), [])
        data = self.client.get('/api/recommendations/generate/').data
        self.assertEqual(data['allergy_check']['not_understood'], ['penuts'])

    def test_simple_recommender_uses_the_same_filter(self):
        self.profile.allergies = 'Sesame seeds, Lentils'
        self.profile.save()
        names = {r['name'] for r in get_recommendations(self.user, limit=200)}
        self.assertTrue(names)
        self.assertFalse(names & {'Til ko Achar', 'Kakro ko Achar', 'Masoor Dal'})

    def test_budget_fit_is_its_own_score(self):
        self.recommend('')
        for food in self.client.get('/api/recommendations/generate/').data['results']:
            # No trained model in tests: 50% of 0.5 quality + 30% budget fit + 20% of 0.5 preference
            self.assertAlmostEqual(food['score'], 0.25 + 0.30 * food['budget_fit'] / 100 + 0.10, delta=0.003)
            self.assertNotEqual(food['budget_fit'], food['match_percent'])
