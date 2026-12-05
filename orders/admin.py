
from django.contrib import admin
from .models import (
    Order,
    OrderItem,
    DeliveryAddress,
    CaptainNotification,
    CaptainWallet,
    CaptainBankAccount,
    CaptainWithdrawal,
    CaptainWalletTransaction,
)


# ==========================================================
# ORDER ADMIN ACTIONS
# ==========================================================

@admin.action(description="Accept Selected Orders")
def accept_orders(modeladmin, request, queryset):
    queryset.update(status="accepted")


@admin.action(description="Mark as Out for Delivery")
def mark_out_for_delivery(modeladmin, request, queryset):
    queryset.update(status="out_for_delivery")


@admin.action(description="Reject / Cancel Selected Orders")
def reject_orders(modeladmin, request, queryset):
    queryset.update(status="cancelled")


# ==========================================================
# ORDER ADMIN
# ==========================================================

@admin.register(Order)
class OrderAdmin(admin.ModelAdmin):

    list_display = (
        "id",
        "user",
        "assigned_chef",
        "assigned_captain",
        "status",
        "total_amount",
        "delivery_fee",
        "created_at",
    )

    list_filter = (
        "status",
        "created_at",
    )

    search_fields = (
        "user__username",
        "assigned_chef__username",
        "assigned_captain__username",
        "delivery_address__city",
    )

    ordering = ("-created_at",)

    actions = [
        accept_orders,
        mark_out_for_delivery,
        reject_orders,
    ]


# ==========================================================
# ORDER ITEM ADMIN
# ==========================================================

@admin.register(OrderItem)
class OrderItemAdmin(admin.ModelAdmin):

    list_display = (
        "order",
        "food_item",
        "quantity",
    )

    search_fields = (
        "order__id",
        "food_item__name",
    )

    list_filter = (
        "food_item__name",
    )


# ==========================================================
# DELIVERY ADDRESS ADMIN
# ==========================================================

@admin.register(DeliveryAddress)
class DeliveryAddressAdmin(admin.ModelAdmin):

    list_display = (
        "user",
        "full_name",
        "address",
        "city",
        "pincode",
        "phone",
    )

    search_fields = (
        "user__username",
        "city",
        "pincode",
        "address",
        "phone",
    )

    list_filter = (
        "city",
    )


# ==========================================================
# CAPTAIN NOTIFICATION ADMIN
# ==========================================================

@admin.register(CaptainNotification)
class CaptainNotificationAdmin(admin.ModelAdmin):

    list_display = (
        "id",
        "captain",
        "title",
        "notification_type",
        "is_read",
        "created_at",
    )

    list_filter = (
        "notification_type",
        "is_read",
        "created_at",
    )

    search_fields = (
        "captain__username",
        "title",
        "message",
    )

    ordering = ("-created_at",)


# ==========================================================
# CAPTAIN WALLET ADMIN
# ==========================================================

@admin.register(CaptainWallet)
class CaptainWalletAdmin(admin.ModelAdmin):

    list_display = (
        "captain",
        "lifetime_earnings",
        "available_balance",
        "pending_balance",
        "updated_at",
    )

    search_fields = (
        "captain__username",
        "captain__email",
    )

    ordering = ("-updated_at",)

    readonly_fields = (
        "updated_at",
    )


# ==========================================================
# CAPTAIN BANK ACCOUNT ADMIN
# ==========================================================

@admin.action(description="Verify Selected Bank Accounts")
def verify_bank_accounts(modeladmin, request, queryset):
    queryset.update(is_verified=True)


@admin.action(description="Unverify Selected Bank Accounts")
def unverify_bank_accounts(modeladmin, request, queryset):
    queryset.update(is_verified=False)


@admin.register(CaptainBankAccount)
class CaptainBankAccountAdmin(admin.ModelAdmin):

    list_display = (
        "captain",
        "account_holder_name",
        "bank_name",
        "ifsc_code",
        "is_verified",
        "is_primary",
        "created_at",
    )

    list_filter = (
        "is_verified",
        "is_primary",
        "bank_name",
    )

    search_fields = (
        "captain__username",
        "account_holder_name",
        "bank_name",
        "ifsc_code",
    )

    actions = [
        verify_bank_accounts,
        unverify_bank_accounts,
    ]

    readonly_fields = (
        "created_at",
        "updated_at",
    )

    # Never display full bank account numbers in the list.
    def get_queryset(self, request):
        return super().get_queryset(request).select_related("captain")


# ==========================================================
# CAPTAIN WITHDRAWAL ADMIN
# ==========================================================

@admin.register(CaptainWithdrawal)
class CaptainWithdrawalAdmin(admin.ModelAdmin):

    list_display = (
        "id",
        "captain",
        "amount",
        "status",
        "bank_account",
        "transaction_reference",
        "requested_at",
        "paid_at",
    )

    list_filter = (
        "status",
        "requested_at",
        "paid_at",
    )

    search_fields = (
        "captain__username",
        "captain__email",
        "transaction_reference",
    )

    ordering = ("-requested_at",)

    readonly_fields = (
        "captain",
        "bank_account",
        "amount",
        "requested_at",
        "updated_at",
        "paid_at",
    )

    # Withdrawal status will be controlled through
    # the safe approval and payout workflow added next.
    def has_add_permission(self, request):
        return False


# ==========================================================
# CAPTAIN WALLET TRANSACTION ADMIN
# ==========================================================

@admin.register(CaptainWalletTransaction)
class CaptainWalletTransactionAdmin(admin.ModelAdmin):

    list_display = (
        "id",
        "captain",
        "transaction_type",
        "amount",
        "order",
        "withdrawal",
        "created_at",
    )

    list_filter = (
        "transaction_type",
        "created_at",
    )

    search_fields = (
        "captain__username",
        "description",
    )

    ordering = ("-created_at",)

    readonly_fields = (
        "captain",
        "transaction_type",
        "amount",
        "order",
        "withdrawal",
        "description",
        "created_at",
    )

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
