
import logging

from django.conf import settings
from firebase_admin import messaging

from maakaswad.firebase import initialize_firebase
from users.models import FCMDevice

logger = logging.getLogger(__name__)


def send_order_notification_to_captains(order):

    try:
        # Initialize Firebase before sending
        initialize_firebase()

        # Find all eligible captains
        devices = (
            FCMDevice.objects.filter(
                user__role="captain",
                user__is_online=True,
                user__is_approved=True,
                user__registration_paid=True,
                user__notifications_enabled=True,
            )
            .exclude(user__in=order.rejected_captains.all())
            .values_list("token", flat=True)
            .distinct()
        )

        tokens = list(devices)

        if not tokens:
            logger.info("No eligible captain devices for order %s", order.id)
            return 0

        # Firebase supports up to 500 tokens per multicast message
        total_sent = 0

        for start in range(0, len(tokens), 500):
            batch = tokens[start:start + 500]

            message = messaging.MulticastMessage(
                notification=messaging.Notification(
                    title="New Delivery Order",
                    body=f"Order #{order.id} is ready for pickup.",
                ),
                data={
                    "type": "new_order",
                    "order_id": str(order.id),
                    "status": order.status,
                },
                tokens=batch,
            )

            response = messaging.send_each_for_multicast(message)
            total_sent += response.success_count

            logger.info(
                "Order %s: sent=%s failed=%s",
                order.id,
                response.success_count,
                response.failure_count,
            )

        return total_sent

    except Exception:
        logger.exception("FCM notification failed for order %s", order.id)
        return 0
