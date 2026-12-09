
from django.contrib import admin, messages

from .models import (
    Order,
    OrderItem,
    DeliveryAddress,
    CaptainNotification,
    CaptainWallet,
    CaptainBankAccount,
    CaptainWithdrawal,
    CaptainWalletTransaction,
    CaptainIncentiveCampaign,
    CaptainIncentiveReward,
    CaptainEarningsAdjustment,
    CaptainPaymentDispute,
)

from .earnings_services import (
    approve_earnings_adjustment,
    reject_earnings_adjustment,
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

    def get_queryset(self, request):
        return super().get_queryset(request).select_related("captain")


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


# ==========================================================
# CAPTAIN INCENTIVE CAMPAIGN ADMIN
# ==========================================================

@admin.register(CaptainIncentiveCampaign)
class CaptainIncentiveCampaignAdmin(admin.ModelAdmin):

    list_display = (
        "id",
        "title",
        "period_type",
        "target_orders",
        "bonus_amount",
        "start_at",
        "end_at",
        "is_active",
    )

    list_filter = (
        "period_type",
        "is_active",
        "start_at",
        "end_at",
    )

    search_fields = (
        "title",
        "description",
    )

    ordering = ("-created_at",)

    readonly_fields = (
        "created_at",
    )

    fieldsets = (
        ("Campaign Details", {
            "fields": (
                "title",
                "description",
                "period_type",
            )
        }),
        ("Target & Reward", {
            "fields": (
                "target_orders",
                "bonus_amount",
            )
        }),
        ("Campaign Duration", {
            "fields": (
                "start_at",
                "end_at",
                "is_active",
            )
        }),
        ("System Information", {
            "fields": ("created_at",)
        }),
    )


# ==========================================================
# CAPTAIN INCENTIVE REWARD ADMIN
# ==========================================================

@admin.register(CaptainIncentiveReward)
class CaptainIncentiveRewardAdmin(admin.ModelAdmin):

    list_display = (
        "id",
        "captain",
        "campaign",
        "completed_orders",
        "bonus_amount",
        "status",
        "qualified_at",
        "credited_at",
    )

    list_filter = (
        "status",
        "campaign",
        "created_at",
    )

    search_fields = (
        "captain__username",
        "campaign__title",
    )

    ordering = ("-created_at",)

    readonly_fields = (
        "captain",
        "campaign",
        "completed_orders",
        "bonus_amount",
        "status",
        "wallet_transaction",
        "qualified_at",
        "credited_at",
        "created_at",
    )

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


# ==========================================================
# CAPTAIN EARNINGS ADJUSTMENT ADMIN ACTIONS
# ==========================================================

@admin.action(description="Approve Selected Earnings Adjustments")
def approve_earnings_adjustments(modeladmin, request, queryset):

    approved_count = 0
    failed_count = 0

    for adjustment in queryset:
        try:
            approve_earnings_adjustment(
                adjustment.id,
                request.user,
            )

            approved_count += 1

        except ValueError as error:
            failed_count += 1

            modeladmin.message_user(
                request,
                f"Adjustment #{adjustment.id}: {error}",
                level=messages.WARNING,
            )

        except CaptainEarningsAdjustment.DoesNotExist:
            failed_count += 1

            modeladmin.message_user(
                request,
                f"Adjustment #{adjustment.id} was not found.",
                level=messages.ERROR,
            )

    if approved_count:
        modeladmin.message_user(
            request,
            f"{approved_count} earnings adjustment(s) approved successfully.",
            level=messages.SUCCESS,
        )

    if failed_count:
        modeladmin.message_user(
            request,
            f"{failed_count} adjustment(s) could not be approved.",
            level=messages.WARNING,
        )


@admin.action(description="Reject Selected Earnings Adjustments")
def reject_earnings_adjustments(modeladmin, request, queryset):

    rejected_count = 0
    failed_count = 0

    for adjustment in queryset:
        try:
            reject_earnings_adjustment(
                adjustment.id,
                request.user,
                admin_note=adjustment.admin_note or "",
            )

            rejected_count += 1

        except ValueError as error:
            failed_count += 1

            modeladmin.message_user(
                request,
                f"Adjustment #{adjustment.id}: {error}",
                level=messages.WARNING,
            )

        except CaptainEarningsAdjustment.DoesNotExist:
            failed_count += 1

            modeladmin.message_user(
                request,
                f"Adjustment #{adjustment.id} was not found.",
                level=messages.ERROR,
            )

    if rejected_count:
        modeladmin.message_user(
            request,
            f"{rejected_count} earnings adjustment(s) rejected successfully.",
            level=messages.SUCCESS,
        )

    if failed_count:
        modeladmin.message_user(
            request,
            f"{failed_count} adjustment(s) could not be rejected.",
            level=messages.WARNING,
        )


# ==========================================================
# CAPTAIN EARNINGS ADJUSTMENT ADMIN
# ==========================================================

@admin.register(CaptainEarningsAdjustment)
class CaptainEarningsAdjustmentAdmin(admin.ModelAdmin):

    list_display = (
        "id",
        "captain",
        "adjustment_type",
        "amount",
        "status",
        "created_by",
        "reviewed_by",
        "created_at",
        "reviewed_at",
    )

    list_filter = (
        "adjustment_type",
        "status",
        "created_at",
    )

    search_fields = (
        "captain__username",
        "captain__email",
        "reason",
    )

    ordering = ("-created_at",)

    readonly_fields = (
        "status",
        "reviewed_by",
        "wallet_transaction",
        "reviewed_at",
        "created_at",
    )

    actions = [
        approve_earnings_adjustments,
        reject_earnings_adjustments,
    ]

    fieldsets = (
        ("Adjustment Details", {
            "fields": (
                "captain",
                "adjustment_type",
                "amount",
                "reason",
            )
        }),
        ("Review", {
            "fields": (
                "status",
                "admin_note",
                "created_by",
                "reviewed_by",
                "reviewed_at",
                "wallet_transaction",
            )
        }),
        ("System Information", {
            "fields": ("created_at",)
        }),
    )

    def get_queryset(self, request):
        return super().get_queryset(request).select_related(
            "captain",
            "created_by",
            "reviewed_by",
            "wallet_transaction",
        )


# ==========================================================
# CAPTAIN PAYMENT DISPUTE ADMIN
# ==========================================================

@admin.register(CaptainPaymentDispute)
class CaptainPaymentDisputeAdmin(admin.ModelAdmin):

    list_display = (
        "id",
        "captain",
        "subject",
        "status",
        "withdrawal",
        "wallet_transaction",
        "reviewed_by",
        "created_at",
        "resolved_at",
    )

    list_filter = (
        "status",
        "created_at",
        "updated_at",
    )

    search_fields = (
        "captain__username",
        "captain__email",
        "subject",
        "description",
    )

    ordering = ("-created_at",)

    readonly_fields = (
        "captain",
        "withdrawal",
        "wallet_transaction",
        "subject",
        "description",
        "reviewed_by",
        "created_at",
        "updated_at",
        "resolved_at",
    )

    fieldsets = (
        ("Captain Complaint", {
            "fields": (
                "captain",
                "subject",
                "description",
                "withdrawal",
                "wallet_transaction",
            )
        }),
        ("Admin Response", {
            "fields": (
                "status",
                "admin_response",
                "reviewed_by",
                "resolved_at",
            )
        }),
        ("System Information", {
            "fields": (
                "created_at",
                "updated_at",
            )
        }),
    )
