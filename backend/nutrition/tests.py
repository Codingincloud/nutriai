from django.contrib.auth.models import User
from django.core.management import call_command
from django.test import SimpleTestCase
from rest_framework.test import APITestCase

from users.models import UserProfile
from .allergies import FOOD_ALLERGENS, allowed_foods, read_allergies
from .models import Food


class ReadAllergiesTests(SimpleTestCase):
    def test_plural_case_and_wording(self):
        for text in ('nut', 'Nuts', ' NUTS ', 'peanuts', 'Tree nuts', 'severe nut allergy', 'cashews.', 'no nuts'):
            self.assertEqual(read_allergies(text), ({'nuts'}, []), text)
        self.assertEqual(read_allergies("Eggs; cow's milk / WHEAT"), ({'egg', 'dairy', 'gluten'}, []))
        self.assertEqual(read_allergies('seafood'), ({'fish', 'shellfish'}, []))

    def test_no_allergies(self):
        for text in ('', None, '  ', 'None', 'n/a', '-', 'No known allergies'):
            self.assertEqual(read_allergies(text), (set(), []), text)

    def test_misspelt_or_unsupported_is_reported(self):
        self.assertEqual(read_allergies('penuts, egg'), ({'egg'}, ['penuts']))
        self.assertEqual(read_allergies('egg and kiwi'), ({'egg'}, ['egg and kiwi']))
        # close to "wheat" and "pea", must not be guessed
        self.assertEqual(read_allergies('meat, pear')[1], ['meat', 'pear'])


class AllergyTableTests(APITestCase):
    @classmethod
    def setUpTestData(cls):
        call_command('import_foods', verbosity=0)

    def test_every_food_in_the_data_is_in_the_table(self):
        self.assertEqual(set(Food.objects.values_list('name', flat=True)), set(FOOD_ALLERGENS))

    def test_table_covers_the_flags_in_the_data(self):
        for flag, allergen in (('contains_nuts', 'nuts'), ('contains_dairy', 'dairy'),
                               ('contains_gluten', 'gluten'), ('contains_egg', 'egg')):
            for food in Food.objects.filter(**{flag: True}):
                self.assertIn(allergen, FOOD_ALLERGENS[food.name].split(), food.name)

    def test_unknown_food_is_not_allowed(self):
        Food.objects.create(name='New Dish', category='snack', calories=1, protein=1, carbohydrates=1, fat=1)
        names = [f.name for f in allowed_foods(Food.objects.all(), 'egg')]
        self.assertNotIn('New Dish', names)
        self.assertIn('Plain Rice', names)
        self.assertIn('New Dish', [f.name for f in allowed_foods(Food.objects.all(), '')])

    def test_profile_says_what_was_not_understood(self):
        user = User.objects.create_user('sita')
        UserProfile.objects.create(user=user)
        self.client.force_authenticate(user)
        res = self.client.put('/api/users/profile/', {'allergies': 'Eggs, penuts'}, format='json')
        self.assertEqual(res.data['allergy_check']['excluded'], ['egg'])
        self.assertEqual(res.data['allergy_check']['not_understood'], ['penuts'])
