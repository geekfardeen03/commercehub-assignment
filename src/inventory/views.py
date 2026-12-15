"""Admin inventory management and movement history endpoints."""
from rest_framework import generics, status, viewsets
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView
from drf_spectacular.utils import extend_schema

from accounts.permissions import IsAdminOrSuperAdmin
from .models import StockItem, StockMovement
from .serializers import StockAdjustSerializer, StockItemSerializer, StockMovementSerializer
from .services import InvalidStockAdjustmentError, adjust_on_hand_stock


class StockItemViewSet(viewsets.ModelViewSet):
    """List, retrieve, or update low-stock threshold on inventory items (Admin only)."""

    queryset = StockItem.objects.select_related("product", "product__category").all()
    serializer_class = StockItemSerializer
    permission_classes = [IsAuthenticated, IsAdminOrSuperAdmin]
    search_fields = ["product__sku", "product__name"]
    filterset_fields = ["product", "product__is_active"]
    ordering_fields = ["id", "quantity_on_hand", "quantity_reserved", "updated_at"]


class StockAdjustView(APIView):
    """Atomically adjust on-hand stock and record an immutable StockMovement entry."""

    permission_classes = [IsAuthenticated, IsAdminOrSuperAdmin]

    @extend_schema(request=StockAdjustSerializer, responses=StockItemSerializer)
    def post(self, request):
        serializer = StockAdjustSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        try:
            stock_item = adjust_on_hand_stock(
                product_id=data["product_id"],
                on_hand_delta=data["on_hand_delta"],
                actor=request.user,
                reason=data["reason"],
                reference=data["reference"],
                note=data["note"],
            )
        except InvalidStockAdjustmentError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_400_BAD_REQUEST)

        return Response(StockItemSerializer(stock_item).data, status=status.HTTP_200_OK)


class StockMovementListView(generics.ListAPIView):
    """Immutable inventory movement audit log (Admin only)."""

    queryset = StockMovement.objects.select_related("stock_item", "stock_item__product", "actor").all()
    serializer_class = StockMovementSerializer
    permission_classes = [IsAuthenticated, IsAdminOrSuperAdmin]
    search_fields = ["stock_item__product__sku", "reference", "note"]
    filterset_fields = ["stock_item", "reason", "actor"]
    ordering_fields = ["id", "created_at"]