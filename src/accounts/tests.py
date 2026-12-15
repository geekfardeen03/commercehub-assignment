from django.contrib.auth import get_user_model
from django.core import mail
from django.test import TestCase, override_settings
from django.urls import reverse
from rest_framework.test import APIClient

from accounts.models import Address
from catalog.models import Category, Product
from inventory.models import StockItem, StockMovement

User = get_user_model()


class AccountSecurityAndWebTests(TestCase):
    def setUp(self):
        self.customer = User.objects.create_user(
            username="customer",
            password="StrongPassword123!",
            email="customer@example.com",
        )
        self.admin = User.objects.create_user(
            username="store-admin",
            password="StrongPassword123!",
            email="admin@example.com",
            role=User.Role.ADMIN,
        )

    def test_admin_cannot_promote_user_to_super_admin(self):
        client = APIClient()
        token_response = client.post(
            reverse("auth-login"),
            {"username": self.admin.username, "password": "StrongPassword123!"},
            format="json",
        )
        client.credentials(HTTP_AUTHORIZATION=f"Bearer {token_response.data['access']}")

        response = client.patch(
            reverse("admin-user-detail", args=[self.customer.id]),
            {"role": User.Role.SUPER_ADMIN},
            format="json",
        )

        self.assertEqual(response.status_code, 200)
        self.customer.refresh_from_db()
        self.assertEqual(self.customer.role, User.Role.CUSTOMER)

    @override_settings(EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
    def test_password_reset_sends_email_without_returning_token(self):
        response = self.client.post(
            reverse("auth-password-reset"),
            {"email": self.customer.email},
            content_type="application/json",
        )

        self.assertEqual(response.status_code, 200)
        self.assertNotIn("token", response.json())
        self.assertNotIn("uid", response.json())
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn("password/reset/confirm/", mail.outbox[0].body)

    def test_logout_revokes_the_users_refresh_token(self):
        client = APIClient()
        token_response = client.post(
            reverse("auth-login"),
            {"username": self.customer.username, "password": "StrongPassword123!"},
            format="json",
        )
        refresh_token = token_response.data["refresh"]
        client.credentials(HTTP_AUTHORIZATION=f"Bearer {token_response.data['access']}")

        logout_response = client.post(
            reverse("auth-logout"),
            {"refresh": refresh_token},
            format="json",
        )
        refresh_response = APIClient().post(
            reverse("auth-refresh"),
            {"refresh": refresh_token},
            format="json",
        )

        self.assertEqual(logout_response.status_code, 200)
        self.assertEqual(refresh_response.status_code, 401)

    def test_login_does_not_redirect_to_an_external_site(self):
        response = self.client.post(
            reverse("web-login"),
            {
                "username": self.customer.username,
                "password": "StrongPassword123!",
                "next": "https://example.invalid/",
            },
        )

        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.url, "/")

    def test_customer_can_register_and_manage_an_address(self):
        response = self.client.get(reverse("web-register"))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.client.get(reverse("web-storefront")).status_code, 200)

        response = self.client.post(
            reverse("web-register"),
            {
                "username": "new-customer",
                "email": "new@example.com",
                "password": "AnotherStrongPassword456!",
            },
        )
        self.assertEqual(response.status_code, 302)
        user = User.objects.get(username="new-customer")
        self.assertEqual(user.role, User.Role.CUSTOMER)

        response = self.client.post(
            reverse("web-account"),
            {
                "action": "add_address",
                "full_name": "New Customer",
                "phone": "1234567890",
                "line1": "42 Example Street",
                "city": "Bengaluru",
                "state": "Karnataka",
                "postal_code": "560001",
                "country": "India",
            },
        )
        self.assertEqual(response.status_code, 302)
        self.assertTrue(Address.objects.filter(user=user, line1="42 Example Street").exists())
        self.assertEqual(self.client.get(reverse("web-account")).status_code, 200)
        self.assertEqual(self.client.get(reverse("web-cart")).status_code, 200)
        self.assertEqual(self.client.get(reverse("web-orders")).status_code, 200)

        response = self.client.post(
            reverse("web-account"),
            {
                "action": "change_password",
                "old_password": "AnotherStrongPassword456!",
                "new_password": "StrongerPassword789!",
            },
        )
        self.assertEqual(response.status_code, 302)
        user.refresh_from_db()
        self.assertTrue(user.check_password("StrongerPassword789!"))

    def test_invalid_registration_preserves_profile_fields_but_clears_password(self):
        response = self.client.post(
            reverse("web-register"),
            {
                "username": "new-customer",
                "email": "new@example.com",
                "first_name": "Taylor",
                "last_name": "Example",
                "phone": "555-0100",
                "password": "12345678",
            },
        )

        self.assertEqual(response.status_code, 200)
        for field, value in {
            "username": "new-customer",
            "email": "new@example.com",
            "first_name": "Taylor",
            "last_name": "Example",
            "phone": "555-0100",
        }.items():
            self.assertContains(response, f'name="{field}"')
            self.assertContains(response, f'value="{value}"')
        self.assertNotContains(response, 'value="12345678"')
        self.assertFalse(User.objects.filter(username="new-customer").exists())

    def test_admin_dashboard_renders(self):
        self.client.force_login(self.admin)

        response = self.client.get(reverse("web-admin-dashboard"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Recent payments")
        self.assertContains(response, "Recent daily sales")

    def test_api_docs_navigation_is_only_shown_to_admin_users(self):
        self.client.force_login(self.customer)
        response = self.client.get(reverse("web-storefront"))
        self.assertNotContains(response, 'href="/api/docs/"')

        self.client.force_login(self.admin)
        response = self.client.get(reverse("web-storefront"))
        self.assertContains(response, 'href="/api/docs/"')

    def test_admin_inventory_adjustment_is_audited(self):
        category = Category.objects.create(name="Test category", slug="test-category")
        product = Product.objects.create(
            category=category,
            sku="SKU-TEST-1",
            name="Test product",
            slug="test-product",
            price="10.00",
        )
        stock = StockItem.objects.create(product=product, quantity_on_hand=3)
        self.client.force_login(self.admin)
        self.assertEqual(self.client.get(reverse("web-admin-inventory")).status_code, 200)

        response = self.client.post(
            reverse("web-admin-inventory"),
            {
                "product_id": product.id,
                "quantity_delta": "4",
                "note": "New stock delivery",
            },
        )

        self.assertEqual(response.status_code, 302)
        stock.refresh_from_db()
        self.assertEqual(stock.quantity_on_hand, 7)
        movement = StockMovement.objects.get(stock_item=stock)
        self.assertEqual(movement.on_hand_delta, 4)
        self.assertEqual(movement.actor, self.admin)

        unstocked_product = Product.objects.create(
            category=category,
            sku="SKU-TEST-2",
            name="Unstocked product",
            slug="unstocked-product",
            price="15.00",
        )
        response = self.client.post(
            reverse("web-admin-inventory"),
            {
                "product_id": unstocked_product.id,
                "quantity_delta": "5",
                "note": "Initial stock",
            },
        )
        self.assertEqual(response.status_code, 302)
        new_stock = StockItem.objects.get(product=unstocked_product)
        self.assertEqual(new_stock.quantity_on_hand, 5)