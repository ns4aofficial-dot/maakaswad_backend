
from decimal import Decimal
from django.db import transaction
from django.utils import timezone
from django.core.exceptions import ValidationError

from .models import (
    Order,
    CaptainWallet,
    CaptainBankAccount,
    CaptainWithdrawal,
    CaptainWalletTransaction,
)


# ==========================================================
# GET OR CREATE CAPTAIN WALLET
# ==========================================================

def get_or_create_wallet(captain):
    if captain.role != "captain":
        raise ValidationError("Only captains can have a wallet.")

    wallet, created = CaptainWallet.objects.get_or_create(
        captain=captain
    )

    return wallet


# ==========================================================
# CREDIT DELIVERY EARNING
# ==========================================================

@transaction.atomic
def credit_delivery_earning(order_id):

    order = Order.objects.select_for_update().get(
        id=order_id
    )

    if order.status != "delivered":
        raise ValidationError(
            "Only delivered orders can generate earnings."
        )

    if not order.assigned_captain:
        raise ValidationError(
            "This order has no assigned captain."
        )

    # OneToOne order relationship prevents duplicate credits.
    existing = CaptainWalletTransaction.objects.filter(
        order=order
    ).first()

    if existing:
        return existing

    captain = order.assigned_captain

    wallet, created = CaptainWallet.objects.get_or_create(
        captain=captain
    )

    amount = Decimal(order.delivery_fee)

    if amount <= Decimal("0.00"):
        raise ValidationError("Invalid delivery earning.")

    wallet = CaptainWallet.objects.select_for_update().get(
        pk=wallet.pk
    )

    wallet.lifetime_earnings += amount
    wallet.available_balance += amount

    wallet.save(update_fields=[
        "lifetime_earnings",
        "available_balance",
        "updated_at",
    ])

    earning = CaptainWalletTransaction.objects.create(
        captain=captain,
        transaction_type="earning",
        amount=amount,
        order=order,
        description=f"Delivery earning for Order #{order.id}",
    )

    return earning


# ==========================================================
# REQUEST WITHDRAWAL
# ==========================================================

@transaction.atomic
def request_withdrawal(captain, bank_account_id, amount):

    if captain.role != "captain":
        raise ValidationError("Only captains can withdraw.")

    try:
        amount = Decimal(str(amount))
    except Exception:
        raise ValidationError("Invalid withdrawal amount.")

    if not amount.is_finite() or amount <= Decimal("0.00"):
        raise ValidationError("Enter a valid withdrawal amount.")

    amount = amount.quantize(Decimal("0.01"))

    bank_account = CaptainBankAccount.objects.filter(
        id=bank_account_id,
        captain=captain,
        is_verified=True,
    ).first()

    if not bank_account:
        raise ValidationError(
            "A verified bank account is required."
        )

    wallet = CaptainWallet.objects.select_for_update().filter(
        captain=captain
    ).first()

    if not wallet:
        raise ValidationError(
            "Wallet is not initialized yet."
        )

    if amount > wallet.available_balance:
        raise ValidationError(
            "Insufficient available balance."
        )

    # Reserve the amount immediately.
    wallet.available_balance -= amount
    wallet.pending_balance += amount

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
# ADMIN APPROVE WITHDRAWAL
# ==========================================================

@transaction.atomic
def approve_withdrawal(withdrawal_id):

    withdrawal = CaptainWithdrawal.objects.select_for_update().get(
        id=withdrawal_id
    )

    if withdrawal.status != "pending":
        raise ValidationError(
            "Only pending withdrawals can be approved."
        )

    withdrawal.status = "approved"

    withdrawal.save(update_fields=[
        "status",
        "updated_at",
    ])

    return withdrawal


# ==========================================================
# ADMIN MARK WITHDRAWAL AS PROCESSING
# ==========================================================

@transaction.atomic
def process_withdrawal(withdrawal_id):

    withdrawal = CaptainWithdrawal.objects.select_for_update().get(
        id=withdrawal_id
    )

    if withdrawal.status != "approved":
        raise ValidationError(
            "Only approved withdrawals can be processed."
        )

    withdrawal.status = "processing"

    withdrawal.save(update_fields=[
        "status",
        "updated_at",
    ])

    return withdrawal


# ==========================================================
# ADMIN MARK WITHDRAWAL AS PAID
# ==========================================================

@transaction.atomic
def mark_withdrawal_paid(withdrawal_id, transaction_reference):

    withdrawal = CaptainWithdrawal.objects.select_for_update().get(
        id=withdrawal_id
    )

    if withdrawal.status not in ["approved", "processing"]:
        raise ValidationError(
            "Only approved or processing withdrawals can be paid."
        )

    if not transaction_reference or not transaction_reference.strip():
        raise ValidationError(
            "Bank transaction reference is required."
        )

    wallet = CaptainWallet.objects.select_for_update().get(
        captain=withdrawal.captain
    )

    amount = withdrawal.amount

    if wallet.pending_balance < amount:
        raise ValidationError(
            "Wallet pending balance is inconsistent."
        )

    wallet.pending_balance -= amount

    wallet.save(update_fields=[
        "pending_balance",
        "updated_at",
    ])

    withdrawal.status = "paid"
    withdrawal.transaction_reference = transaction_reference.strip()
    withdrawal.paid_at = timezone.now()

    withdrawal.save(update_fields=[
        "status",
        "transaction_reference",
        "paid_at",
        "updated_at",
    ])

    return withdrawal


# ==========================================================
# ADMIN REJECT WITHDRAWAL
# ==========================================================

@transaction.atomic
def reject_withdrawal(withdrawal_id, reason=""):

    withdrawal = CaptainWithdrawal.objects.select_for_update().get(
        id=withdrawal_id
    )

    if withdrawal.status != "pending":
        raise ValidationError(
            "Only pending withdrawals can be rejected."
        )

    wallet = CaptainWallet.objects.select_for_update().get(
        captain=withdrawal.captain
    )

    amount = withdrawal.amount

    if wallet.pending_balance < amount:
        raise ValidationError(
            "Wallet pending balance is inconsistent."
        )

    # Return reserved amount to available balance.
    wallet.pending_balance -= amount
    wallet.available_balance += amount

    wallet.save(update_fields=[
        "pending_balance",
        "available_balance",
        "updated_at",
    ])

    withdrawal.status = "rejected"
    withdrawal.admin_note = reason

    withdrawal.save(update_fields=[
        "status",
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
