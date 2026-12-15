"""Views for simulated payments, idempotent webhooks, refunds, and payment history."""
import hashlib
import hmac

from django.conf import settings
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema
from rest_framework import status, viewsets
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.permissions import IsAdminOrSuperAdmin, IsOwnerOrAdmin
from .models import Payment
from .serializers import (
    PaymentInitiateSerializer,
    PaymentSerializer,
    PaymentWebhookSerializer,
    RefundSerializer,
)
from .services import PaymentError, initiate_payment, process_payment_webhook, refund_payment


class PaymentViewSet(viewsets.ReadOnlyModelViewSet):
    """List/retrieve payment history (strictly scoped to owner unless Admin/Super Admin)."""

    serializer_class = PaymentSerializer
    permission_classes = [IsAuthenticated, IsOwnerOrAdmin]
    queryset = Payment.objects.none()
    search_fields = ["transaction_reference", "order__order_number"]
    filterset_fields = ["status", "order", "user"]
    ordering_fields = ["id", "created_at", "amount"]

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return self.queryset
        qs = Payment.objects.select_related("order", "user").all()
        user = self.request.user
        if not getattr(user, "is_admin_staff", False):
            qs = qs.filter(user=user)
        return qs


class InitiatePaymentView(APIView):
    """Initiate a simulated payment with idempotency key support."""

    permission_classes = [IsAuthenticated]

    @extend_schema(request=PaymentInitiateSerializer, responses=PaymentSerializer)
    def post(self, request):
        serializer = PaymentInitiateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        idem_key = (
            request.headers.get("Idempotency-Key")
            or data.get("idempotency_key")
            or ""
        ).strip()

        try:
            payment, created = initiate_payment(
                user=request.user,
                order_id=data["order_id"],
                idempotency_key=idem_key,
                simulate_outcome=data["simulate_outcome"],
            )
        except PaymentError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_400_BAD_REQUEST)

        http_status = status.HTTP_201_CREATED if created else status.HTTP_200_OK
        return Response(PaymentSerializer(payment).data, status=http_status)


class RefundPaymentView(APIView):
    """Refund a succeeded payment (Admin/Super Admin only)."""

    permission_classes = [IsAuthenticated, IsAdminOrSuperAdmin]

    @extend_schema(request=RefundSerializer, responses=PaymentSerializer)
    def post(self, request):
        serializer = RefundSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        try:
            payment = refund_payment(
                transaction_reference=data["transaction_reference"],
                actor=request.user,
                reason=data.get("reason", ""),
            )
        except PaymentError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_400_BAD_REQUEST)

        return Response(PaymentSerializer(payment).data, status=status.HTTP_200_OK)


class PaymentWebhookView(APIView):
    """Idempotent webhook endpoint deduplicating repeated event_id deliveries."""

    permission_classes = [AllowAny]

    @extend_schema(request=PaymentWebhookSerializer, responses=OpenApiTypes.OBJECT)
    def post(self, request):
        secret = settings.PAYMENT_WEBHOOK_SECRET
        signature = request.headers.get("X-Webhook-Signature", "")
        if secret:
            expected_signature = hmac.new(
                secret.encode("utf-8"),
                request.body,
                hashlib.sha256,
            ).hexdigest()
            if not hmac.compare_digest(signature, expected_signature):
                return Response(
                    {"detail": "Invalid webhook signature."},
                    status=status.HTTP_403_FORBIDDEN,
                )
        elif not settings.DEBUG:
            return Response(
                {"detail": "Webhook verification is not configured."},
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )

        serializer = PaymentWebhookSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        try:
            result = process_payment_webhook(
                event_id=data["event_id"],
                event_type=data["event_type"],
                transaction_reference=data["transaction_reference"],
                payload=data.get("payload", {}),
            )
        except PaymentError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_400_BAD_REQUEST)

        return Response(result, status=status.HTTP_200_OK)