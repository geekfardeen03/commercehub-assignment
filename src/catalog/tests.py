from django.core.management import call_command
from django.test import TestCase

from catalog.models import Product
from inventory.models import StockItem


class SeedDemoCommandTests(TestCase):
    def test_seed_demo_is_repeatable(self):
        call_command("seed_demo")
        call_command("seed_demo")

        self.assertEqual(Product.objects.filter(sku__startswith="DEMO-").count(), 4)
        self.assertEqual(StockItem.objects.filter(product__sku__startswith="DEMO-").count(), 4)
        self.assertEqual(
            set(
                StockItem.objects.filter(product__sku__startswith="DEMO-")
                .values_list("quantity_on_hand", flat=True)
            ),
            {20},
        )

        stock = StockItem.objects.filter(product__sku__startswith="DEMO-").first()
        stock.quantity_on_hand = 7
        stock.save(update_fields=["quantity_on_hand"])
        call_command("seed_demo")
        stock.refresh_from_db()
        self.assertEqual(stock.quantity_on_hand, 7)