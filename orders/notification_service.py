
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
# SEND NOTIFICATION TO ONE CAPTAIN
# ==========================================================

def send_captain_notification(
    captain,
    title,
    body,
    notification_type,
    order=None,
    extra_data=None,
):
    """
    Saves notification in database and sends FCM
    notification to the captain's registered devices.
    """

    notification = create_captain_notification(
        captain=captain,
        title=title,
        message=body,
        notification_type=notification_type,
        order=order,
    )

    if notification is None:
        return 0

    try:
        tokens = list(
            FCMDevice.objects.filter(
                user=captain
            ).values_list(
                "token",
                flat=True,
            ).distinct()
        )

        if not tokens:
            logger.info(
                "No FCM devices found for captain %s",
                captain.id,
            )
            return 0

        initialize_firebase()

        data = {
            "type": str(notification_type),
        }

        if order:
            data["order_id"] = str(order.id)
            data["status"] = str(order.status)

        if extra_data:
            for key, value in extra_data.items():
                if value is not None:
                    data[str(key)] = str(value)

        total_sent = 0

        for start in range(0, len(tokens), 500):
            batch = tokens[start:start + 500]

            fcm_message = messaging.MulticastMessage(
                notification=messaging.Notification(
                    title=title,
                    body=body,
                ),
                data=data,
                tokens=batch,
            )

            response = messaging.send_each_for_multicast(
                fcm_message
            )

            total_sent += response.success_count

            logger.info(
                "Captain %s notification %s: sent=%s failed=%s",
                captain.id,
                notification_type,
                response.success_count,
                response.failure_count,
            )

        return total_sent

    except Exception:
        logger.exception(
            "Failed to send %s notification to captain %s",
            notification_type,
            captain.id,
        )
        return 0


# ==========================================================
# SEND NEW ORDER NOTIFICATION TO CAPTAINS
# ==========================================================

def send_order_notification_to_captains(order):

    title = "New Delivery Order"
    body = f"Order #{order.id} is ready for pickup."

    try:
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

        total_sent = 0

        for captain in captains:
            sent = send_captain_notification(
                captain=captain,
                order=order,
                title=title,
                body=body,
                notification_type="new_order",
            )

            total_sent += sent

        return total_sent

    except Exception:
        logger.exception(
            "Order notification failed for order %s",
            order.id,
        )
        return 0
