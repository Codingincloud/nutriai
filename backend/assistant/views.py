import google.generativeai as genai
from django.conf import settings
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import permissions, status
from nutrition.allergies import allowed_foods, named_in_reply, read_allergies
from nutrition.models import Food
from users.models import UserProfile
from .models import ChatMessage
import datetime


def _foods_to_avoid(user):
    """Returns (foods the allergy filter blocks, the user's allergens, allergies we could not understand)."""
    try:
        allergies = user.profile.allergies
    except UserProfile.DoesNotExist:
        allergies = ''
    foods = Food.objects.all()
    allowed = {food.id for food in allowed_foods(foods, allergies)}
    return [food for food in foods if food.id not in allowed], *read_allergies(allergies)


def _allergy_note(reply, avoid, allergens, not_understood):
    """The AI may ignore its instructions, so check the foods it named ourselves."""
    named = named_in_reply(reply, avoid, allergens)
    note = ''
    if named:
        note += f" this reply mentions {', '.join(named)}, which may not be safe with the allergies in your profile."
    if not_understood:
        note += f" NutriAI does not know the allergy {', '.join(not_understood)}, so this reply was not checked for it."
    if not note:
        return ''
    return f"\n\nAllergy check:{note} This check is a help, not a medical guarantee."


class ChatView(APIView):
    permission_classes = [permissions.IsAuthenticated]
    
    def post(self, request):
        message = request.data.get('message', request.data.get('content', ''))
        if not message:
            return Response({'error': 'message is required'}, status=status.HTTP_400_BAD_REQUEST)
        
        # Build user context
        user_context = ''
        try:
            profile = request.user.profile
            bmi = f'{profile.bmi:.1f}' if profile.bmi else 'Unknown'
            calorie_target = f'{profile.calorie_target:.0f} kcal' if profile.calorie_target else 'Unknown'
            user_context = f"""
User Profile:
- Name: {request.user.username}
- Age: {profile.age}, Gender: {profile.gender}
- Height: {profile.height_cm}cm, Weight: {profile.weight_kg}kg
- BMI: {bmi}
- Health Goal: {profile.health_goal}
- Daily Calorie Target: {calorie_target}
- Dietary Preference: {profile.dietary_preference}
- Allergies: {profile.allergies or 'None'}
- Health Conditions: {profile.health_conditions or 'None'}
"""
        except UserProfile.DoesNotExist:
            user_context = f'User: {request.user.username}'
        
        avoid, allergens, not_understood = _foods_to_avoid(request.user)
        allergy_rules = ''
        if not_understood:
            allergy_rules = f"The user's allergies include {', '.join(not_understood)}, which NutriAI could not check. Do not suggest specific foods; ask the user to check with a doctor or dietitian."
        elif avoid:
            allergy_rules = f"Because of the user's allergies, never suggest these foods: {', '.join(food.name for food in avoid)}."

        system_prompt = f"""You are NutriAI, a personalized nutrition assistant specializing in Nepali cuisine and dietary patterns. You have access to NepaliNutriDB, a database of 117 foods, 89 of them Nepali (Dal Bhat, Momo, Dhido, Gundruk, Sel Roti, Sekuwa, etc.).

{user_context}
{allergy_rules}

Provide helpful, personalized, and safe nutrition advice. When relevant, suggest Nepali foods that fit the user's goals. Keep responses concise (2-4 paragraphs max) and practical. Always consider the user's health conditions and allergies."""
        
        try:
            if settings.GEMINI_API_KEY:
                genai.configure(api_key=settings.GEMINI_API_KEY)
                model = genai.GenerativeModel('gemini-1.5-flash')
                response = model.generate_content(system_prompt + '\n\nUser: ' + message)
                reply = response.text
            else:
                reply = f'Hello {request.user.username}! I am NutriAI assistant. To enable AI responses, please configure the GEMINI_API_KEY. For now: based on your goal, focus on balanced meals with proper protein intake.'
        except Exception as e:
            reply = f'Sorry, I encountered an error connecting to the AI. Please try again. Error: {str(e)}'
        
        reply += _allergy_note(reply, avoid, allergens, not_understood)

        # Save to DB
        try:
            ChatMessage.objects.create(
                user=request.user,
                role='user',
                content=message
            )
            ChatMessage.objects.create(
                user=request.user,
                role='assistant', 
                content=reply
            )
        except Exception:
            pass
        
        return Response({'reply': reply, 'content': reply, 'timestamp': str(datetime.datetime.now())})
    
    def get(self, request):
        try:
            messages = ChatMessage.objects.filter(user=request.user).order_by('created_at')[:50]
            data = [{'role': m.role, 'content': m.content, 'timestamp': str(m.created_at)} for m in messages]
            return Response(data)
        except Exception:
            return Response([])
