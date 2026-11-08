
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

from .models import Order, DeliveryAddress
from .serializers import (
    OrderSerializer,
    OrderDetailSerializer,
    PlaceOrderSerializer,
    DeliveryAddressSerializer,
    DriverLocationUpdateSerializer,
    ChefStatusUpdateSerializer,
    CaptainStatusUpdateSerializer,
)

from users.models import User


logger = logging.getLogger(__name__)


# ==========================================================
# CUSTOMER - Place Order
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
# CUSTOMER - My Orders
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
# CUSTOMER - Cancel Order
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
# CHEF - View Orders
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
# CHEF - Accept Order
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
# CHEF - Update Kitchen GPS Location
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
# CHEF - Update Order Status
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

        # Do not mark an order ready unless the chef's real
        # kitchen pickup coordinates have been saved.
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

            order.pickup_latitude = latitude
            order.pickup_longitude = longitude
            order.pickup_name = request.user.username

            serializer.save(
                pickup_latitude=latitude,
                pickup_longitude=longitude,
                pickup_name=request.user.username
            )

        else:
            serializer.save()

        return Response({
            "detail": "Order status updated by chef.",
            "order_id": order.id,
            "status": order.status
        })


# ==========================================================
# CAPTAIN - View Assigned Orders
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
# CAPTAIN - Update Order Status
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

            # Add captain earnings only once, when delivered.
            if new_status == "delivered":
                User.objects.filter(
                    id=request.user.id
                ).update(
                    total_earnings=F("total_earnings") + order.delivery_fee
                )

        return Response({
            "detail": "Order status updated by captain.",
            "order_id": order.id,
            "status": order.status
        })


# ==========================================================
# ASSIGN CAPTAIN
# ==========================================================

class AssignCaptainView(APIView):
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
                id=order_id,
                assigned_chef=request.user
            )

            if order.status != "ready_for_pickup":
                return Response(
                    {
                        "detail": (
                            "Order must be ready for pickup "
                            "before assigning a captain."
                        )
                    },
                    status=status.HTTP_400_BAD_REQUEST
                )

            if (
                order.pickup_latitude is None
                or order.pickup_longitude is None
            ):
                return Response(
                    {
                        "detail": "Chef pickup location is missing."
                    },
                    status=status.HTTP_400_BAD_REQUEST
                )

            captain = (
                User.objects
                .filter(
                    role="captain",
                    is_online=True,
                    is_approved=True,
                    registration_paid=True
                )
                .exclude(id__isnull=True)
                .order_by("id")
                .first()
            )

            if not captain:
                return Response(
                    {"detail": "No approved online captain available."},
                    status=status.HTTP_404_NOT_FOUND
                )

            order.assigned_captain = captain
            order.status = "assigned"

            order.save(
                update_fields=["assigned_captain", "status"]
            )

        return Response({
            "detail": "Captain assigned successfully.",
            "captain": captain.username,
            "order_id": order.id,
            "status": order.status
        })


# ==========================================================
# CUSTOMER - Track Order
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
# CAPTAIN - Update Driver Location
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
# DELIVERY ADDRESS - Create
# ==========================================================

class CreateDeliveryAddressView(generics.CreateAPIView):
    serializer_class = DeliveryAddressSerializer
    permission_classes = [permissions.IsAuthenticated]

    def perform_create(self, serializer):
        serializer.save(user=self.request.user)


# ==========================================================
# DELIVERY ADDRESS - List
# ==========================================================

class ListDeliveryAddressesView(generics.ListAPIView):
    serializer_class = DeliveryAddressSerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        return DeliveryAddress.objects.filter(
            user=self.request.user
        )


# ==========================================================
# DELIVERY ADDRESS - Retrieve / Update / Delete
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

        # Get all orders assigned to this captain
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

        # Dashboard counts
        new_orders = orders.filter(
            status="assigned"
        ).count()

        in_progress = orders.filter(
            status__in=["picked_up", "out_for_delivery"]
        ).count()

        delivered = orders.filter(
            status="delivered"
        ).count()

        # Today's earnings
        earnings_today = orders.filter(
            status="delivered",
            created_at__date=now().date()
        ).aggregate(
            total=Sum("delivery_fee")
        )["total"] or Decimal("0.00")

        # Active deliveries
        active_orders = orders.exclude(
            status__in=["delivered", "cancelled"]
        )

        return Response({
            "new_orders": new_orders,
            "in_progress": in_progress,
            "delivered": delivered,
            "earnings_today": str(earnings_today),

            # Current captain online/offline status
            "is_online": request.user.is_online,

            "active_orders": OrderSerializer(
                active_orders,
                many=True
            ).data
        })
