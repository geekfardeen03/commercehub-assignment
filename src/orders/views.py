"""Views for checkout and order lifecycle management."""
from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView
from drf_spectacular.utils import extend_schema

from accounts.permissions import IsOwnerOrAdmin
from cart.services import CartValidationError
from .models import Order
from .serializers import CheckoutSerializer, OrderSerializer, OrderStatusTransitionSerializer
from .services import OrderError, create_order_from_cart, transition_order_status


class CheckoutView(APIView):
    """Create an order atomically from the authenticated customer's cart."""

    permission_classes = [IsAuthenticated]

    @extend_schema(request=CheckoutSerializer, responses=OrderSerializer)
    def post(self, request):
        serializer = CheckoutSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        idem_key = (
            request.headers.get("Idempotency-Key")
            or data.get("idempotency_key")
            or None
        )

        try:
            order, created = create_order_from_cart(
                user=request.user,
                shipping_address_id=data["shipping_address_id"],
                billing_address_id=data.get("billing_address_id"),
                idempotency_key=idem_key,
            )
        except (OrderError, CartValidationError) as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_400_BAD_REQUEST)

        http_status = status.HTTP_201_CREATED if created else status.HTTP_200_OK
        return Response(OrderSerializer(order).data, status=http_status)


class OrderViewSet(viewsets.ReadOnlyModelViewSet):
    """List/retrieve orders (strictly scoped to owner unless Admin/Super Admin)."""

    serializer_class = OrderSerializer
    permission_classes = [IsAuthenticated, IsOwnerOrAdmin]
    queryset = Order.objects.none()
    search_fields = ["order_number", "user__username"]
    filterset_fields = ["status", "user"]
    ordering_fields = ["id", "created_at", "total_amount"]

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return self.queryset
        qs = (
            Order.objects.select_related("user")
            .prefetch_related("items", "status_history", "status_history__changed_by")
            .all()
        )
        user = self.request.user
        if not getattr(user, "is_admin_staff", False):
            qs = qs.filter(user=user)
        return qs

    @action(detail=True, methods=["post"], url_path="transition")
    def transition(self, request, pk=None):
        order = self.get_object()
        serializer = OrderStatusTransitionSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        is_admin = bool(getattr(request.user, "is_admin_staff", False))
        try:
            updated = transition_order_status(
                order_id=order.id,
                next_status=serializer.validated_data["status"],
                actor=request.user,
                reason=serializer.validated_data.get("reason", ""),
                is_customer_request=not is_admin,
            )
        except OrderError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_400_BAD_REQUEST)

        return Response(OrderSerializer(updated).data, status=status.HTTP_200_OK)