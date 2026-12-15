from rest_framework import serializers


class DashboardSummarySerializer(serializers.Serializer):
    total_customers = serializers.IntegerField()
    active_products = serializers.IntegerField()
    total_orders = serializers.IntegerField()
    pending_orders = serializers.IntegerField()
    cancelled_orders = serializers.IntegerField()
    total_revenue = serializers.DecimalField(max_digits=12, decimal_places=2)
    low_stock_products = serializers.IntegerField()
    recent_orders = serializers.ListField(child=serializers.DictField())
    recent_payments = serializers.ListField(child=serializers.DictField())


class AdminReportsSerializer(serializers.Serializer):
    daily_sales = serializers.ListField(child=serializers.DictField())
    monthly_revenue = serializers.ListField(child=serializers.DictField())
    best_selling_products = serializers.ListField(child=serializers.DictField())
    top_categories = serializers.ListField(child=serializers.DictField())
    status_distribution = serializers.ListField(child=serializers.DictField())
    customer_purchase_history = serializers.ListField(child=serializers.DictField())