from unittest import mock

from django.contrib.auth.models import User
from django.core.management import call_command
from django.test import override_settings
from rest_framework.test import APITestCase

from users.models import UserProfile


@override_settings(GEMINI_API_KEY='test-key')
class ChatTests(APITestCase):
    @classmethod
    def setUpTestData(cls):
        call_command('import_foods', verbosity=0)
        cls.user = User.objects.create_user('sita')
        cls.profile = UserProfile.objects.create(user=cls.user)

    def ask(self, ai_reply='Eat well.', **profile):
        """Returns (prompt sent to Gemini, reply shown to the user). Gemini itself is mocked."""
        for field, value in profile.items():
            setattr(self.profile, field, value)
        self.profile.save()
        self.client.force_authenticate(User.objects.get(pk=self.user.pk))
        with mock.patch('assistant.views.genai') as genai:
            generate = genai.GenerativeModel.return_value.generate_content
            generate.return_value.text = ai_reply
            res = self.client.post('/api/assistant/chat/', {'message': 'What should I eat?'})
        return generate.call_args[0][0], res.data['reply']

    def test_foods_to_avoid_are_sent_to_the_ai(self):
        prompt, reply = self.ask(allergies='Eggs')
        self.assertIn('never suggest these foods: ', prompt)
        self.assertIn('Egg Curry', prompt)
        self.assertEqual(reply, 'Eat well.')

    def test_reply_naming_an_unsafe_food_gets_a_warning(self):
        _, reply = self.ask('Try til ko achar or boiled eggs with rice.', allergies='sesame')
        self.assertIn('Allergy check: this reply mentions Til ko Achar, which', reply)
        _, reply = self.ask('Try til ko achar or boiled eggs with rice.', allergies='')
        self.assertNotIn('Allergy check', reply)

    def test_reply_naming_the_allergen_or_a_general_dish_gets_a_warning(self):
        for allergies, ai_reply, named in (
                ('peanuts', 'Snack on a handful of roasted peanuts.', 'peanuts'),
                ('peanuts', 'Peanuts—a handful.', 'peanuts'),
                ('milk', 'Drink a glass of milk and some dahi.', 'milk, dahi'),
                ('sesame', 'Try momo with sesame achar.', 'sesame, achar, momo'),
                ('nuts', 'Try some **momos** with rice.', 'momos'),
                ('lentils', 'Have a bowl of dal with rice.', 'dal'),
                ('lentils', 'Try the Dal-Bhat.', 'Dal Bhat'),
                ('mustard', 'Vegetable curries are good.', 'curries'),
                ('gluten', 'Try fried buff momo.', 'Fried Buff Momo')):
            _, reply = self.ask(ai_reply, allergies=allergies)
            self.assertIn(f'Allergy check: this reply mentions {named}, which', reply)

    def test_reply_in_nepali_is_checked(self):
        for ai_reply, named in (('अन्डा र समय बजी खानुहोस्।', 'Samay Baji, Egg'),
                                ('समयबजीमा स्वाद छ।', 'Samay Baji'),
                                ('बिहान अण्डाको परिकार खानुहोस्।', 'अण्डाको')):
            _, reply = self.ask(ai_reply, allergies='egg')
            self.assertIn(f'Allergy check: this reply mentions {named}, which', reply)

    def test_reply_without_the_allergen_gets_no_warning(self):
        for allergies, ai_reply in (('eggs', 'Grilled eggplant with rice.'),
                                    ('nuts', 'Coconut water.'),
                                    ('gluten', 'Choose gluten-free grains such as rice.'),
                                    ('lentils', 'दालचिनी चिया।'),        # cinnamon, not dal
                                    ('', 'Eat peanuts and dal.')):
            _, reply = self.ask(ai_reply, allergies=allergies)
            self.assertEqual(reply, ai_reply)

    def test_allergy_that_cannot_be_checked_blocks_food_suggestions(self):
        prompt, reply = self.ask('Try Dal Bhat.', allergies='penuts')
        self.assertIn('Do not suggest specific foods', prompt)
        self.assertIn('Allergy check: this reply mentions Dal Bhat', reply)

    def test_reply_says_when_an_allergy_was_not_checked(self):
        for allergies, ai_reply in (('kiwi', 'Have a kiwi.'), ('penuts', 'Snack on peanuts.'),
                                    ('egg, kiwi', 'Have a kiwi.')):
            _, reply = self.ask(ai_reply, allergies=allergies)
            self.assertIn(f"does not know the allergy {allergies.split(', ')[-1]}, so this reply was not checked", reply)

    def test_profile_is_sent_to_the_ai(self):
        prompt, _ = self.ask(age=22, gender='male', height_cm=175, weight_kg=70, allergies='Eggs')
        self.assertIn('- Age: 22, Gender: male', prompt)
        self.assertIn('- BMI: 22.9', prompt)
        self.assertIn(f'- Daily Calorie Target: {self.profile.calorie_target:.0f} kcal', prompt)
        self.assertIn('- Allergies: Eggs', prompt)

    def test_empty_profile_is_sent_as_unknown(self):
        prompt, _ = self.ask()
        self.assertIn('- BMI: Unknown', prompt)
        self.assertIn('- Daily Calorie Target: Unknown', prompt)
