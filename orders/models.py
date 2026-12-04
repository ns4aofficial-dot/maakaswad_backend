
from django.db import models
from users.models import User
from food.models import FoodItem


# ==========================================================
# Delivery Address
# ==========================================================

class DeliveryAddress(models.Model):
    user = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        related_name="delivery_addresses"
    )
    full_name = models.CharField(max_length=100, null=True, blank=True)
    address = models.TextField()
    city = models.CharField(max_length=100)
    pincode = models.CharField(max_length=10)
    phone = models.CharField(max_length=15)

    latitude = models.DecimalField(
        max_digits=9,
        decimal_places=6,
        null=True,
        blank=True
    )
    longitude = models.DecimalField(
        max_digits=9,
        decimal_places=6,
        null=True,
        blank=True
    )

    def __str__(self):
        return (
            f"{self.full_name or ''} - {self.address}, "
            f"{self.city} ({self.pincode})"
        )

    class Meta:
        verbose_name_plural = "Delivery Addresses"
        ordering = ['-id']


# ==========================================================
# Order Model
# ==========================================================

class Order(models.Model):

    STATUS_CHOICES = [
        ('pending', 'Pending'),
        ('accepted', 'Accepted'),
        ('preparing', 'Preparing'),
        ('ready_for_pickup', 'Ready for Pickup'),
        ('assigned', 'Assigned'),
        ('picked_up', 'Picked Up'),
        ('out_for_delivery', 'Out for Delivery'),
        ('delivered', 'Delivered'),
        ('cancelled', 'Cancelled'),
    ]

    user = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        related_name='orders'
    )

    assigned_chef = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="chef_orders",
        limit_choices_to={'role': 'chef'}
    )

    assigned_captain = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="captain_orders",
        limit_choices_to={'role': 'captain'}
    )

    # Captains who rejected this order
    rejected_captains = models.ManyToManyField(
        User,
        blank=True,
        related_name="rejected_orders",
        limit_choices_to={'role': 'captain'}
    )

    delivery_address = models.ForeignKey(
        DeliveryAddress,
        on_delete=models.SET_NULL,
        null=True,
        blank=True
    )

    created_at = models.DateTimeField(auto_now_add=True)

    status = models.CharField(
        max_length=30,
        choices=STATUS_CHOICES,
        default='pending'
    )

    total_amount = models.DecimalField(
        max_digits=10,
        decimal_places=2
    )

    delivery_fee = models.DecimalField(
        max_digits=6,
        decimal_places=2,
        default=30.00
    )

    driver_latitude = models.DecimalField(
        max_digits=9,
        decimal_places=6,
        null=True,
        blank=True
    )

    driver_longitude = models.DecimalField(
        max_digits=9,
        decimal_places=6,
        null=True,
        blank=True
    )

    pickup_name = models.CharField(
        max_length=200,
        null=True,
        blank=True
    )

    pickup_latitude = models.DecimalField(
        max_digits=9,
        decimal_places=6,
        null=True,
        blank=True
    )

    pickup_longitude = models.DecimalField(
        max_digits=9,
        decimal_places=6,
        null=True,
        blank=True
    )

    def __str__(self):
        return f"Order #{self.id} - {self.status.upper()}"

    class Meta:
        ordering = ['-created_at']


# ==========================================================
# Order Items
# ==========================================================

class OrderItem(models.Model):
    order = models.ForeignKey(
        Order,
        on_delete=models.CASCADE,
        related_name='items'
    )

    food_item = models.ForeignKey(
        FoodItem,
        on_delete=models.CASCADE
    )

    quantity = models.PositiveIntegerField()

    def __str__(self):
        return (
            f"{self.quantity} x {self.food_item.name} "
            f"(Order #{self.order.id})"
        )

    class Meta:
        verbose_name = "Order Item"
        verbose_name_plural = "Order Items"

        # ==========================================================
# CAPTAIN NOTIFICATIONS
# ==========================================================

class CaptainNotification(models.Model):

    captain = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        related_name="captain_notifications"
    )

    order = models.ForeignKey(
        Order,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="captain_notifications"
    )

    title = models.CharField(max_length=200)
    message = models.TextField()
    notification_type = models.CharField(max_length=100)

    is_read = models.BooleanField(default=False)

    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.title} - {self.captain.username}"