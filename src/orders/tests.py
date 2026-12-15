"""Automated unit, API, and concurrency tests for CommerceHub."""
import threading
from decimal import Decimal
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.db import DatabaseError, connection, connections, transaction
from django.test import TransactionTestCase
from django.urls import reverse
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APIClient

from accounts.models import Address
from cart.models import Coupon
from cart.services import add_or_update_cart_item, compute_cart_summary, get_or_create_cart
from catalog.models import Category, Product
from inventory.models import StockItem
from inventory.services import InsufficientStockError, reserve_stock
from orders.models import Order
from orders.services import OrderError, create_order_from_cart, transition_order_status
from payments.models import Payment
from payments.services import initiate_payment, process_payment_webhook

User = get_user_model()


class CommerceHubWorkflowTests(TransactionTestCase):
    """End-to-end tests for auth, catalog, inventory, cart/coupons, orders, payments, and admin."""

    def setUp(self):
        self.client = APIClient()

        self.customer_a = User.objects.create_user(
            username="alice",
            password="StrongPassword123!",
            email="alice@example.com",
            role=User.Role.CUSTOMER,
        )
        self.customer_b = User.objects.create_user(
            username="bob",
            password="StrongPassword123!",
            email="bob@example.com",
            role=User.Role.CUSTOMER,
        )
        self.admin_user = User.objects.create_user(
            username="admin_ops",
            password="StrongPassword123!",
            email="admin@example.com",
            role=User.Role.ADMIN,
            is_staff=True,
        )

        self.address_a = Address.objects.create(
            user=self.customer_a,
            label="Home",
            full_name="Alice Sharma",
            phone="9876543210",
            line1="12 MG Road",
            city="Bengaluru",
            state="Karnataka",
            postal_code="560001",
            country="India",
            is_default=True,
        )
        self.address_b = Address.objects.create(
            user=self.customer_b,
            label="Home",
            full_name="Bob Verma",
            phone="9876543211",
            line1="45 Park Street",
            city="Bengaluru",
            state="Karnataka",
            postal_code="560002",
            country="India",
            is_default=True,
        )

        self.category = Category.objects.create(
            name="Kitchen Essentials",
            slug="kitchen-essentials",
            is_active=True,
        )
        self.product = Product.objects.create(
            category=self.category,
            sku="SKU-COOKWARE-01",
            name="Steel Pressure Cooker",
            slug="steel-pressure-cooker",
            description="5L stainless steel cooker",
            price=Decimal("2500.00"),
            is_active=True,
        )
        self.stock = StockItem.objects.create(
            product=self.product,
            quantity_on_hand=5,
            quantity_reserved=0,
            low_stock_threshold=2,
        )

    def _auth_as(self, user):
        login_url = reverse("auth-login")
        res = self.client.post(
            login_url,
            {"username": user.username, "password": "StrongPassword123!"},
            format="json",
        )
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {res.data['access']}")

    def test_auth_roles_and_customer_order_isolation(self):
        """Customers cannot access admin dashboard or another customer's orders."""
        self._auth_as(self.customer_a)
        order_b = Order.objects.create(
            user=self.customer_b,
            status=Order.Status.PENDING,
            subtotal_amount=Decimal("2500.00"),
            discount_amount=Decimal("0.00"),
            total_amount=Decimal("2500.00"),
            shipping_full_name="Bob Verma",
            shipping_phone="9876543211",
            shipping_line1="45 Park Street",
            shipping_city="Bengaluru",
            shipping_state="Karnataka",
            shipping_postal_code="560002",
            shipping_country="India",
            billing_full_name="Bob Verma",
            billing_phone="9876543211",
            billing_line1="45 Park Street",
            billing_city="Bengaluru",
            billing_state="Karnataka",
            billing_postal_code="560002",
            billing_country="India",
        )

        detail_res = self.client.get(reverse("order-detail", args=[order_b.id]))
        self.assertEqual(detail_res.status_code, status.HTTP_404_NOT_FOUND)

        dash_res = self.client.get(reverse("admin-dashboard"))
        self.assertEqual(dash_res.status_code, status.HTTP_403_FORBIDDEN)

    def test_unique_sku_and_catalog_search_filter(self):
        """Duplicate SKU is rejected; inactive products are hidden from public catalog."""
        self._auth_as(self.admin_user)
        dup_res = self.client.post(
            reverse("product-list"),
            {
                "category": self.category.id,
                "sku": "SKU-COOKWARE-01",
                "name": "Duplicate SKU Item",
                "slug": "duplicate-sku-item",
                "price": "100.00",
                "is_active": True,
            },
            format="json",
        )
        self.assertEqual(dup_res.status_code, status.HTTP_400_BAD_REQUEST)

        inactive_prod = Product.objects.create(
            category=self.category,
            sku="SKU-INACTIVE-99",
            name="Discontinued Blender",
            slug="discontinued-blender",
            price=Decimal("1200.00"),
            is_active=False,
        )
        StockItem.objects.create(product=inactive_prod, quantity_on_hand=10)

        self.client.credentials()  # Unauthenticated public request
        list_res = self.client.get(reverse("product-list"), {"search": "Blender"})
        self.assertEqual(list_res.status_code, status.HTTP_200_OK)
        self.assertEqual(list_res.data["count"], 0)

    def test_cart_coupon_and_price_snapshot_after_product_price_change(self):
        """Server calculates discounts and snapshots product price at checkout."""
        now = timezone.now()
        coupon = Coupon.objects.create(
            code="SAVE10",
            discount_type=Coupon.DiscountType.PERCENT,
            discount_value=Decimal("10.00"),
            min_order_amount=Decimal("1000.00"),
            max_uses=5,
            valid_from=now - timezone.timedelta(days=1),
            valid_until=now + timezone.timedelta(days=7),
            is_active=True,
        )

        cart = get_or_create_cart(self.customer_a)
        add_or_update_cart_item(user=self.customer_a, product_id=self.product.id, quantity=2)
        cart.coupon = coupon
        cart.save()

        summary = compute_cart_summary(cart)
        self.assertEqual(summary.subtotal, Decimal("5000.00"))
        self.assertEqual(summary.discount, Decimal("500.00"))
        self.assertEqual(summary.total, Decimal("4500.00"))

        order, created = create_order_from_cart(
            user=self.customer_a,
            shipping_address_id=self.address_a.id,
            idempotency_key="checkout-idem-1",
        )
        self.assertTrue(created)
        self.assertEqual(order.total_amount, Decimal("4500.00"))

        # Price changes after checkout; historical order snapshot must stay 2500.00
        self.product.price = Decimal("9999.00")
        self.product.save(update_fields=["price"])
        order_item = order.items.first()
        self.assertEqual(order_item.unit_price_snapshot, Decimal("2500.00"))

    def test_duplicate_checkout_and_failed_payment_releases_stock_once(self):
        """Duplicate checkout returns same order; failed payment releases reserved stock once."""
        add_or_update_cart_item(user=self.customer_a, product_id=self.product.id, quantity=2)

        order1, created1 = create_order_from_cart(
            user=self.customer_a,
            shipping_address_id=self.address_a.id,
            idempotency_key="dup-key-abc",
        )
        order2, created2 = create_order_from_cart(
            user=self.customer_a,
            shipping_address_id=self.address_a.id,
            idempotency_key="dup-key-abc",
        )
        self.assertTrue(created1)
        self.assertFalse(created2)
        self.assertEqual(order1.id, order2.id)

        self.stock.refresh_from_db()
        self.assertEqual(self.stock.quantity_reserved, 2)

        payment, _ = initiate_payment(
            user=self.customer_a,
            order_id=order1.id,
            idempotency_key="pay-fail-key-1",
            simulate_outcome=Payment.Status.FAILED,
        )
        self.assertEqual(payment.status, Payment.Status.FAILED)

        order1.refresh_from_db()
        self.stock.refresh_from_db()
        self.assertEqual(order1.status, Order.Status.PAYMENT_FAILED)
        self.assertEqual(self.stock.quantity_reserved, 0)

        # Duplicate webhook with same event_id is ignored safely
        first_wh = process_payment_webhook(
            event_id="evt_1001",
            event_type="PAYMENT.FAILED",
            transaction_reference=payment.transaction_reference,
        )
        dup_wh = process_payment_webhook(
            event_id="evt_1001",
            event_type="PAYMENT.FAILED",
            transaction_reference=payment.transaction_reference,
        )
        self.assertEqual(first_wh["status"], "processed")
        self.assertEqual(dup_wh["status"], "duplicate_ignored")

    def test_cancel_after_shipped_blocked_for_customer_and_partial_error_rolls_back(self):
        """Customer cannot cancel SHIPPED order; mid-checkout error rolls back reservation."""
        order = Order.objects.create(
            user=self.customer_a,
            status=Order.Status.SHIPPED,
            subtotal_amount=Decimal("2500.00"),
            discount_amount=Decimal("0.00"),
            total_amount=Decimal("2500.00"),
            shipping_full_name="Alice Sharma",
            shipping_phone="9876543210",
            shipping_line1="12 MG Road",
            shipping_city="Bengaluru",
            shipping_state="Karnataka",
            shipping_postal_code="560001",
            shipping_country="India",
            billing_full_name="Alice Sharma",
            billing_phone="9876543210",
            billing_line1="12 MG Road",
            billing_city="Bengaluru",
            billing_state="Karnataka",
            billing_postal_code="560001",
            billing_country="India",
        )
        with self.assertRaises(OrderError):
            transition_order_status(
                order_id=order.id,
                next_status=Order.Status.CANCELLED,
                actor=self.customer_a,
                reason="Changed my mind after dispatch",
                is_customer_request=True,
            )

        # Simulate server failure part-way through order creation
        add_or_update_cart_item(user=self.customer_b, product_id=self.product.id, quantity=1)
        with patch("orders.services.OrderItem.objects.create", side_effect=RuntimeError("Simulated DB error")):
            with self.assertRaises(RuntimeError):
                create_order_from_cart(
                    user=self.customer_b,
                    shipping_address_id=self.address_b.id,
                    idempotency_key="partial-fail-key",
                )

        self.stock.refresh_from_db()
        self.assertEqual(self.stock.quantity_reserved, 0)
        self.assertFalse(Order.objects.filter(idempotency_key="partial-fail-key").exists())

    def test_cart_page_generates_a_hidden_checkout_idempotency_key(self):
        self.client.force_login(self.customer_a)

        response = self.client.get(reverse("web-cart"))

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertRegex(
            response.content.decode(),
            r'name="idempotency_key" value="[0-9a-f-]{36}"',
        )
        self.assertNotContains(response, "Idempotency Key")

    def test_order_detail_renders_the_shipping_address_snapshot(self):
        add_or_update_cart_item(user=self.customer_a, product_id=self.product.id, quantity=1)
        order, _ = create_order_from_cart(
            user=self.customer_a,
            shipping_address_id=self.address_a.id,
        )
        self.client.force_login(self.customer_a)

        response = self.client.get(reverse("web-order-detail", args=[order.id]))

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertContains(response, "Alice Sharma, 12 MG Road, Bengaluru, 560001")
        self.assertNotContains(response, "{{ order.shipping_city }}")

    def test_row_lock_prevents_overselling_last_unit(self):
        """Holding a row lock on the last available unit blocks a second reservation."""
        self.stock.quantity_on_hand = 1
        self.stock.quantity_reserved = 0
        self.stock.save(update_fields=["quantity_on_hand", "quantity_reserved"])

        reserve_stock(product_id=self.product.id, quantity=1, actor=self.customer_a, reference="ORD-TEST-1")
        with self.assertRaises(InsufficientStockError):
            reserve_stock(product_id=self.product.id, quantity=1, actor=self.customer_b, reference="ORD-TEST-2")

        self.stock.quantity_on_hand = 1
        self.stock.quantity_reserved = 0
        self.stock.save(update_fields=["quantity_on_hand", "quantity_reserved"])

        if connection.vendor == "postgresql":
            lock_acquired = threading.Event()
            release_lock = threading.Event()
            contender_raised = []

            def holder():
                connections["default"].close()
                try:
                    with transaction.atomic():
                        list(StockItem.objects.select_for_update().filter(pk=self.stock.pk))
                        lock_acquired.set()
                        release_lock.wait(timeout=3)
                finally:
                    connections["default"].close()

            def contender():
                lock_acquired.wait(timeout=3)
                connections["default"].close()
                try:
                    with transaction.atomic():
                        list(StockItem.objects.select_for_update(nowait=True).filter(pk=self.stock.pk))
                except DatabaseError as exc:
                    contender_raised.append(exc)
                finally:
                    release_lock.set()
                    connections["default"].close()

            t1 = threading.Thread(target=holder)
            t2 = threading.Thread(target=contender)
            t1.start()
            t2.start()
            t1.join(timeout=5)
            t2.join(timeout=5)
            self.assertEqual(len(contender_raised), 1)