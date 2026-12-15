"""URL routes for payments, refunds, and webhook callbacks."""
from django.urls import include, path
from rest_framework.routers import DefaultRouter

from .views import InitiatePaymentView, PaymentViewSet, PaymentWebhookView, RefundPaymentView

router = DefaultRouter()
router.register("history", PaymentViewSet, basename="payment")

urlpatterns = [
    path("initiate/", InitiatePaymentView.as_view(), name="payment-initiate"),
    path("refund/", RefundPaymentView.as_view(), name="payment-refund"),
    path("webhook/", PaymentWebhookView.as_view(), name="payment-webhook"),
    path("", include(router.urls)),
]