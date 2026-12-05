
import logging
from datetime import timedelta
from decimal import Decimal, InvalidOperation

from django.db import transaction
from django.db.models import Q, Sum, F
from django.utils.timezone import now
from django.shortcuts import get_object_or_404

from rest_framework import generics, permissions, status
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import Order, DeliveryAddress, CaptainNotification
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

        with transaction.atomic():
            order = get_object_or_404(
                Order.objects.select_for_update(),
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
            order.save(update_fields=["status"])

            captain_id = request.user.id
            updated_order_id = order.id

            # ORDER PICKED UP
            if new_status == "picked_up":
                transaction.on_commit(
                    lambda cid=captain_id, oid=updated_order_id:
                    send_captain_notification(
                        captain=User.objects.get(id=cid),
                        order=Order.objects.get(id=oid),
                        title="Order Picked Up",
                        body=f"You picked up Order #{oid}.",
                        notification_type="order_picked_up",
                    )
                )

            # OUT FOR DELIVERY
            elif new_status == "out_for_delivery":
                transaction.on_commit(
                    lambda cid=captain_id, oid=updated_order_id:
                    send_captain_notification(
                        captain=User.objects.get(id=cid),
                        order=Order.objects.get(id=oid),
                        title="Out for Delivery",
                        body=f"Order #{oid} is now out for delivery.",
                        notification_type="out_for_delivery",
                    )
                )

            # ORDER DELIVERED + WALLET CREDIT
            elif new_status == "delivered":

                # Existing total earnings update
                User.objects.filter(
                    id=captain_id
                ).update(
                    total_earnings=F("total_earnings") + order.delivery_fee
                )

                # Credit captain wallet.
                # Wallet service prevents duplicate order credits.
                from .wallet_services import credit_delivery_earning

                credit_delivery_earning(order.id)

                delivery_amount = str(order.delivery_fee)

                # Order delivered notification
                transaction.on_commit(
                    lambda cid=captain_id, oid=updated_order_id:
                    send_captain_notification(
                        captain=User.objects.get(id=cid),
                        order=Order.objects.get(id=oid),
                        title="Order Delivered",
                        body=f"Order #{oid} delivered successfully.",
                        notification_type="order_delivered",
                    )
                )

                # Earnings credited notification
                transaction.on_commit(
                    lambda cid=captain_id, oid=updated_order_id, amount=delivery_amount:
                    send_captain_notification(
                        captain=User.objects.get(id=cid),
                        order=Order.objects.get(id=oid),
                        title="Earnings Credited",
                        body=f"₹{amount} added to your delivery earnings.",
                        notification_type="earnings_credited",
                        extra_data={"amount": amount},
                    )
                )

        return Response({
            "detail": "Order status updated by captain.",
            "order_id": order.id,
            "status": order.status
        })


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
            created_at__date=now().date()
        ).aggregate(
            total=Sum("total_amount")
        )["total"] or Decimal("0.00")

        week_earnings = delivered_orders.filter(
            created_at__gte=now() - timedelta(days=7)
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
            created_at__date=now().date()
        ).aggregate(
            total=Sum("delivery_fee")
        )["total"] or Decimal("0.00")

        captain_week = delivered_orders.filter(
            created_at__gte=now() - timedelta(days=7)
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
            created_at__date=now().date()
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
