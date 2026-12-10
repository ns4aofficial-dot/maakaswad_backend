
import logging
from datetime import timedelta
from decimal import Decimal, InvalidOperation

from django.db import transaction
from django.core.exceptions import ValidationError
from django.db.models import Q, Sum, F
from django.utils.timezone import now
from django.shortcuts import get_object_or_404
from django.http import Http404

from rest_framework import generics, permissions, status
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import (
    Order,
    DeliveryAddress,
    CaptainNotification,
    CaptainWallet,
    CaptainBankAccount,
    CaptainWithdrawal,
    CaptainWalletTransaction,
)
from .notification_service import (
    send_order_notification_to_captains,
    send_captain_notification,
)
from .serializers import (
    OrderSerializer,
    OrderDetailSerializer,
    PlaceOrderSerializer,
    DeliveryAddressSerializer,
    DriverLocationUpdateSerializer,
    ChefStatusUpdateSerializer,
    CaptainStatusUpdateSerializer,
    CaptainNotificationSerializer,
)

from users.models import User

logger = logging.getLogger(__name__)


# ==========================================================
# CUSTOMER - PLACE ORDER
# ==========================================================

class PlaceOrderView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request):
        serializer = PlaceOrderSerializer(
            data=request.data,
            context={'request': request}
        )

        if serializer.is_valid():
            order = serializer.save()
            return Response(
                OrderDetailSerializer(order).data,
                status=status.HTTP_201_CREATED
            )

        return Response(
            serializer.errors,
            status=status.HTTP_400_BAD_REQUEST
        )


# ==========================================================
# CUSTOMER - MY ORDERS
# ==========================================================

class UserOrderListView(generics.ListAPIView):
    permission_classes = [permissions.IsAuthenticated]
    serializer_class = OrderSerializer

    def get_queryset(self):
        return (
            Order.objects
            .filter(user=self.request.user)
            .select_related(
                'user',
                'assigned_chef',
                'assigned_captain',
                'delivery_address'
            )
            .prefetch_related('items')
            .order_by('-created_at')
        )


class UserOrderDetailView(generics.RetrieveAPIView):
    permission_classes = [permissions.IsAuthenticated]
    serializer_class = OrderDetailSerializer

    def get_queryset(self):
        return (
            Order.objects
            .filter(user=self.request.user)
            .select_related(
                'user',
                'assigned_chef',
                'assigned_captain',
                'delivery_address'
            )
            .prefetch_related('items')
        )


# ==========================================================
# CUSTOMER - CANCEL ORDER
# ==========================================================

class CancelOrderView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request, order_id):
        order = get_object_or_404(
            Order,
            id=order_id,
            user=request.user
        )

        if order.status != "pending":
            return Response(
                {"detail": "Order cannot be cancelled."},
                status=status.HTTP_400_BAD_REQUEST
            )

        if now() - order.created_at > timedelta(minutes=2):
            return Response(
                {"detail": "Cancel period expired."},
                status=status.HTTP_400_BAD_REQUEST
            )

        order.status = "cancelled"
        order.save(update_fields=["status"])

        return Response({
            "detail": "Order cancelled successfully."
        })


# ==========================================================
# CHEF - VIEW ORDERS
# ==========================================================

class ChefOrderListView(generics.ListAPIView):
    permission_classes = [permissions.IsAuthenticated]
    serializer_class = OrderSerializer

    def get_queryset(self):
        if self.request.user.role != "chef":
            return Order.objects.none()

        return (
            Order.objects
            .filter(
                Q(assigned_chef=self.request.user) |
                Q(status="pending")
            )
            .select_related(
                'user',
                'assigned_chef',
                'assigned_captain',
                'delivery_address'
            )
            .prefetch_related('items')
            .distinct()
            .order_by("-created_at")
        )


# ==========================================================
# CHEF - ACCEPT ORDER
# ==========================================================

class ChefAcceptOrderView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request, order_id):
        if request.user.role != "chef":
            return Response(
                {"detail": "Only chef allowed."},
                status=status.HTTP_403_FORBIDDEN
            )

        with transaction.atomic():
            order = get_object_or_404(
                Order.objects.select_for_update(),
                id=order_id
            )

            if order.status != "pending":
                return Response(
                    {"detail": "Order already taken."},
                    status=status.HTTP_400_BAD_REQUEST
                )

            order.assigned_chef = request.user
            order.status = "accepted"
            order.save(
                update_fields=["assigned_chef", "status"]
            )

        return Response({
            "detail": "Order accepted successfully",
            "order_id": order.id,
            "status": order.status
        })


# ==========================================================
# CHEF - UPDATE KITCHEN GPS
# PATCH /api/orders/chef/location/
# ==========================================================

class ChefLocationUpdateView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def patch(self, request):
        if request.user.role != "chef":
            return Response(
                {"detail": "Only chef allowed."},
                status=status.HTTP_403_FORBIDDEN
            )

        latitude = request.data.get("latitude")
        longitude = request.data.get("longitude")

        if latitude is None or longitude is None:
            return Response(
                {"detail": "Latitude and longitude are required."},
                status=status.HTTP_400_BAD_REQUEST
            )

        try:
            latitude = Decimal(str(latitude))
            longitude = Decimal(str(longitude))
        except (InvalidOperation, TypeError, ValueError):
            return Response(
                {"detail": "Invalid latitude or longitude."},
                status=status.HTTP_400_BAD_REQUEST
            )

        if not Decimal("-90") <= latitude <= Decimal("90"):
            return Response(
                {"detail": "Latitude must be between -90 and 90."},
                status=status.HTTP_400_BAD_REQUEST
            )

        if not Decimal("-180") <= longitude <= Decimal("180"):
            return Response(
                {"detail": "Longitude must be between -180 and 180."},
                status=status.HTTP_400_BAD_REQUEST
            )

        request.user.chef_latitude = latitude
        request.user.chef_longitude = longitude
        request.user.save(
            update_fields=["chef_latitude", "chef_longitude"]
        )

        return Response({
            "detail": "Chef kitchen location updated successfully.",
            "pickup_location": {
                "latitude": float(latitude),
                "longitude": float(longitude)
            }
        })


# ==========================================================
# CHEF - UPDATE ORDER STATUS
# ==========================================================

class ChefUpdateStatusView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def patch(self, request, order_id):
        if request.user.role != "chef":
            return Response(
                {"detail": "Only chef allowed."},
                status=status.HTTP_403_FORBIDDEN
            )

        order = get_object_or_404(
            Order,
            id=order_id,
            assigned_chef=request.user
        )

        serializer = ChefStatusUpdateSerializer(
            order,
            data=request.data,
            partial=True
        )

        if not serializer.is_valid():
            return Response(
                serializer.errors,
                status=status.HTTP_400_BAD_REQUEST
            )

        new_status = serializer.validated_data.get("status")
        previous_status = order.status

        if new_status == "ready_for_pickup":
            latitude = request.user.chef_latitude
            longitude = request.user.chef_longitude

            if latitude is None or longitude is None:
                return Response(
                    {
                        "detail": (
                            "Chef pickup location is missing. "
                            "Please save your kitchen GPS location first."
                        ),
                        "pickup_location_required": True
                    },
                    status=status.HTTP_400_BAD_REQUEST
                )

            serializer.save(
                pickup_latitude=latitude,
                pickup_longitude=longitude,
                pickup_name=request.user.username
            )

            if previous_status != "ready_for_pickup":
                transaction.on_commit(
                    lambda order_id=order.id:
                    send_order_notification_to_captains(
                        Order.objects.get(id=order_id)
                    )
                )
        else:
            serializer.save()

        return Response({
            "detail": "Order status updated by chef.",
            "order_id": order.id,
            "status": order.status
        })


# ==========================================================
# CAPTAIN - VIEW ASSIGNED ORDERS
# ==========================================================

class CaptainOrderListView(generics.ListAPIView):
    permission_classes = [permissions.IsAuthenticated]
    serializer_class = OrderSerializer

    def get_queryset(self):
        if self.request.user.role != "captain":
            return Order.objects.none()

        return (
            Order.objects
            .filter(assigned_captain=self.request.user)
            .select_related(
                'user',
                'assigned_chef',
                'assigned_captain',
                'delivery_address'
            )
            .prefetch_related('items')
            .order_by("-created_at")
        )


# ==========================================================
# CAPTAIN - VIEW AVAILABLE ORDERS
# GET /api/orders/captain/available-orders/
# ==========================================================

class CaptainAvailableOrdersView(generics.ListAPIView):
    permission_classes = [permissions.IsAuthenticated]
    serializer_class = OrderSerializer

    def get_queryset(self):
        captain = self.request.user

        if (
            captain.role != "captain"
            or not captain.is_online
            or not captain.is_approved
            or not captain.registration_paid
        ):
            return Order.objects.none()

        return (
            Order.objects
            .filter(
                status="ready_for_pickup",
                assigned_captain__isnull=True
            )
            .exclude(rejected_captains=captain)
            .select_related(
                "user",
                "assigned_chef",
                "assigned_captain",
                "delivery_address"
            )
            .prefetch_related("items")
            .order_by("-created_at")
            .distinct()
        )


# ==========================================================
# CAPTAIN - ACCEPT ORDER
# FIRST ACCEPT WINS
# POST /api/orders/captain/accept/<order_id>/
# ==========================================================

class CaptainAcceptOrderView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request, order_id):
        captain = request.user

        if captain.role != "captain":
            return Response(
                {"detail": "Only captains can accept orders."},
                status=status.HTTP_403_FORBIDDEN
            )

        if (
            not captain.is_online
            or not captain.is_approved
            or not captain.registration_paid
        ):
            return Response(
                {"detail": "You are not eligible to accept orders."},
                status=status.HTTP_403_FORBIDDEN
            )

        with transaction.atomic():
            try:
                order = (
                    Order.objects
                    .select_for_update()
                    .get(id=order_id)
                )
            except Order.DoesNotExist:
                return Response(
                    {"detail": "Order not found."},
                    status=status.HTTP_404_NOT_FOUND
                )

            if order.status != "ready_for_pickup":
                return Response(
                    {"detail": "This order is no longer available."},
                    status=status.HTTP_409_CONFLICT
                )

            if order.assigned_captain_id is not None:
                return Response(
                    {
                        "detail": (
                            "Another captain has already "
                            "accepted this order."
                        )
                    },
                    status=status.HTTP_409_CONFLICT
                )

            if order.rejected_captains.filter(
                id=captain.id
            ).exists():
                return Response(
                    {"detail": "You have already rejected this order."},
                    status=status.HTTP_403_FORBIDDEN
                )

            if (
                order.pickup_latitude is None
                or order.pickup_longitude is None
            ):
                return Response(
                    {"detail": "Pickup location is unavailable."},
                    status=status.HTTP_400_BAD_REQUEST
                )

            order.assigned_captain = captain
            order.status = "assigned"
            order.save(
                update_fields=["assigned_captain", "status"]
            )

            captain_id = captain.id
            accepted_order_id = order.id
            transaction.on_commit(
                lambda cid=captain_id, oid=accepted_order_id:
                send_captain_notification(
                    captain=User.objects.get(id=cid),
                    order=Order.objects.get(id=oid),
                    title="Order Accepted",
                    body=f"You accepted Order #{oid}.",
                    notification_type="order_accepted",
                )
            )

        return Response(
            {
                "detail": "Order accepted successfully.",
                "order_id": order.id,
                "status": order.status
            },
            status=status.HTTP_200_OK
        )


# ==========================================================
# CAPTAIN - REJECT ORDER
# POST /api/orders/captain/reject/<order_id>/
# ==========================================================

class CaptainRejectOrderView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request, order_id):
        captain = request.user

        if captain.role != "captain":
            return Response(
                {"detail": "Only captains can reject orders."},
                status=status.HTTP_403_FORBIDDEN
            )

        with transaction.atomic():
            try:
                order = (
                    Order.objects
                    .select_for_update()
                    .get(id=order_id)
                )
            except Order.DoesNotExist:
                return Response(
                    {"detail": "Order not found."},
                    status=status.HTTP_404_NOT_FOUND
                )

            if order.status != "ready_for_pickup":
                return Response(
                    {"detail": "This order is no longer available."},
                    status=status.HTTP_409_CONFLICT
                )

            if order.assigned_captain_id is not None:
                return Response(
                    {"detail": "This order has already been accepted."},
                    status=status.HTTP_409_CONFLICT
                )

            if order.rejected_captains.filter(
                id=captain.id
            ).exists():
                return Response(
                    {"detail": "You have already rejected this order."},
                    status=status.HTTP_400_BAD_REQUEST
                )

            order.rejected_captains.add(captain)

        return Response(
            {
                "detail": "Order rejected successfully.",
                "order_id": order.id
            },
            status=status.HTTP_200_OK
        )


# ==========================================================
# CAPTAIN - UPDATE ORDER STATUS
# ==========================================================

class CaptainUpdateStatusView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def patch(self, request, order_id):
        if request.user.role != "captain":
            return Response(
                {"detail": "Only captain allowed."},
                status=status.HTTP_403_FORBIDDEN
            )

        serializer = CaptainStatusUpdateSerializer(
            data=request.data,
            partial=True
        )

        if not serializer.is_valid():
            return Response(
                serializer.errors,
                status=status.HTTP_400_BAD_REQUEST
            )

        new_status = serializer.validated_data.get("status")

        allowed_transitions = {
            "assigned": ["picked_up"],
            "picked_up": ["out_for_delivery", "delivered"],
            "out_for_delivery": ["delivered"],
        }

        try:
            with transaction.atomic():
                # Lock only the Order row. PostgreSQL raises
                # NotSupportedError when FOR UPDATE attempts to lock the
                # nullable side of an outer join.
                order = get_object_or_404(
                    Order.objects.select_for_update(of=("self",)),
                    id=order_id,
                    assigned_captain=request.user
                )

                old_status = order.status

                if new_status not in allowed_transitions.get(old_status, []):
                    return Response(
                        {
                            "detail": "Invalid order status transition.",
                            "current_status": old_status,
                            "requested_status": new_status
                        },
                        status=status.HTTP_400_BAD_REQUEST
                    )

                order.status = new_status
                update_fields = ["status"]

                if new_status == "delivered":
                    order.delivered_at = now()
                    update_fields.append("delivered_at")

                order.save(update_fields=update_fields)

                captain_id = request.user.id
                updated_order_id = order.id

                # Notifications run after commit. robust=True prevents a
                # notification failure from changing a successful API result.
                if new_status == "picked_up":
                    transaction.on_commit(
                        lambda cid=captain_id, oid=updated_order_id:
                        send_captain_notification(
                            captain=User.objects.get(id=cid),
                            order=Order.objects.get(id=oid),
                            title="Order Picked Up",
                            body=f"You picked up Order #{oid}.",
                            notification_type="order_picked_up",
                        ),
                        robust=True
                    )

                elif new_status == "out_for_delivery":
                    transaction.on_commit(
                        lambda cid=captain_id, oid=updated_order_id:
                        send_captain_notification(
                            captain=User.objects.get(id=cid),
                            order=Order.objects.get(id=oid),
                            title="Out for Delivery",
                            body=f"Order #{oid} is now out for delivery.",
                            notification_type="out_for_delivery",
                        ),
                        robust=True
                    )

                elif new_status == "delivered":
                    from .wallet_services import credit_delivery_earning

                    already_credited = CaptainWalletTransaction.objects.filter(
                        order_id=order.id,
                        transaction_type="earning",
                    ).exists()

                    # Keep delivery status and wallet credit in one atomic
                    # transaction so a failed credit rolls both back.
                    credit_delivery_earning(order.id)

                    if not already_credited:
                        User.objects.filter(id=captain_id).update(
                            total_earnings=(
                                F("total_earnings") + order.delivery_fee
                            )
                        )

                    delivery_amount = str(order.delivery_fee)

                    transaction.on_commit(
                        lambda cid=captain_id, oid=updated_order_id:
                        send_captain_notification(
                            captain=User.objects.get(id=cid),
                            order=Order.objects.get(id=oid),
                            title="Order Delivered",
                            body=f"Order #{oid} delivered successfully.",
                            notification_type="order_delivered",
                        ),
                        robust=True
                    )

                    transaction.on_commit(
                        lambda cid=captain_id,
                        oid=updated_order_id,
                        amount=delivery_amount:
                        send_captain_notification(
                            captain=User.objects.get(id=cid),
                            order=Order.objects.get(id=oid),
                            title="Earnings Credited",
                            body=f"₹{amount} added to your delivery earnings.",
                            notification_type="earnings_credited",
                            extra_data={"amount": amount},
                        ),
                        robust=True
                    )

            return Response({
                "detail": "Order status updated by captain.",
                "order_id": order.id,
                "status": order.status
            }, status=status.HTTP_200_OK)

        except Http404:
            raise

        except Exception as exc:
            logger.exception(
                "Captain order status update failed. "
                "Order ID: %s | Captain ID: %s",
                order_id,
                request.user.id
            )

            return Response(
                {
                    "detail": "Unable to update order status.",
                    "error_type": type(exc).__name__,
                    "error_message": str(exc)[:500],  # TEMPORARY diagnostic detail
                    "error_code": "CAPTAIN_STATUS_UPDATE_FAILED"
                },
                status=status.HTTP_500_INTERNAL_SERVER_ERROR
            )


# ==========================================================
# ASSIGN CAPTAIN - OLD AUTOMATIC ASSIGNMENT DISABLED
# ==========================================================

class AssignCaptainView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request, order_id):
        return Response(
            {
                "detail": (
                    "Automatic captain assignment is disabled. "
                    "Captains must accept available orders themselves."
                )
            },
            status=status.HTTP_410_GONE
        )


# ==========================================================
# CUSTOMER - TRACK ORDER
# ==========================================================

class TrackOrderView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request, order_id):
        order = get_object_or_404(
            Order.objects.select_related(
                'user',
                'assigned_chef',
                'assigned_captain',
                'delivery_address'
            ).prefetch_related('items'),
            id=order_id,
            user=request.user
        )

        return Response(OrderSerializer(order).data)


# ==========================================================
# CAPTAIN - UPDATE DRIVER LOCATION
# ==========================================================

class UpdateDriverLocationView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def patch(self, request, order_id):
        if request.user.role != "captain":
            return Response(
                {"detail": "Only captain allowed."},
                status=status.HTTP_403_FORBIDDEN
            )

        order = get_object_or_404(
            Order,
            id=order_id,
            assigned_captain=request.user
        )

        serializer = DriverLocationUpdateSerializer(
            order,
            data=request.data,
            partial=True
        )

        if serializer.is_valid():
            serializer.save()
            return Response({
                "detail": "Driver location updated."
            })

        return Response(
            serializer.errors,
            status=status.HTTP_400_BAD_REQUEST
        )


# ==========================================================
# DELIVERY ADDRESS - CREATE
# ==========================================================

class CreateDeliveryAddressView(generics.CreateAPIView):
    serializer_class = DeliveryAddressSerializer
    permission_classes = [permissions.IsAuthenticated]

    def perform_create(self, serializer):
        serializer.save(user=self.request.user)


# ==========================================================
# DELIVERY ADDRESS - LIST
# ==========================================================

class ListDeliveryAddressesView(generics.ListAPIView):
    serializer_class = DeliveryAddressSerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        return DeliveryAddress.objects.filter(
            user=self.request.user
        )


# ==========================================================
# DELIVERY ADDRESS - RETRIEVE / UPDATE / DELETE
# ==========================================================

class DeliveryAddressDetailView(
    generics.RetrieveUpdateDestroyAPIView
):
    serializer_class = DeliveryAddressSerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        return DeliveryAddress.objects.filter(
            user=self.request.user
        )


# ==========================================================
# CHEF EARNINGS
# ==========================================================

class ChefEarningsView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        if request.user.role != "chef":
            return Response(
                {"detail": "Only chef allowed."},
                status=status.HTTP_403_FORBIDDEN
            )

        delivered_orders = Order.objects.filter(
            assigned_chef=request.user,
            status="delivered"
        )

        total_earnings = delivered_orders.aggregate(
            total=Sum("total_amount")
        )["total"] or Decimal("0.00")

        today_earnings = delivered_orders.filter(
            delivered_at__date=now().date()
        ).aggregate(
            total=Sum("total_amount")
        )["total"] or Decimal("0.00")

        week_earnings = delivered_orders.filter(
            delivered_at__gte=now() - timedelta(days=7)
        ).aggregate(
            total=Sum("total_amount")
        )["total"] or Decimal("0.00")

        return Response({
            "today": today_earnings,
            "week": week_earnings,
            "total": total_earnings,
            "orders": delivered_orders.count()
        })


# ==========================================================
# CAPTAIN EARNINGS
# ==========================================================

class CaptainEarningsView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        if request.user.role != "captain":
            return Response(
                {"detail": "Only captain allowed."},
                status=status.HTTP_403_FORBIDDEN
            )

        delivered_orders = Order.objects.filter(
            assigned_captain=request.user,
            status="delivered"
        )

        captain_total = delivered_orders.aggregate(
            total=Sum("delivery_fee")
        )["total"] or Decimal("0.00")

        captain_today = delivered_orders.filter(
            delivered_at__date=now().date()
        ).aggregate(
            total=Sum("delivery_fee")
        )["total"] or Decimal("0.00")

        captain_week = delivered_orders.filter(
            delivered_at__gte=now() - timedelta(days=7)
        ).aggregate(
            total=Sum("delivery_fee")
        )["total"] or Decimal("0.00")

        return Response({
            "captain_today": captain_today,
            "captain_week": captain_week,
            "captain_total": captain_total,
            "orders": delivered_orders.count()
        })


# ==========================================================
# CAPTAIN DASHBOARD
# ==========================================================

class CaptainDashboardView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        if request.user.role != "captain":
            return Response(
                {"detail": "Only captain allowed."},
                status=status.HTTP_403_FORBIDDEN
            )

        orders = (
            Order.objects
            .filter(assigned_captain=request.user)
            .select_related(
                'user',
                'assigned_chef',
                'assigned_captain',
                'delivery_address'
            )
            .prefetch_related('items')
        )

        new_orders = orders.filter(
            status="assigned"
        ).count()

        in_progress = orders.filter(
            status__in=["picked_up", "out_for_delivery"]
        ).count()

        delivered = orders.filter(
            status="delivered"
        ).count()

        earnings_today = orders.filter(
            status="delivered",
            delivered_at__date=now().date()
        ).aggregate(
            total=Sum("delivery_fee")
        )["total"] or Decimal("0.00")

        active_orders = orders.exclude(
            status__in=["delivered", "cancelled"]
        )

        return Response({
            "new_orders": new_orders,
            "in_progress": in_progress,
            "delivered": delivered,
            "earnings_today": str(earnings_today),
            "is_online": request.user.is_online,
            "active_orders": OrderSerializer(
                active_orders,
                many=True
            ).data
        })



# ==========================================================
# CAPTAIN - NOTIFICATIONS
# ==========================================================

class CaptainNotificationListView(generics.ListAPIView):
    """List notifications belonging only to the authenticated captain."""
    permission_classes = [permissions.IsAuthenticated]
    serializer_class = CaptainNotificationSerializer

    def get_queryset(self):
        if self.request.user.role != "captain":
            return CaptainNotification.objects.none()

        return (
            CaptainNotification.objects
            .filter(captain=self.request.user)
            .select_related("order")
            .order_by("-created_at")
        )


class CaptainNotificationUnreadCountView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        if request.user.role != "captain":
            return Response(
                {"detail": "Only captains can view notifications."},
                status=status.HTTP_403_FORBIDDEN
            )

        unread_count = CaptainNotification.objects.filter(
            captain=request.user,
            is_read=False
        ).count()

        return Response({"unread_count": unread_count})


class CaptainNotificationMarkReadView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def patch(self, request, notification_id):
        if request.user.role != "captain":
            return Response(
                {"detail": "Only captains can update notifications."},
                status=status.HTTP_403_FORBIDDEN
            )

        notification = get_object_or_404(
            CaptainNotification,
            id=notification_id,
            captain=request.user
        )

        if not notification.is_read:
            notification.is_read = True
            notification.save(update_fields=["is_read"])

        return Response({
            "detail": "Notification marked as read.",
            "notification": CaptainNotificationSerializer(notification).data
        })


class CaptainNotificationReadAllView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request):
        if request.user.role != "captain":
            return Response(
                {"detail": "Only captains can update notifications."},
                status=status.HTTP_403_FORBIDDEN
            )

        updated_count = CaptainNotification.objects.filter(
            captain=request.user,
            is_read=False
        ).update(is_read=True)

        return Response({
            "detail": "All notifications marked as read.",
            "updated_count": updated_count
        })


class CaptainNotificationClearView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def delete(self, request):
        if request.user.role != "captain":
            return Response(
                {"detail": "Only captains can clear notifications."},
                status=status.HTTP_403_FORBIDDEN
            )

        deleted_count, _ = CaptainNotification.objects.filter(
            captain=request.user
        ).delete()

        return Response({
            "detail": "Notifications cleared successfully.",
            "deleted_count": deleted_count
        })

# ==========================================================
# CAPTAIN WALLET - SUMMARY
# GET /api/orders/captain/wallet/
# ==========================================================

class CaptainWalletSummaryView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        if request.user.role != "captain":
            return Response(
                {"detail": "Only captains can access the wallet."},
                status=status.HTTP_403_FORBIDDEN
            )

        from .wallet_services import get_or_create_wallet

        wallet = get_or_create_wallet(request.user)

        delivered_orders = Order.objects.filter(
            assigned_captain=request.user,
            status="delivered"
        )
        today = now().date()
        month_start = today.replace(day=1)

        today_earnings = delivered_orders.filter(
            delivered_at__date=today
        ).aggregate(total=Sum("delivery_fee"))["total"] or Decimal("0.00")

        week_earnings = delivered_orders.filter(
            delivered_at__gte=now() - timedelta(days=7)
        ).aggregate(total=Sum("delivery_fee"))["total"] or Decimal("0.00")

        month_earnings = delivered_orders.filter(
            delivered_at__date__gte=month_start
        ).aggregate(total=Sum("delivery_fee"))["total"] or Decimal("0.00")

        return Response({
            "lifetime_earnings": str(wallet.lifetime_earnings),
            "available_balance": str(wallet.available_balance),
            "pending_balance": str(wallet.pending_balance),
            "today_earnings": str(today_earnings),
            "week_earnings": str(week_earnings),
            "month_earnings": str(month_earnings),
            "delivered_orders": delivered_orders.count(),
        })


# ==========================================================
# CAPTAIN WALLET - BANK ACCOUNTS
# GET/POST /api/orders/captain/bank-accounts/
# ==========================================================

class CaptainBankAccountListCreateView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        if request.user.role != "captain":
            return Response(
                {"detail": "Only captains can view bank accounts."},
                status=status.HTTP_403_FORBIDDEN
            )

        accounts = CaptainBankAccount.objects.filter(
            captain=request.user
        ).order_by("-is_primary", "-created_at")

        data = []
        for account in accounts:
            number = account.account_number or ""
            masked_number = (
                ("*" * max(len(number) - 4, 0)) + number[-4:]
                if number else ""
            )
            data.append({
                "id": account.id,
                "account_holder_name": account.account_holder_name,
                "bank_name": account.bank_name,
                "account_number_masked": masked_number,
                "ifsc_code": account.ifsc_code,
                "is_verified": account.is_verified,
                "is_primary": account.is_primary,
                "created_at": account.created_at,
            })

        return Response(data)

    def post(self, request):
        if request.user.role != "captain":
            return Response(
                {"detail": "Only captains can add bank accounts."},
                status=status.HTTP_403_FORBIDDEN
            )

        holder = str(request.data.get("account_holder_name", "")).strip()
        bank = str(request.data.get("bank_name", "")).strip()
        account_number = str(request.data.get("account_number", "")).strip()
        ifsc = str(request.data.get("ifsc_code", "")).strip().upper()

        if not all([holder, bank, account_number, ifsc]):
            return Response(
                {"detail": "Account holder, bank name, account number and IFSC are required."},
                status=status.HTTP_400_BAD_REQUEST
            )

        if not account_number.isdigit() or not (8 <= len(account_number) <= 20):
            return Response(
                {"detail": "Enter a valid bank account number."},
                status=status.HTTP_400_BAD_REQUEST
            )

        if len(ifsc) != 11:
            return Response(
                {"detail": "Enter a valid 11-character IFSC code."},
                status=status.HTTP_400_BAD_REQUEST
            )

        with transaction.atomic():
            # Lock the captain row so two simultaneous first-account requests
            # cannot both attempt to become the primary account.
            captain = User.objects.select_for_update().get(pk=request.user.pk)
            has_primary = CaptainBankAccount.objects.filter(
                captain=captain,
                is_primary=True,
            ).exists()
            account = CaptainBankAccount.objects.create(
                captain=captain,
                account_holder_name=holder,
                bank_name=bank,
                account_number=account_number,
                ifsc_code=ifsc,
                is_primary=not has_primary,
                is_verified=False,
            )

        return Response({
            "detail": "Bank account added. Admin verification is required before withdrawal.",
            "id": account.id,
            "account_holder_name": account.account_holder_name,
            "bank_name": account.bank_name,
            "account_number_masked": ("*" * max(len(account_number) - 4, 0)) + account_number[-4:],
            "ifsc_code": account.ifsc_code,
            "is_verified": account.is_verified,
            "is_primary": account.is_primary,
        }, status=status.HTTP_201_CREATED)


# ==========================================================
# CAPTAIN WALLET - DELETE BANK ACCOUNT
# DELETE /api/orders/captain/bank-accounts/<account_id>/
# ==========================================================

class CaptainBankAccountDeleteView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def delete(self, request, account_id):
        if request.user.role != "captain":
            return Response(
                {"detail": "Only captains can delete bank accounts."},
                status=status.HTTP_403_FORBIDDEN
            )

        with transaction.atomic():
            account = get_object_or_404(
                CaptainBankAccount.objects.select_for_update(),
                id=account_id,
                captain=request.user,
            )

            if CaptainWithdrawal.objects.filter(
                bank_account=account,
                status__in=["pending", "approved", "processing"],
            ).exists():
                return Response(
                    {"detail": "This bank account is linked to an active withdrawal."},
                    status=status.HTTP_400_BAD_REQUEST,
                )

            was_primary = account.is_primary
            captain_id = account.captain_id
            account.delete()

            if was_primary:
                replacement = (
                    CaptainBankAccount.objects
                    .select_for_update()
                    .filter(captain_id=captain_id)
                    .order_by("-is_verified", "created_at")
                    .first()
                )
                if replacement:
                    replacement.is_primary = True
                    replacement.save(update_fields=["is_primary"])

        return Response({"detail": "Bank account deleted successfully."})


# ==========================================================
# CAPTAIN WALLET - REQUEST WITHDRAWAL
# POST /api/orders/captain/withdraw/
# ==========================================================

class CaptainWithdrawalRequestView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request):
        if request.user.role != "captain":
            return Response(
                {"detail": "Only captains can request withdrawals."},
                status=status.HTTP_403_FORBIDDEN
            )

        bank_account_id = request.data.get("bank_account_id")
        raw_amount = request.data.get("amount")

        try:
            amount = Decimal(str(raw_amount)).quantize(Decimal("0.01"))
        except (InvalidOperation, TypeError, ValueError):
            return Response(
                {"detail": "Enter a valid withdrawal amount."},
                status=status.HTTP_400_BAD_REQUEST
            )

        if not amount.is_finite():
            return Response(
                {"detail": "Enter a finite withdrawal amount."},
                status=status.HTTP_400_BAD_REQUEST
            )

        if amount <= Decimal("0.00"):
            return Response(
                {"detail": "Withdrawal amount must be greater than zero."},
                status=status.HTTP_400_BAD_REQUEST
            )

        if amount < Decimal("100.00"):
            return Response(
                {"detail": "Minimum withdrawal amount is ₹100."},
                status=status.HTTP_400_BAD_REQUEST
            )

        try:
            bank_account = CaptainBankAccount.objects.get(
                id=bank_account_id,
                captain=request.user
            )
        except (CaptainBankAccount.DoesNotExist, TypeError, ValueError):
            return Response(
                {"detail": "Select a valid bank account belonging to you."},
                status=status.HTTP_400_BAD_REQUEST
            )

        from .wallet_services import request_withdrawal

        try:
            withdrawal = request_withdrawal(
                captain=request.user,
                bank_account_id=bank_account.id,
                amount=amount
            )
        except ValidationError as exc:
            return Response(
                {"detail": getattr(exc, "messages", [str(exc)])},
                status=status.HTTP_400_BAD_REQUEST
            )
        except ValueError as exc:
            return Response(
                {"detail": str(exc)},
                status=status.HTTP_400_BAD_REQUEST
            )

        return Response({
            "detail": "Withdrawal request submitted for admin approval.",
            "withdrawal_id": withdrawal.id,
            "amount": str(withdrawal.amount),
            "status": withdrawal.status,
        }, status=status.HTTP_201_CREATED)


# ==========================================================
# CAPTAIN WALLET - WITHDRAWAL HISTORY
# GET /api/orders/captain/withdrawals/
# ==========================================================

class CaptainWithdrawalHistoryView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        if request.user.role != "captain":
            return Response(
                {"detail": "Only captains can view withdrawal history."},
                status=status.HTTP_403_FORBIDDEN
            )

        withdrawals = CaptainWithdrawal.objects.filter(
            captain=request.user
        ).select_related("bank_account").order_by("-requested_at")

        data = []
        for item in withdrawals:
            number = item.bank_account.account_number or ""
            masked_number = (
                ("*" * max(len(number) - 4, 0)) + number[-4:]
                if number else ""
            )
            data.append({
                "id": item.id,
                "amount": str(item.amount),
                "status": item.status,
                "bank_name": item.bank_account.bank_name,
                "account_number_masked": masked_number,
                "transaction_reference": item.transaction_reference,
                "admin_note": item.admin_note,
                "requested_at": item.requested_at,
                "updated_at": item.updated_at,
                "reviewed_at": item.reviewed_at,
                "processed_at": item.processed_at,
                "paid_at": item.paid_at,
            })

        return Response(data)


# ==========================================================
# CAPTAIN WALLET - TRANSACTION HISTORY
# GET /api/orders/captain/transactions/
# ==========================================================

class CaptainWalletTransactionHistoryView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        if request.user.role != "captain":
            return Response(
                {"detail": "Only captains can view wallet transactions."},
                status=status.HTTP_403_FORBIDDEN
            )

        transactions = CaptainWalletTransaction.objects.filter(
            captain=request.user
        ).select_related("order", "withdrawal").order_by("-created_at")

        data = []
        for item in transactions:
            data.append({
                "id": item.id,
                "type": item.transaction_type,
                "amount": str(item.amount),
                "description": item.description,
                "order_id": item.order_id,
                "withdrawal_id": item.withdrawal_id,
                "created_at": item.created_at,
            })

        return Response(data)

# ==========================================================
# CAPTAIN EARNINGS CHART
# GET /api/orders/captain/earnings-chart/?period=7|30
# ==========================================================

class CaptainEarningsChartView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        if request.user.role != "captain":
            return Response(
                {"detail": "Only captains can view earnings charts."},
                status=status.HTTP_403_FORBIDDEN
            )

        try:
            period = int(request.query_params.get("period", 7))
        except (TypeError, ValueError):
            return Response(
                {"detail": "Period must be 7 or 30."},
                status=status.HTTP_400_BAD_REQUEST
            )

        if period not in (7, 30):
            return Response(
                {"detail": "Period must be 7 or 30."},
                status=status.HTTP_400_BAD_REQUEST
            )

        from datetime import timedelta
        from django.db.models import Count
        from django.db.models.functions import TruncDate

        today = now().date()
        start_date = today - timedelta(days=period - 1)

        daily_rows = (
            Order.objects.filter(
                assigned_captain=request.user,
                status="delivered",
                delivered_at__date__gte=start_date,
                delivered_at__date__lte=today,
            )
            .annotate(day=TruncDate("delivered_at"))
            .values("day")
            .annotate(
                earnings=Sum("delivery_fee"),
                orders_count=Count("id"),
            )
            .order_by("day")
        )

        earnings_by_date = {row["day"]: row for row in daily_rows}
        chart_data = []

        for offset in range(period):
            current_day = start_date + timedelta(days=offset)
            row = earnings_by_date.get(current_day, {})
            chart_data.append({
                "date": current_day.isoformat(),
                "earnings": str(row.get("earnings") or Decimal("0.00")),
                "orders": row.get("orders_count", 0),
            })

        total_earnings = sum(
            (Decimal(item["earnings"]) for item in chart_data),
            Decimal("0.00"),
        )

        return Response({
            "period": period,
            "total_earnings": str(total_earnings),
            "chart": chart_data,
        })
