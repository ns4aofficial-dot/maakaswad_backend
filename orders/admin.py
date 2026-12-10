from django.contrib import admin, messages
from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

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

from .wallet_services import (
    approve_withdrawal,
    process_withdrawal,
    mark_withdrawal_paid,
    reject_withdrawal,
)


def _service_error_text(error):
    if isinstance(error, ValidationError):
        return "; ".join(error.messages)
    return str(error)


# ==========================================================
# ORDER ADMIN ACTIONS
# ==========================================================

@admin.action(description="Accept Selected Orders")
def accept_orders(modeladmin, request, queryset):
    updated = 0
    for order in queryset:
        if order.status != "pending":
            continue
        changed = Order.objects.filter(
            pk=order.pk,
            status="pending"
        ).update(status="accepted")
        updated += changed

    modeladmin.message_user(
        request,
        f"{updated} order(s) accepted. Other orders were skipped because their status had changed.",
        level=messages.SUCCESS if updated else messages.WARNING,
    )


@admin.action(description="Mark Selected Orders as Out for Delivery")
def mark_out_for_delivery(modeladmin, request, queryset):
    updated = 0
    for order in queryset:
        if order.status not in ("picked_up", "assigned"):
            continue
        changed = Order.objects.filter(
            pk=order.pk,
            status=order.status
        ).update(status="out_for_delivery")
        updated += changed

    modeladmin.message_user(
        request,
        f"{updated} order(s) marked out for delivery.",
        level=messages.SUCCESS if updated else messages.WARNING,
    )


@admin.action(description="Reject / Cancel Selected Orders")
def reject_orders(modeladmin, request, queryset):
    updated = 0
    for order in queryset:
        if order.status not in ("pending", "accepted", "preparing"):
            continue
        changed = Order.objects.filter(
            pk=order.pk,
            status=order.status
        ).update(status="cancelled")
        updated += changed

    modeladmin.message_user(
        request,
        f"{updated} order(s) cancelled. Orders already in delivery were skipped.",
        level=messages.SUCCESS if updated else messages.WARNING,
    )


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
        "delivered_at",
    )

    list_filter = (
        "status",
        "created_at",
        "delivered_at",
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

    readonly_fields = (
        "created_at",
        "delivered_at",
    )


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

    list_filter = ("city",)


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
    readonly_fields = ("updated_at",)

    def get_queryset(self, request):
        return super().get_queryset(request).select_related("captain")

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


# ==========================================================
# CAPTAIN BANK ACCOUNT ADMIN
# ==========================================================

@admin.action(description="Verify Selected Bank Accounts")
def verify_bank_accounts(modeladmin, request, queryset):
    updated = queryset.update(is_verified=True)
    modeladmin.message_user(
        request,
        f"{updated} bank account(s) verified.",
        level=messages.SUCCESS,
    )


@admin.action(description="Unverify Selected Bank Accounts")
def unverify_bank_accounts(modeladmin, request, queryset):
    updated = queryset.update(is_verified=False)
    modeladmin.message_user(
        request,
        f"{updated} bank account(s) unverified.",
        level=messages.WARNING,
    )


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
        "captain",
        "account_number",
        "created_at",
        "updated_at",
    )

    def get_queryset(self, request):
        return super().get_queryset(request).select_related("captain")


# ==========================================================
# CAPTAIN WITHDRAWAL ADMIN ACTIONS
# ==========================================================

@admin.action(description="Approve Selected Withdrawal Requests")
def approve_withdrawals_action(modeladmin, request, queryset):
    success_count = 0
    failed_count = 0

    for item in queryset:
        try:
            approve_withdrawal(item.id, admin_user=request.user)
            success_count += 1
        except (ValidationError, ValueError) as error:
            failed_count += 1
            modeladmin.message_user(
                request,
                f"Withdrawal #{item.id}: {_service_error_text(error)}",
                level=messages.WARNING,
            )

    if success_count:
        modeladmin.message_user(
            request,
            f"{success_count} withdrawal(s) approved.",
            level=messages.SUCCESS,
        )
    if failed_count:
        modeladmin.message_user(
            request,
            f"{failed_count} withdrawal(s) could not be approved.",
            level=messages.WARNING,
        )


@admin.action(description="Move Approved Withdrawals to Processing")
def process_withdrawals_action(modeladmin, request, queryset):
    success_count = 0
    failed_count = 0

    for item in queryset:
        try:
            process_withdrawal(item.id, admin_user=request.user)
            success_count += 1
        except (ValidationError, ValueError) as error:
            failed_count += 1
            modeladmin.message_user(
                request,
                f"Withdrawal #{item.id}: {_service_error_text(error)}",
                level=messages.WARNING,
            )

    if success_count:
        modeladmin.message_user(
            request,
            f"{success_count} withdrawal(s) moved to processing.",
            level=messages.SUCCESS,
        )
    if failed_count:
        modeladmin.message_user(
            request,
            f"{failed_count} withdrawal(s) could not be processed.",
            level=messages.WARNING,
        )


@admin.action(description="Mark Selected Withdrawals as Paid (requires transaction reference)")
def mark_withdrawals_paid_action(modeladmin, request, queryset):
    success_count = 0
    failed_count = 0

    for item in queryset:
        if not item.transaction_reference:
            failed_count += 1
            modeladmin.message_user(
                request,
                f"Withdrawal #{item.id}: enter the bank transaction reference on its detail page first.",
                level=messages.WARNING,
            )
            continue

        try:
            mark_withdrawal_paid(
                item.id,
                transaction_reference=item.transaction_reference,
                admin_user=request.user,
            )
            success_count += 1
        except (ValidationError, ValueError) as error:
            failed_count += 1
            modeladmin.message_user(
                request,
                f"Withdrawal #{item.id}: {_service_error_text(error)}",
                level=messages.WARNING,
            )

    if success_count:
        modeladmin.message_user(
            request,
            f"{success_count} withdrawal(s) marked paid.",
            level=messages.SUCCESS,
        )
    if failed_count:
        modeladmin.message_user(
            request,
            f"{failed_count} withdrawal(s) were not marked paid.",
            level=messages.WARNING,
        )


@admin.action(description="Reject Selected Pending Withdrawals")
def reject_withdrawals_action(modeladmin, request, queryset):
    success_count = 0
    failed_count = 0

    for item in queryset:
        try:
            reject_withdrawal(
                item.id,
                admin_user=request.user,
                admin_note=item.admin_note or "",
            )
            success_count += 1
        except (ValidationError, ValueError) as error:
            failed_count += 1
            modeladmin.message_user(
                request,
                f"Withdrawal #{item.id}: {_service_error_text(error)}",
                level=messages.WARNING,
            )

    if success_count:
        modeladmin.message_user(
            request,
            f"{success_count} withdrawal(s) rejected and balances refunded.",
            level=messages.SUCCESS,
        )
    if failed_count:
        modeladmin.message_user(
            request,
            f"{failed_count} withdrawal(s) could not be rejected.",
            level=messages.WARNING,
        )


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
        "reviewed_at",
        "processed_at",
        "paid_at",
    )

    list_filter = (
        "status",
        "requested_at",
        "reviewed_at",
        "processed_at",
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
        "reviewed_by",
        "reviewed_at",
        "processed_at",
        "paid_at",
    )

    actions = [
        approve_withdrawals_action,
        process_withdrawals_action,
        mark_withdrawals_paid_action,
        reject_withdrawals_action,
    ]

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    def get_queryset(self, request):
        return super().get_queryset(request).select_related(
            "captain",
            "bank_account",
            "reviewed_by",
        )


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
    readonly_fields = ("created_at",)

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
        except (ValidationError, ValueError) as error:
            failed_count += 1
            modeladmin.message_user(
                request,
                f"Adjustment #{adjustment.id}: {_service_error_text(error)}",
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
        except (ValidationError, ValueError) as error:
            failed_count += 1
            modeladmin.message_user(
                request,
                f"Adjustment #{adjustment.id}: {_service_error_text(error)}",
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

    def save_model(self, request, obj, form, change):
        if change and "status" in form.changed_data:
            obj.reviewed_by = request.user
            if obj.status in ("resolved", "closed") and not obj.resolved_at:
                obj.resolved_at = timezone.now()
            elif obj.status not in ("resolved", "closed"):
                obj.resolved_at = None

        super().save_model(request, obj, form, change)

    def get_queryset(self, request):
        return super().get_queryset(request).select_related(
            "captain",
            "withdrawal",
            "wallet_transaction",
            "reviewed_by",
        )
