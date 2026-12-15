from decimal import Decimal

from django.core.management.base import BaseCommand

from catalog.models import Category, Product
from inventory.models import StockItem


DEMO_PRODUCTS = (
    {
        "category": "Home & Kitchen",
        "category_slug": "home-kitchen",
        "sku": "DEMO-KITCHEN-001",
        "name": "Everyday Steel Cookware Set",
        "slug": "everyday-steel-cookware-set",
        "description": "A durable starter set for daily home cooking.",
        "price": Decimal("2499.00"),
    },
    {
        "category": "Home & Kitchen",
        "category_slug": "home-kitchen",
        "sku": "DEMO-KITCHEN-002",
        "name": "Insulated Travel Bottle",
        "slug": "insulated-travel-bottle",
        "description": "A reusable bottle designed to keep drinks at temperature.",
        "price": Decimal("799.00"),
    },
    {
        "category": "Electronics",
        "category_slug": "electronics",
        "sku": "DEMO-ELECTRONICS-001",
        "name": "Wireless Desk Headphones",
        "slug": "wireless-desk-headphones",
        "description": "Comfortable wireless headphones for work and travel.",
        "price": Decimal("3299.00"),
    },
    {
        "category": "Sports & Outdoors",
        "category_slug": "sports-outdoors",
        "sku": "DEMO-SPORTS-001",
        "name": "Daily Training Yoga Mat",
        "slug": "daily-training-yoga-mat",
        "description": "A lightweight, grippy mat for home workouts.",
        "price": Decimal("1199.00"),
    },
)


class Command(BaseCommand):
    help = "Create a repeatable demo catalogue and initial stock for new products."

    def handle(self, *args, **options):
        created_products = 0
        for item in DEMO_PRODUCTS:
            category, _ = Category.objects.get_or_create(
                slug=item["category_slug"],
                defaults={"name": item["category"]},
            )
            product, created = Product.objects.get_or_create(
                sku=item["sku"],
                defaults={
                    "category": category,
                    "name": item["name"],
                    "slug": item["slug"],
                    "description": item["description"],
                    "price": item["price"],
                },
            )
            StockItem.objects.get_or_create(
                product=product,
                defaults={"quantity_on_hand": 20},
            )
            created_products += int(created)

        self.stdout.write(
            self.style.SUCCESS(
                f"Demo catalogue ready ({created_products} new products)."
            )
        )
