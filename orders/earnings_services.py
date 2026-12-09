
from decimal import Decimal

from django.db import transaction
from django.utils import timezone

from .models import (
    CaptainWallet,
    CaptainWalletTransaction,
    CaptainEarningsAdjustment,
    CaptainIncentiveReward,
)
from .notification_service import send_captain_notification


def get_or_create_captain_wallet(captain):
    wallet, _ = CaptainWallet.objects.get_or_create(captain=captain)
    return wallet


@transaction.atomic
def approve_earnings_adjustment(adjustment_id, admin_user):
    """
    Approve a pending adjustment and create its wallet ledger entry.
    Positive amounts add money; negative amounts deduct money.
    """

    adjustment = (
        CaptainEarningsAdjustment.objects
        .select_for_update()
        .select_related("captain")
        .get(id=adjustment_id)
    )

    if adjustment.status != "pending":
        raise ValueError("This adjustment has already been reviewed.")

    amount = Decimal(str(adjustment.amount))

    if amount == Decimal("0"):
        raise ValueError("Adjustment amount cannot be zero.")

    wallet, _ = CaptainWallet.objects.get_or_create(
        captain=adjustment.captain
    )
    wallet = CaptainWallet.objects.select_for_update().get(
        id=wallet.id
    )

    if amount < 0 and wallet.available_balance < abs(amount):
        raise ValueError(
            "Insufficient available balance for this deduction."
        )

    wallet.available_balance += amount

    if amount > 0:
        wallet.lifetime_earnings += amount

    wallet.save(update_fields=[
        "available_balance",
        "lifetime_earnings",
        "updated_at",
    ])

    if adjustment.adjustment_type == "bonus":
        transaction_type = "bonus"
    elif adjustment.adjustment_type == "deduction":
        transaction_type = "deduction"
    else:
        transaction_type = "adjustment"

    wallet_transaction = CaptainWalletTransaction.objects.create(
        captain=adjustment.captain,
        transaction_type=transaction_type,
        amount=amount,
        description=(
            f"{adjustment.adjustment_type.title()}: "
            f"{adjustment.reason[:180]}"
        ),
    )

    adjustment.status = "approved"
    adjustment.reviewed_by = admin_user
    adjustment.reviewed_at = timezone.now()
    adjustment.wallet_transaction = wallet_transaction
    adjustment.save(update_fields=[
        "status",
        "reviewed_by",
        "reviewed_at",
        "wallet_transaction",
    ])

    captain_id = adjustment.captain_id
    amount_text = str(abs(amount))
    adjustment_type = adjustment.adjustment_type

    transaction.on_commit(
        lambda: send_captain_notification(
            captain=adjustment.captain,
            title="Earnings Updated",
            body=(
                f"₹{amount_text} "
                f"{'added to' if amount > 0 else 'deducted from'} "
                "your wallet."
            ),
            notification_type="earnings_adjustment",
            extra_data={
                "amount": amount_text,
                "adjustment_type": adjustment_type,
            },
        )
    )

    return adjustment


@transaction.atomic
def reject_earnings_adjustment(adjustment_id, admin_user, admin_note=""):
    adjustment = (
        CaptainEarningsAdjustment.objects
        .select_for_update()
        .select_related("captain")
        .get(id=adjustment_id)
    )

    if adjustment.status != "pending":
        raise ValueError("This adjustment has already been reviewed.")

    adjustment.status = "rejected"
    adjustment.reviewed_by = admin_user
    adjustment.reviewed_at = timezone.now()
    adjustment.admin_note = admin_note
    adjustment.save(update_fields=[
        "status",
        "reviewed_by",
        "reviewed_at",
        "admin_note",
    ])

    transaction.on_commit(
        lambda: send_captain_notification(
            captain=adjustment.captain,
            title="Earnings Adjustment Update",
            body="Your earnings adjustment request was not approved.",
            notification_type="earnings_adjustment_rejected",
        )
    )

    return adjustment


@transaction.atomic
def credit_incentive_reward(reward_id):
    """
    Credit a qualified incentive reward exactly once.
    """

    reward = (
        CaptainIncentiveReward.objects
        .select_for_update()
        .select_related("captain", "campaign")
        .get(id=reward_id)
    )

    if reward.status == "credited":
        raise ValueError("This incentive reward is already credited.")

    if reward.status != "qualified":
        raise ValueError("Only qualified rewards can be credited.")

    amount = Decimal(str(reward.bonus_amount))

    if amount <= Decimal("0"):
        raise ValueError("Reward amount must be greater than zero.")

    wallet, _ = CaptainWallet.objects.get_or_create(
        captain=reward.captain
    )
    wallet = CaptainWallet.objects.select_for_update().get(
        id=wallet.id
    )

    wallet.available_balance += amount
    wallet.lifetime_earnings += amount
    wallet.save(update_fields=[
        "available_balance",
        "lifetime_earnings",
        "updated_at",
    ])

    wallet_transaction = CaptainWalletTransaction.objects.create(
        captain=reward.captain,
        transaction_type="bonus",
        amount=amount,
        description=f"Incentive reward: {reward.campaign.title}",
    )

    reward.status = "credited"
    reward.wallet_transaction = wallet_transaction
    reward.credited_at = timezone.now()
    reward.save(update_fields=[
        "status",
        "wallet_transaction",
        "credited_at",
    ])

    transaction.on_commit(
        lambda: send_captain_notification(
            captain=reward.captain,
            title="Incentive Reward Credited",
            body=(
                f"Congratulations! ₹{amount} incentive bonus "
                "has been added to your wallet."
            ),
            notification_type="incentive_credited",
            extra_data={"amount": str(amount)},
        )
    )

    return reward
