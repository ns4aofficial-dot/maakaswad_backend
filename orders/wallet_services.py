
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import F
from django.utils import timezone

from .models import (
    Order,
    CaptainWallet,
    CaptainBankAccount,
    CaptainWithdrawal,
    CaptainWalletTransaction,
)


# ==========================================================
# CONSTANTS
# ==========================================================

ZERO = Decimal("0.00")
CENT = Decimal("0.01")
MINIMUM_WITHDRAWAL = Decimal("100.00")


# ==========================================================
# HELPERS
# ==========================================================

def money(value):
    """
    Convert a value into a valid two-decimal monetary amount.
    """
    try:
        amount = Decimal(str(value)).quantize(
            CENT,
            rounding=ROUND_HALF_UP
        )
    except (InvalidOperation, TypeError, ValueError):
        raise ValidationError("Enter a valid monetary amount.")

    if not amount.is_finite():
        raise ValidationError("Enter a valid monetary amount.")

    return amount


def get_or_create_wallet(captain):
    """
    Get captain wallet or create it if it does not exist.
    """
    if not captain or getattr(captain, "role", None) != "captain":
        raise ValidationError("A valid captain account is required.")

    wallet, _ = CaptainWallet.objects.get_or_create(
        captain=captain
    )

    return wallet


# ==========================================================
# CREDIT DELIVERY EARNING
# ==========================================================

@transaction.atomic
def credit_delivery_earning(order_id):
    """
    Credit delivery fee to captain wallet exactly once.

    Conditions:
    - Order must be delivered.
    - Order must have an assigned captain.
    - Duplicate order credit is prevented by OneToOne relation.
    """

    try:
        order = (
            Order.objects
            .select_for_update(of=("self",))
            .select_related("assigned_captain")
            .get(id=order_id)
        )
    except Order.DoesNotExist:
        raise ValidationError("Order does not exist.")

    if order.status != "delivered":
        raise ValidationError("Only delivered orders can earn delivery fees.")

    if not order.assigned_captain:
        raise ValidationError("No captain is assigned to this order.")

    existing_transaction = CaptainWalletTransaction.objects.filter(
        order=order,
        transaction_type="earning"
    ).first()

    if existing_transaction:
        return existing_transaction

    amount = money(order.delivery_fee)

    if amount <= ZERO:
        raise ValidationError("Delivery fee must be greater than zero.")

    captain = order.assigned_captain

    wallet, _ = CaptainWallet.objects.get_or_create(
        captain=captain
    )

    wallet = CaptainWallet.objects.select_for_update().get(
        id=wallet.id
    )

    wallet.lifetime_earnings = (
        money(wallet.lifetime_earnings) + amount
    )

    wallet.available_balance = (
        money(wallet.available_balance) + amount
    )

    wallet.save(update_fields=[
        "lifetime_earnings",
        "available_balance",
        "updated_at",
    ])

    wallet_transaction = CaptainWalletTransaction.objects.create(
        captain=captain,
        transaction_type="earning",
        amount=amount,
        order=order,
        description=f"Delivery earning for Order #{order.id}",
    )

    return wallet_transaction


# ==========================================================
# REQUEST WITHDRAWAL
# ==========================================================

@transaction.atomic
def request_withdrawal(captain, bank_account_id, amount):
    """
    Create a withdrawal request.

    Available balance is reserved immediately:
    available_balance decreases.
    pending_balance increases.
    """

    if not captain or getattr(captain, "role", None) != "captain":
        raise ValidationError("Only captains can request withdrawals.")

    amount = money(amount)

    if amount <= ZERO:
        raise ValidationError("Withdrawal amount must be greater than zero.")

    if amount < MINIMUM_WITHDRAWAL:
        raise ValidationError("Minimum withdrawal amount is ₹100.")

    try:
        bank_account = (
            CaptainBankAccount.objects
            .select_for_update()
            .get(
                id=bank_account_id,
                captain=captain
            )
        )
    except CaptainBankAccount.DoesNotExist:
        raise ValidationError(
            "Select a valid bank account belonging to you."
        )

    if not bank_account.is_verified:
        raise ValidationError(
            "Your bank account must be verified before withdrawal."
        )

    wallet, _ = CaptainWallet.objects.get_or_create(
        captain=captain
    )

    wallet = CaptainWallet.objects.select_for_update().get(
        id=wallet.id
    )

    available = money(wallet.available_balance)

    if available < amount:
        raise ValidationError("Insufficient wallet balance.")

    wallet.available_balance = available - amount

    wallet.pending_balance = (
        money(wallet.pending_balance) + amount
    )

    wallet.save(update_fields=[
        "available_balance",
        "pending_balance",
        "updated_at",
    ])

    withdrawal = CaptainWithdrawal.objects.create(
        captain=captain,
        bank_account=bank_account,
        amount=amount,
        status="pending",
    )

    CaptainWalletTransaction.objects.create(
        captain=captain,
        transaction_type="withdrawal",
        amount=amount,
        withdrawal=withdrawal,
        description=f"Withdrawal request #{withdrawal.id}",
    )

    return withdrawal


# ==========================================================
# APPROVE WITHDRAWAL
# ==========================================================

@transaction.atomic
def approve_withdrawal(withdrawal_id, admin_user=None):
    """
    Admin approves a pending withdrawal.
    """

    try:
        withdrawal = (
            CaptainWithdrawal.objects
            .select_for_update()
            .get(id=withdrawal_id)
        )
    except CaptainWithdrawal.DoesNotExist:
        raise ValidationError("Withdrawal request does not exist.")

    if withdrawal.status != "pending":
        raise ValidationError(
            "Only pending withdrawals can be approved."
        )

    withdrawal.status = "approved"
    withdrawal.reviewed_by = admin_user
    withdrawal.reviewed_at = timezone.now()

    withdrawal.save(update_fields=[
        "status",
        "reviewed_by",
        "reviewed_at",
        "updated_at",
    ])

    return withdrawal


# ==========================================================
# PROCESS WITHDRAWAL
# ==========================================================

@transaction.atomic
def process_withdrawal(withdrawal_id, admin_user=None):
    """
    Move an approved withdrawal into processing.
    """

    try:
        withdrawal = (
            CaptainWithdrawal.objects
            .select_for_update()
            .get(id=withdrawal_id)
        )
    except CaptainWithdrawal.DoesNotExist:
        raise ValidationError("Withdrawal request does not exist.")

    if withdrawal.status != "approved":
        raise ValidationError(
            "Only approved withdrawals can be processed."
        )

    withdrawal.status = "processing"
    withdrawal.reviewed_by = admin_user or withdrawal.reviewed_by
    withdrawal.processed_at = timezone.now()

    withdrawal.save(update_fields=[
        "status",
        "reviewed_by",
        "processed_at",
        "updated_at",
    ])

    return withdrawal


# ==========================================================
# MARK WITHDRAWAL AS PAID
# ==========================================================

@transaction.atomic
def mark_withdrawal_paid(
    withdrawal_id,
    transaction_reference,
    admin_user=None
):
    """
    Mark an approved or processing withdrawal as paid.

    The withdrawal amount was already deducted from available
    balance when the request was created.

    Therefore, this function only reduces pending balance.
    It does not create another withdrawal debit.
    """

    try:
        withdrawal = (
            CaptainWithdrawal.objects
            .select_for_update()
            .get(id=withdrawal_id)
        )
    except CaptainWithdrawal.DoesNotExist:
        raise ValidationError("Withdrawal request does not exist.")

    if withdrawal.status not in ["approved", "processing"]:
        raise ValidationError(
            "Only approved or processing withdrawals can be marked paid."
        )

    reference = str(transaction_reference or "").strip()

    if not reference:
        raise ValidationError(
            "Transaction reference is required to mark payment as paid."
        )

    wallet = CaptainWallet.objects.select_for_update().filter(
        captain=withdrawal.captain
    ).first()

    if not wallet:
        raise ValidationError("Captain wallet does not exist.")

    amount = money(withdrawal.amount)
    pending = money(wallet.pending_balance)

    if pending < amount:
        raise ValidationError(
            "Pending wallet balance is insufficient for this payment."
        )

    wallet.pending_balance = pending - amount

    wallet.save(update_fields=[
        "pending_balance",
        "updated_at",
    ])

    withdrawal.status = "paid"
    withdrawal.transaction_reference = reference
    withdrawal.reviewed_by = admin_user or withdrawal.reviewed_by
    withdrawal.paid_at = timezone.now()

    if not withdrawal.processed_at:
        withdrawal.processed_at = timezone.now()

    withdrawal.save(update_fields=[
        "status",
        "transaction_reference",
        "reviewed_by",
        "paid_at",
        "processed_at",
        "updated_at",
    ])

    return withdrawal


# ==========================================================
# REJECT WITHDRAWAL
# ==========================================================

@transaction.atomic
def reject_withdrawal(
    withdrawal_id,
    admin_user=None,
    admin_note=""
):
    """
    Reject a pending withdrawal and refund reserved balance.

    Available balance increases.
    Pending balance decreases.
    A refund ledger transaction is created.
    """

    try:
        withdrawal = (
            CaptainWithdrawal.objects
            .select_for_update()
            .get(id=withdrawal_id)
        )
    except CaptainWithdrawal.DoesNotExist:
        raise ValidationError("Withdrawal request does not exist.")

    if withdrawal.status != "pending":
        raise ValidationError(
            "Only pending withdrawals can be rejected."
        )

    wallet = CaptainWallet.objects.select_for_update().filter(
        captain=withdrawal.captain
    ).first()

    if not wallet:
        raise ValidationError("Captain wallet does not exist.")

    amount = money(withdrawal.amount)
    pending = money(wallet.pending_balance)

    if pending < amount:
        raise ValidationError(
            "Pending wallet balance is insufficient for refund."
        )

    wallet.pending_balance = pending - amount

    wallet.available_balance = (
        money(wallet.available_balance) + amount
    )

    wallet.save(update_fields=[
        "pending_balance",
        "available_balance",
        "updated_at",
    ])

    withdrawal.status = "rejected"
    withdrawal.reviewed_by = admin_user
    withdrawal.reviewed_at = timezone.now()
    withdrawal.admin_note = admin_note or ""

    withdrawal.save(update_fields=[
        "status",
        "reviewed_by",
        "reviewed_at",
        "admin_note",
        "updated_at",
    ])

    CaptainWalletTransaction.objects.create(
        captain=withdrawal.captain,
        transaction_type="refund",
        amount=amount,
        withdrawal=withdrawal,
        description=f"Refund for rejected withdrawal #{withdrawal.id}",
    )

    return withdrawal
