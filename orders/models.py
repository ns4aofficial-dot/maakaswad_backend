
from django.db import models
from django.db.models import Q
from django.utils import timezone

from users.models import User
from food.models import FoodItem


# ==========================================================
# DELIVERY ADDRESS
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
        max_digits=9, decimal_places=6, null=True, blank=True
    )
    longitude = models.DecimalField(
        max_digits=9, decimal_places=6, null=True, blank=True
    )

    def __str__(self):
        return (
            f"{self.full_name or ''} - {self.address}, "
            f"{self.city} ({self.pincode})"
        )

    class Meta:
        verbose_name_plural = "Delivery Addresses"
        ordering = ["-id"]


# ==========================================================
# ORDER MODEL
# ==========================================================

class Order(models.Model):

    STATUS_CHOICES = [
        ("pending", "Pending"),
        ("accepted", "Accepted"),
        ("preparing", "Preparing"),
        ("ready_for_pickup", "Ready for Pickup"),
        ("assigned", "Assigned"),
        ("picked_up", "Picked Up"),
        ("out_for_delivery", "Out for Delivery"),
        ("delivered", "Delivered"),
        ("cancelled", "Cancelled"),
    ]

    user = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        related_name="orders"
    )

    assigned_chef = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="chef_orders",
        limit_choices_to={"role": "chef"}
    )

    assigned_captain = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="captain_orders",
        limit_choices_to={"role": "captain"}
    )

    rejected_captains = models.ManyToManyField(
        User,
        blank=True,
        related_name="rejected_orders",
        limit_choices_to={"role": "captain"}
    )

    delivery_address = models.ForeignKey(
        DeliveryAddress,
        on_delete=models.SET_NULL,
        null=True,
        blank=True
    )

    created_at = models.DateTimeField(auto_now_add=True)

    # Actual delivery completion time.
    delivered_at = models.DateTimeField(
        null=True,
        blank=True,
        db_index=True
    )

    status = models.CharField(
        max_length=30,
        choices=STATUS_CHOICES,
        default="pending"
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
        ordering = ["-created_at"]


# ==========================================================
# ORDER ITEMS
# ==========================================================

class OrderItem(models.Model):

    order = models.ForeignKey(
        Order,
        on_delete=models.CASCADE,
        related_name="items"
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


# ==========================================================
# CAPTAIN WALLET
# ==========================================================

class CaptainWallet(models.Model):

    captain = models.OneToOneField(
        User,
        on_delete=models.CASCADE,
        related_name="captain_wallet",
        limit_choices_to={"role": "captain"}
    )

    lifetime_earnings = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=0.00
    )

    available_balance = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=0.00
    )

    pending_balance = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=0.00
    )

    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"{self.captain.username} - Wallet"


# ==========================================================
# CAPTAIN BANK ACCOUNT
# ==========================================================

class CaptainBankAccount(models.Model):

    captain = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        related_name="captain_bank_accounts",
        limit_choices_to={"role": "captain"}
    )

    account_holder_name = models.CharField(max_length=150)
    bank_name = models.CharField(max_length=150)
    account_number = models.CharField(max_length=30)
    ifsc_code = models.CharField(max_length=20)

    is_verified = models.BooleanField(default=False)
    is_primary = models.BooleanField(default=False)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["captain"],
                condition=Q(is_primary=True),
                name="unique_primary_bank_account_per_captain"
            )
        ]

    def __str__(self):
        return f"{self.captain.username} - {self.bank_name}"


# ==========================================================
# CAPTAIN WITHDRAWAL
# ==========================================================

class CaptainWithdrawal(models.Model):

    STATUS_CHOICES = [
        ("pending", "Pending"),
        ("approved", "Approved"),
        ("processing", "Processing"),
        ("paid", "Paid"),
        ("rejected", "Rejected"),
    ]

    captain = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        related_name="captain_withdrawals",
        limit_choices_to={"role": "captain"}
    )

    bank_account = models.ForeignKey(
        CaptainBankAccount,
        on_delete=models.PROTECT,
        related_name="withdrawals"
    )

    amount = models.DecimalField(
        max_digits=12,
        decimal_places=2
    )

    status = models.CharField(
        max_length=20,
        choices=STATUS_CHOICES,
        default="pending"
    )

    transaction_reference = models.CharField(
        max_length=150,
        blank=True,
        null=True
    )

    admin_note = models.TextField(
        blank=True,
        null=True
    )

    # Admin audit information
    reviewed_by = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="reviewed_captain_withdrawals"
    )

    reviewed_at = models.DateTimeField(
        null=True,
        blank=True
    )

    processed_at = models.DateTimeField(
        null=True,
        blank=True
    )

    requested_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    paid_at = models.DateTimeField(
        blank=True,
        null=True
    )

    def __str__(self):
        return (
            f"Withdrawal #{self.id} - "
            f"{self.captain.username} - ₹{self.amount}"
        )

    class Meta:
        ordering = ["-requested_at"]


# ==========================================================
# CAPTAIN WALLET TRANSACTIONS
# ==========================================================

class CaptainWalletTransaction(models.Model):

    TYPE_CHOICES = [
        ("earning", "Delivery Earning"),
        ("withdrawal", "Withdrawal"),
        ("refund", "Withdrawal Refund"),
        ("adjustment", "Admin Adjustment"),
        ("bonus", "Incentive Bonus"),
        ("deduction", "Earnings Deduction"),
    ]

    captain = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        related_name="wallet_transactions",
        limit_choices_to={"role": "captain"}
    )

    transaction_type = models.CharField(
        max_length=20,
        choices=TYPE_CHOICES
    )

    amount = models.DecimalField(
        max_digits=12,
        decimal_places=2
    )

    order = models.OneToOneField(
        Order,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="captain_earning_transaction"
    )

    withdrawal = models.ForeignKey(
        CaptainWithdrawal,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="wallet_transactions"
    )

    description = models.CharField(
        max_length=255,
        blank=True
    )

    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return (
            f"{self.captain.username} - "
            f"{self.transaction_type} - ₹{self.amount}"
        )


# ==========================================================
# CAPTAIN INCENTIVE CAMPAIGN
# ==========================================================

class CaptainIncentiveCampaign(models.Model):

    PERIOD_CHOICES = [
        ("daily", "Daily"),
        ("weekly", "Weekly"),
        ("custom", "Custom"),
    ]

    title = models.CharField(max_length=200)
    description = models.TextField(blank=True)

    period_type = models.CharField(
        max_length=20,
        choices=PERIOD_CHOICES,
        default="daily"
    )

    target_orders = models.PositiveIntegerField(default=1)

    bonus_amount = models.DecimalField(
        max_digits=10,
        decimal_places=2
    )

    start_at = models.DateTimeField()
    end_at = models.DateTimeField()

    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.CheckConstraint(
                condition=Q(bonus_amount__gt=0),
                name="captain_campaign_bonus_positive"
            ),
            models.CheckConstraint(
                condition=Q(target_orders__gt=0),
                name="captain_campaign_target_positive"
            ),
        ]

    def __str__(self):
        return self.title

    @property
    def is_current(self):
        current = timezone.now()
        return (
            self.is_active
            and self.start_at <= current <= self.end_at
        )


# ==========================================================
# CAPTAIN INCENTIVE REWARD
# One reward per captain per campaign
# ==========================================================

class CaptainIncentiveReward(models.Model):

    STATUS_CHOICES = [
        ("qualified", "Qualified"),
        ("credited", "Credited"),
    ]

    captain = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        related_name="captain_incentive_rewards",
        limit_choices_to={"role": "captain"}
    )

    campaign = models.ForeignKey(
        CaptainIncentiveCampaign,
        on_delete=models.PROTECT,
        related_name="rewards"
    )

    completed_orders = models.PositiveIntegerField(default=0)

    bonus_amount = models.DecimalField(
        max_digits=10,
        decimal_places=2
    )

    status = models.CharField(
        max_length=20,
        choices=STATUS_CHOICES,
        default="qualified"
    )

    wallet_transaction = models.OneToOneField(
        CaptainWalletTransaction,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="incentive_reward"
    )

    qualified_at = models.DateTimeField(
        null=True,
        blank=True
    )

    credited_at = models.DateTimeField(
        null=True,
        blank=True
    )

    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["captain", "campaign"],
                name="unique_captain_campaign_reward"
            )
        ]

    def __str__(self):
        return (
            f"{self.captain.username} - "
            f"{self.campaign.title} - ₹{self.bonus_amount}"
        )


# ==========================================================
# CAPTAIN EARNINGS ADJUSTMENT
# ==========================================================

class CaptainEarningsAdjustment(models.Model):

    ADJUSTMENT_TYPES = [
        ("bonus", "Bonus"),
        ("deduction", "Deduction"),
        ("correction", "Correction"),
    ]

    STATUS_CHOICES = [
        ("pending", "Pending Review"),
        ("approved", "Approved"),
        ("rejected", "Rejected"),
    ]

    captain = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        related_name="captain_earnings_adjustments",
        limit_choices_to={"role": "captain"}
    )

    adjustment_type = models.CharField(
        max_length=20,
        choices=ADJUSTMENT_TYPES
    )

    # Positive amount is credited; negative amount is deducted.
    amount = models.DecimalField(
        max_digits=12,
        decimal_places=2
    )

    reason = models.TextField()

    status = models.CharField(
        max_length=20,
        choices=STATUS_CHOICES,
        default="pending"
    )

    created_by = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="created_captain_adjustments"
    )

    reviewed_by = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="reviewed_captain_adjustments"
    )

    wallet_transaction = models.OneToOneField(
        CaptainWalletTransaction,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="earnings_adjustment"
    )

    admin_note = models.TextField(blank=True)

    created_at = models.DateTimeField(auto_now_add=True)
    reviewed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.CheckConstraint(
                condition=~Q(amount=0),
                name="captain_adjustment_amount_nonzero"
            )
        ]

    def __str__(self):
        return (
            f"{self.captain.username} - "
            f"{self.adjustment_type} - ₹{self.amount}"
        )


# ==========================================================
# CAPTAIN PAYMENT DISPUTE / SUPPORT REQUEST
# ==========================================================

class CaptainPaymentDispute(models.Model):

    STATUS_CHOICES = [
        ("open", "Open"),
        ("in_review", "In Review"),
        ("resolved", "Resolved"),
        ("rejected", "Rejected"),
    ]

    captain = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        related_name="captain_payment_disputes",
        limit_choices_to={"role": "captain"}
    )

    withdrawal = models.ForeignKey(
        CaptainWithdrawal,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="payment_disputes"
    )

    wallet_transaction = models.ForeignKey(
        CaptainWalletTransaction,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="payment_disputes"
    )

    subject = models.CharField(max_length=200)
    description = models.TextField()

    status = models.CharField(
        max_length=20,
        choices=STATUS_CHOICES,
        default="open"
    )

    admin_response = models.TextField(blank=True)

    reviewed_by = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="reviewed_captain_disputes"
    )

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    resolved_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return (
            f"Dispute #{self.id} - "
            f"{self.captain.username} - {self.status}"
        )
