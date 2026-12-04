
import logging

from firebase_admin import messaging

from maakaswad.firebase import initialize_firebase
from users.models import User, FCMDevice

from .models import CaptainNotification

logger = logging.getLogger(__name__)


# ==========================================================
# CREATE CAPTAIN NOTIFICATION IN DATABASE
# ==========================================================

def create_captain_notification(
    captain,
    title,
    message,
    notification_type,
    order=None,
):
    try:
        notification = CaptainNotification.objects.create(
            captain=captain,
            order=order,
            title=title,
            message=message,
            notification_type=notification_type,
        )

        return notification

    except Exception:
        logger.exception(
            "Failed to save notification for captain %s",
            captain.id,
        )
        return None


# ==========================================================
# SEND NEW ORDER NOTIFICATION TO CAPTAINS
# ==========================================================

def send_order_notification_to_captains(order):

    title = "New Delivery Order"
    body = f"Order #{order.id} is ready for pickup."

    try:
        # Find all eligible captains
        captains = User.objects.filter(
            role="captain",
            is_online=True,
            is_approved=True,
            registration_paid=True,
            notifications_enabled=True,
        ).exclude(
            id__in=order.rejected_captains.values_list(
                "id",
                flat=True,
            )
        )

        # Save notification separately for each captain
        for captain in captains:
            create_captain_notification(
                captain=captain,
                order=order,
                title=title,
                message=body,
                notification_type="new_order",
            )

        # Find Firebase devices of eligible captains
        devices = (
            FCMDevice.objects.filter(
                user__in=captains,
            )
            .values_list("token", flat=True)
            .distinct()
        )

        tokens = list(devices)

        if not tokens:
            logger.info(
                "No eligible captain devices for order %s",
                order.id,
            )
            return 0

        # Initialize Firebase
        initialize_firebase()

        # Firebase supports up to 500 tokens per multicast message
        total_sent = 0

        for start in range(0, len(tokens), 500):

            batch = tokens[start:start + 500]

            message = messaging.MulticastMessage(
                notification=messaging.Notification(
                    title=title,
                    body=body,
                ),
                data={
                    "type": "new_order",
                    "order_id": str(order.id),
                    "status": order.status,
                },
                tokens=batch,
            )

            response = messaging.send_each_for_multicast(
                message
            )

            total_sent += response.success_count

            logger.info(
                "Order %s: sent=%s failed=%s",
                order.id,
                response.success_count,
                response.failure_count,
            )

        return total_sent

    except Exception:
        logger.exception(
            "FCM notification failed for order %s",
            order.id,
        )
        return 0
