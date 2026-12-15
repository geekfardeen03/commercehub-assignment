"""Views for shopping cart management, coupons, and admin coupon CRUD."""
from django.shortcuts import get_object_or_404
from drf_spectacular.utils import extend_schema
from rest_framework import status, viewsets
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.permissions import IsAdminOrSuperAdmin
from .models import Cart, CartItem, Coupon
from .serializers import (
    ApplyCouponSerializer,
    CartItemWriteSerializer,
    CartReadSerializer,
    CouponSerializer,
)
from .services import CartValidationError, add_or_update_cart_item, get_or_create_cart


class CartDetailView(APIView):
    """Retrieve the authenticated customer's cart with server-calculated totals."""

    permission_classes = [IsAuthenticated]

    @extend_schema(responses=CartReadSerializer)
    def get(self, request):
        cart = get_or_create_cart(request.user)
        return Response(CartReadSerializer(cart).data, status=status.HTTP_200_OK)


class CartItemUpsertView(APIView):
    """Add a product or set its quantity (quantity=0 removes the item)."""

    permission_classes = [IsAuthenticated]

    @extend_schema(request=CartItemWriteSerializer, responses=CartReadSerializer)
    def post(self, request):
        serializer = CartItemWriteSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            add_or_update_cart_item(
                user=request.user,
                product_id=serializer.validated_data["product_id"],
                quantity=serializer.validated_data["quantity"],
            )
        except CartValidationError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_400_BAD_REQUEST)

        cart = get_or_create_cart(request.user)
        return Response(CartReadSerializer(cart).data, status=status.HTTP_200_OK)


class CartItemDeleteView(APIView):
    """Remove a specific cart item belonging to the authenticated user."""

    permission_classes = [IsAuthenticated]

    @extend_schema(responses=CartReadSerializer)
    def delete(self, request, item_id: int):
        cart = get_or_create_cart(request.user)
        item = get_object_or_404(CartItem, id=item_id, cart=cart)
        item.delete()
        return Response(CartReadSerializer(cart).data, status=status.HTTP_200_OK)


class ApplyCouponView(APIView):
    """Validate and attach a coupon code to the user's cart."""

    permission_classes = [IsAuthenticated]

    @extend_schema(request=ApplyCouponSerializer, responses=CartReadSerializer)
    def post(self, request):
        serializer = ApplyCouponSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        code = serializer.validated_data["code"].strip().upper()
        coupon = Coupon.objects.filter(code__iexact=code).first()
        if not coupon:
            return Response({"detail": "Invalid coupon code."}, status=status.HTTP_400_BAD_REQUEST)

        cart = get_or_create_cart(request.user)
        cart.coupon = coupon
        cart.save(update_fields=["coupon", "updated_at"])
        return Response(CartReadSerializer(cart).data, status=status.HTTP_200_OK)


class RemoveCouponView(APIView):
    """Detach any coupon currently applied to the user's cart."""

    permission_classes = [IsAuthenticated]

    @extend_schema(request=None, responses=CartReadSerializer)
    def post(self, request):
        cart = get_or_create_cart(request.user)
        cart.coupon = None
        cart.save(update_fields=["coupon", "updated_at"])
        return Response(CartReadSerializer(cart).data, status=status.HTTP_200_OK)


class CouponViewSet(viewsets.ModelViewSet):
    """Admin CRUD for discount coupons."""

    queryset = Coupon.objects.all().order_by("-id")
    serializer_class = CouponSerializer
    permission_classes = [IsAuthenticated, IsAdminOrSuperAdmin]
    search_fields = ["code"]
    filterset_fields = ["is_active", "discount_type"]