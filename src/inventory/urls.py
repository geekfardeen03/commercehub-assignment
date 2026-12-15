"""URL routes for inventory management and movement ledger."""
from django.urls import include, path
from rest_framework.routers import DefaultRouter

from .views import StockAdjustView, StockItemViewSet, StockMovementListView

router = DefaultRouter()
router.register("items", StockItemViewSet, basename="stock-item")

urlpatterns = [
    path("adjust/", StockAdjustView.as_view(), name="inventory-adjust"),
    path("movements/", StockMovementListView.as_view(), name="inventory-movements"),
    path("", include(router.urls)),
]