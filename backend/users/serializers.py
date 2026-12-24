from rest_framework import serializers
from django.contrib.auth.models import User
from nutrition.allergies import allergy_check
from .models import UserProfile

class UserSerializer(serializers.ModelSerializer):
    class Meta:
        model = User
        fields = ('id', 'username', 'email', 'first_name', 'last_name')

class UserProfileSerializer(serializers.ModelSerializer):
    # Flatten user fields to top level so frontend can access user.username, user.bmi etc.
    username = serializers.CharField(source='user.username', read_only=True)
    email = serializers.CharField(source='user.email', read_only=True)
    first_name = serializers.CharField(source='user.first_name', read_only=True)
    last_name = serializers.CharField(source='user.last_name', read_only=True)
    allergy_check = serializers.SerializerMethodField()

    class Meta:
        model = UserProfile
        fields = [
            'id', 'username', 'email', 'first_name', 'last_name',
            'age', 'gender', 'height_cm', 'weight_kg', 'goal_weight_kg',
            'activity_level', 'health_goal', 'dietary_preference',
            'allergies', 'allergy_check', 'health_conditions',
            'bmi', 'bmr', 'tdee', 'calorie_target',
            'created_at', 'updated_at',
        ]
        read_only_fields = ('bmi', 'bmr', 'tdee', 'calorie_target', 'created_at', 'updated_at')

    def get_allergy_check(self, obj):
        return allergy_check(obj.allergies)

class RegisterSerializer(serializers.ModelSerializer):
    password = serializers.CharField(write_only=True)
    
    class Meta:
        model = User
        fields = ('username', 'email', 'password', 'first_name', 'last_name')
        
    def create(self, validated_data):
        user = User.objects.create_user(
            username=validated_data['username'],
            email=validated_data.get('email', ''),
            password=validated_data['password'],
            first_name=validated_data.get('first_name', ''),
            last_name=validated_data.get('last_name', '')
        )
        UserProfile.objects.create(user=user)
        return user
