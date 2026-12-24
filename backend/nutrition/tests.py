from django.contrib.auth.models import User
from django.core.management import call_command
from django.test import SimpleTestCase
from rest_framework.test import APITestCase

from users.models import UserProfile
from .allergies import ALLERGY_WORDS, FOOD_ALLERGENS, REPLY_WORDS, _plain, allowed_foods, read_allergies
from .models import Food, MealLog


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

    def test_similar_dishes_agree(self):
        def contains(name):
            return set(FOOD_ALLERGENS[name].split())
        for name in ('Masoor Dal Cooked', 'Mung Dal Cooked', 'Chana Dal Cooked', 'Rajma Cooked', 'Kwati'):
            self.assertLessEqual(contains('Dal Bhat'), contains(name), name)
        for name in ('Buff Momo', 'Chicken Momo', 'Veg Momo', 'Fried Buff Momo'):
            self.assertLessEqual(contains('Tomato Achar'), contains(name), name)
        self.assertEqual(contains('Paneer Curry') - contains('Kerau Paneer'), set())
        self.assertEqual(contains('Pakoda') - contains('Aloo Chop'), set())

    def test_cooked_dals_are_not_allowed_with_dairy_or_mustard(self):
        for allergies in ('dairy', 'mustard'):
            names = {f.name for f in allowed_foods(Food.objects.all(), allergies)}
            self.assertFalse(names & {'Dal Bhat', 'Masoor Dal Cooked', 'Mung Dal Cooked', 'Chana Dal Cooked',
                                      'Rajma Cooked', 'Kwati'}, allergies)
            self.assertIn('Plain Rice', names)

    def test_general_dish_names_cover_every_dish_of_that_kind(self):
        for word, nepali in (('momo', 'मम'), ('dal', 'दाल'), ('achar', 'अचार')):
            self.assertEqual(REPLY_WORDS[word], REPLY_WORDS[nepali])
            for name, contains in FOOD_ALLERGENS.items():
                if word in name.lower().split():
                    self.assertLessEqual(set(contains.split()), set(REPLY_WORDS[word].split()), name)

    def test_reply_words_are_written_the_way_replies_are_compared(self):
        for word, contains in REPLY_WORDS.items():
            self.assertEqual(word, _plain(word))
            self.assertLessEqual(set(contains.split()), set(ALLERGY_WORDS), word)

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


class PortionTests(APITestCase):
    """Food values are per 100 g, whatever the usual serving size is."""

    @classmethod
    def setUpTestData(cls):
        call_command('import_foods', verbosity=0)
        cls.user = User.objects.create_user('sita')

    def setUp(self):
        self.client.force_authenticate(self.user)

    def log(self, name, grams):
        food = Food.objects.get(name=name)
        return self.client.post('/api/nutrition/logs/', {'food': food.id, 'meal_type': 'lunch', 'quantity_g': grams}).data

    def test_totals_are_per_100g(self):
        rice = self.log('Plain Rice', 200)       # 130 kcal per 100 g, usual serving 200 g
        self.assertEqual(rice['total_calories'], 260)
        self.assertEqual(rice['total_carbs'], 56)
        oil = self.log('Mustard Oil', 14)        # 884 kcal per 100 g, usual serving 14 g
        self.assertEqual(oil['total_calories'], 123.76)
        self.assertEqual(oil['total_fat'], 14)

        daily = self.client.get('/api/nutrition/daily-summary/').data
        self.assertEqual(daily['total_calories'], 383.8)
        weekly = self.client.get('/api/nutrition/weekly-summary/').data
        self.assertEqual(weekly[-1]['calories'], 383.8)

    def test_recommendation_budget_uses_the_same_maths(self):
        from recommendations.views import _get_budget
        self.log('Plain Rice', 200)
        self.assertEqual(_get_budget(self.user)[4], 2000 - 260)

    def test_nutrients_never_weigh_more_than_the_portion(self):
        for food in Food.objects.all():
            log = MealLog(food=food, quantity_g=food.serving_size_g)
            macros = log.nutrient('protein') + log.nutrient('carbohydrates') + log.nutrient('fat')
            self.assertLessEqual(macros, food.serving_size_g, food.name)
