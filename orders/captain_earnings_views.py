from decimal import Decimal
from datetime import datetime
from io import BytesIO
import calendar

from django.db import transaction
from django.db.models import Sum, Q
from django.utils import timezone
from django.http import HttpResponse
from django.shortcuts import get_object_or_404

from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import permissions, status

from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas

from .models import (
    Order,
    CaptainWalletTransaction,
    CaptainWithdrawal,
    CaptainIncentiveCampaign,
    CaptainIncentiveReward,
    CaptainEarningsAdjustment,
    CaptainPaymentDispute,
)


def captain_only(request):
    return request.user.is_authenticated and request.user.role == "captain"


# ==========================================================
# CAPTAIN INCENTIVES & REWARDS
# GET /api/orders/captain/incentives/
# ==========================================================

class CaptainIncentivesView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        if not captain_only(request):
            return Response(
                {"detail": "Only captains allowed."},
                status=status.HTTP_403_FORBIDDEN
            )

        current_time = timezone.now()

        campaigns = CaptainIncentiveCampaign.objects.filter(
            is_active=True,
            start_at__lte=current_time,
            end_at__gte=current_time
        ).order_by("end_at")

        result = []

        for campaign in campaigns:
            completed_orders = Order.objects.filter(
                assigned_captain=request.user,
                status="delivered",
                delivered_at__isnull=False,
                delivered_at__gte=campaign.start_at,
                delivered_at__lte=campaign.end_at
            ).count()

            qualified = completed_orders >= campaign.target_orders
            reward = None

            if qualified:
                # Idempotent: repeated GET requests must not create
                # duplicate reward records for the same campaign.
                with transaction.atomic():
                    reward, _ = CaptainIncentiveReward.objects.get_or_create(
                        captain=request.user,
                        campaign=campaign,
                        defaults={
                            "completed_orders": completed_orders,
                            "bonus_amount": campaign.bonus_amount,
                            "status": "qualified",
                            "qualified_at": current_time,
                        }
                    )

            result.append({
                "campaign_id": campaign.id,
                "title": campaign.title,
                "description": campaign.description,
                "period_type": campaign.period_type,
                "target_orders": campaign.target_orders,
                "completed_orders": completed_orders,
                "bonus_amount": str(campaign.bonus_amount),
                "remaining_orders": max(
                    campaign.target_orders - completed_orders, 0
                ),
                "is_qualified": qualified,
                "reward_status": reward.status if reward else "in_progress",
                "start_at": campaign.start_at,
                "end_at": campaign.end_at,
            })

        return Response(result)


# ==========================================================
# CAPTAIN ADJUSTMENT HISTORY
# GET /api/orders/captain/adjustments/
# ==========================================================

class CaptainAdjustmentHistoryView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        if not captain_only(request):
            return Response(
                {"detail": "Only captains allowed."},
                status=status.HTTP_403_FORBIDDEN
            )

        adjustments = CaptainEarningsAdjustment.objects.filter(
            captain=request.user
        ).order_by("-created_at")

        data = []

        for item in adjustments:
            data.append({
                "id": item.id,
                "adjustment_type": item.adjustment_type,
                "amount": str(item.amount),
                "reason": item.reason,
                "status": item.status,
                "admin_note": item.admin_note,
                "created_at": item.created_at,
                "reviewed_at": item.reviewed_at,
            })

        return Response(data)


# ==========================================================
# CAPTAIN PAYMENT DISPUTES
# GET /api/orders/captain/disputes/
# POST /api/orders/captain/disputes/
# ==========================================================

class CaptainPaymentDisputeView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        if not captain_only(request):
            return Response(
                {"detail": "Only captains allowed."},
                status=status.HTTP_403_FORBIDDEN
            )

        disputes = CaptainPaymentDispute.objects.filter(
            captain=request.user
        ).order_by("-created_at")

        data = []

        for item in disputes:
            data.append({
                "id": item.id,
                "subject": item.subject,
                "description": item.description,
                "status": item.status,
                "admin_response": item.admin_response,
                "withdrawal_id": item.withdrawal_id,
                "wallet_transaction_id": item.wallet_transaction_id,
                "created_at": item.created_at,
                "updated_at": item.updated_at,
                "resolved_at": item.resolved_at,
            })

        return Response(data)

    def post(self, request):
        if not captain_only(request):
            return Response(
                {"detail": "Only captains allowed."},
                status=status.HTTP_403_FORBIDDEN
            )

        subject = str(request.data.get("subject", "")).strip()
        description = str(request.data.get("description", "")).strip()

        if not subject or not description:
            return Response(
                {"detail": "Subject and description are required."},
                status=status.HTTP_400_BAD_REQUEST
            )

        if len(subject) > 200:
            return Response(
                {"detail": "Subject must be within 200 characters."},
                status=status.HTTP_400_BAD_REQUEST
            )

        withdrawal_id = request.data.get("withdrawal_id")
        transaction_id = request.data.get("wallet_transaction_id")

        if withdrawal_id and transaction_id:
            return Response(
                {
                    "detail": (
                        "Submit either withdrawal_id or "
                        "wallet_transaction_id, not both."
                    )
                },
                status=status.HTTP_400_BAD_REQUEST
            )

        withdrawal = None
        wallet_transaction = None

        if withdrawal_id:
            withdrawal = get_object_or_404(
                CaptainWithdrawal,
                id=withdrawal_id,
                captain=request.user
            )

        if transaction_id:
            wallet_transaction = get_object_or_404(
                CaptainWalletTransaction,
                id=transaction_id,
                captain=request.user
            )

        dispute = CaptainPaymentDispute.objects.create(
            captain=request.user,
            withdrawal=withdrawal,
            wallet_transaction=wallet_transaction,
            subject=subject,
            description=description,
            status="open",
        )

        return Response({
            "detail": "Payment dispute submitted successfully.",
            "dispute_id": dispute.id,
            "status": dispute.status,
        }, status=status.HTTP_201_CREATED)


# ==========================================================
# MONTHLY EARNINGS PDF STATEMENT
# GET /api/orders/captain/earnings-statement/?year=2026&month=12
# ==========================================================

class CaptainMonthlyEarningsStatementView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        if not captain_only(request):
            return Response(
                {"detail": "Only captains allowed."},
                status=status.HTTP_403_FORBIDDEN
            )

        try:
            year = int(request.query_params.get("year"))
            month = int(request.query_params.get("month"))

            if year < 2000 or year > timezone.now().year + 1:
                raise ValueError

            if month < 1 or month > 12:
                raise ValueError

        except (TypeError, ValueError):
            return Response(
                {"detail": "Provide a valid year and month."},
                status=status.HTTP_400_BAD_REQUEST
            )

        # Use a half-open month range [start, next_month) to avoid
        # excluding transactions with fractional seconds at month-end.
        start_naive = datetime(year, month, 1)
        if month == 12:
            next_month_naive = datetime(year + 1, 1, 1)
        else:
            next_month_naive = datetime(year, month + 1, 1)

        if timezone.is_aware(timezone.now()):
            start_date = timezone.make_aware(
                start_naive, timezone.get_current_timezone()
            )
            end_exclusive = timezone.make_aware(
                next_month_naive, timezone.get_current_timezone()
            )
        else:
            start_date = start_naive
            end_exclusive = next_month_naive

        transactions = CaptainWalletTransaction.objects.filter(
            captain=request.user,
            created_at__gte=start_date,
            created_at__lt=end_exclusive
        )

        totals = transactions.aggregate(
            earnings=Sum(
                "amount",
                filter=Q(transaction_type="earning")
            ),
            bonuses=Sum(
                "amount",
                filter=Q(transaction_type="bonus")
            ),
            deductions=Sum(
                "amount",
                filter=Q(transaction_type="deduction")
            ),
            adjustments=Sum(
                "amount",
                filter=Q(transaction_type="adjustment")
            ),
            withdrawals=Sum(
                "amount",
                filter=Q(transaction_type="withdrawal")
            ),
            refunds=Sum(
                "amount",
                filter=Q(transaction_type="refund")
            ),
        )

        def money(value):
            return value if value is not None else Decimal("0.00")

        earnings = money(totals["earnings"])
        bonuses = money(totals["bonuses"])
        deductions = money(totals["deductions"])
        adjustments = money(totals["adjustments"])
        withdrawals = money(totals["withdrawals"])
        refunds = money(totals["refunds"])

        # Withdrawal ledger amounts are positive, but represent
        # money removed from available earnings.
        net_total = (
            earnings
            + bonuses
            + deductions
            + adjustments
            - withdrawals
            + refunds
        )

        buffer = BytesIO()
        pdf = canvas.Canvas(buffer, pagesize=A4)

        width, height = A4
        y = height - 60

        pdf.setTitle(
            f"Naripaka Earnings Statement {year}-{month:02d}"
        )

        pdf.setFont("Helvetica-Bold", 20)
        pdf.drawString(50, y, "NARIPAKA")
        y -= 28

        pdf.setFont("Helvetica-Bold", 14)
        pdf.drawString(50, y, "Captain Monthly Earnings Statement")
        y -= 30

        pdf.setFont("Helvetica", 10)
        pdf.drawString(
            50, y,
            f"Captain: {request.user.get_full_name() or request.user.username}"
        )
        y -= 18

        pdf.drawString(
            50, y,
            f"Period: {calendar.month_name[month]} {year}"
        )
        y -= 35

        pdf.setFont("Helvetica-Bold", 12)
        pdf.drawString(50, y, "Transaction Summary")
        y -= 25

        pdf.setFont("Helvetica", 11)

        rows = [
            ("Delivery Earnings", earnings),
            ("Bonuses", bonuses),
            ("Deductions", deductions),
            ("Adjustments", adjustments),
            ("Withdrawals", -withdrawals),
            ("Withdrawal Refunds", refunds),
            ("Net Transaction Total", net_total),
        ]

        for label, amount in rows:
            pdf.drawString(60, y, label)
            pdf.drawRightString(
                width - 60,
                y,
                f"INR {amount:.2f}"
            )
            y -= 23

        y -= 20

        pdf.setFont("Helvetica-Bold", 11)
        pdf.drawString(50, y, "Transaction Details")
        y -= 22

        pdf.setFont("Helvetica", 9)

        for item in transactions.order_by("created_at"):
            if y < 70:
                pdf.showPage()
                y = height - 60
                pdf.setFont("Helvetica", 9)

            description = item.description or item.transaction_type

            pdf.drawString(
                50, y,
                f"{timezone.localtime(item.created_at).strftime('%d-%m-%Y')} | "
                f"{item.transaction_type}"
            )

            pdf.drawRightString(
                width - 50,
                y,
                f"INR {item.amount:.2f}"
            )

            y -= 16

            pdf.drawString(
                65, y,
                description[:90]
            )
            y -= 20

        pdf.save()
        buffer.seek(0)

        response = HttpResponse(
            buffer.getvalue(),
            content_type="application/pdf"
        )

        response["Content-Disposition"] = (
            f'attachment; filename="naripaka_earnings_{year}_{month:02d}.pdf"'
        )

        return response
