import hashlib
import hmac

from django.test import TestCase, override_settings
from django.urls import reverse
from rest_framework.test import APIClient


@override_settings(DEBUG=False, PAYMENT_WEBHOOK_SECRET="test-webhook-secret")
class PaymentWebhookSecurityTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.url = reverse("payment-webhook")
        self.body = (
            b'{"event_id":"evt-test","event_type":"PAYMENT.SUCCEEDED",'
            b'"transaction_reference":"TXN-NOT-FOUND"}'
        )

    def test_webhook_rejects_missing_or_invalid_signature(self):
        for signature in ("", "incorrect"):
            with self.subTest(signature=signature):
                response = self.client.post(
                    self.url,
                    self.body,
                    content_type="application/json",
                    HTTP_X_WEBHOOK_SIGNATURE=signature,
                )
                self.assertEqual(response.status_code, 403)

    def test_valid_signature_passes_verification(self):
        signature = hmac.new(
            b"test-webhook-secret",
            self.body,
            hashlib.sha256,
        ).hexdigest()

        response = self.client.post(
            self.url,
            self.body,
            content_type="application/json",
            HTTP_X_WEBHOOK_SIGNATURE=signature,
        )

        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()["detail"], "Payment transaction not found.")

    @override_settings(PAYMENT_WEBHOOK_SECRET="")
    def test_webhook_is_unavailable_without_production_secret(self):
        response = self.client.post(
            self.url,
            self.body,
            content_type="application/json",
        )

        self.assertEqual(response.status_code, 503)