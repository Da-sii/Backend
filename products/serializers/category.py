from rest_framework import serializers

from products.models import BigCategory, MiddleCategory


class BigCategorySerializer(serializers.ModelSerializer):
    middleCategories = serializers.SerializerMethodField()

    class Meta:
        model = BigCategory
        fields = ("category", "middleCategories")

    def get_middleCategories(self, obj):
        return MiddleCategorySerializer(obj.middle_categories.all(), many=True).data

class MiddleCategorySerializer(serializers.ModelSerializer):
    smallCategories = serializers.SerializerMethodField()

    class Meta:
        model = MiddleCategory
        fields = ("category", "smallCategories")

    def get_smallCategories(self, obj):
        return [small.category for small in obj.small_categories.all()]