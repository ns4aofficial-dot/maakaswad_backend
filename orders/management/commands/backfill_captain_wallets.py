
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from orders.models import Order, CaptainWalletTransaction
from orders.wallet_services import credit_delivery_earning


class Command(BaseCommand):
    help = "Backfill captain wallets from delivered orders."

    def add_arguments(self, parser):
        parser.add_argument(
            "--execute",
            action="store_true",
            help="Actually credit earnings. Without this flag, only preview.",
        )

    def handle(self, *args, **options):
        execute = options["execute"]

        orders = Order.objects.filter(
            status="delivered",
            assigned_captain__isnull=False,
            assigned_captain__role="captain",
        ).order_by("id")

        total_orders = orders.count()

        already_credited = CaptainWalletTransaction.objects.filter(
            order__in=orders,
            transaction_type="earning",
        ).count()

        pending_orders = total_orders - already_credited

        self.stdout.write(
            self.style.SUCCESS(f"Delivered orders found: {total_orders}")
        )
        self.stdout.write(f"Already credited: {already_credited}")
        self.stdout.write(f"Pending backfill: {pending_orders}")

        if not execute:
            self.stdout.write(
                self.style.WARNING(
                    "DRY RUN ONLY. No wallet balances were changed."
                )
            )
            self.stdout.write(
                "If the counts look correct, run again with --execute."
            )
            return

        credited = 0
        failed = 0

        for order in orders.iterator():
            try:
                with transaction.atomic():
                    credit_delivery_earning(order.id)
                credited += 1
            except Exception as error:
                failed += 1
                self.stderr.write(
                    self.style.ERROR(
                        f"Order {order.id} failed: {error}"
                    )
                )

        self.stdout.write(
            self.style.SUCCESS(f"Processed orders: {credited}")
        )
        self.stdout.write(
            self.style.WARNING(f"Failed orders: {failed}")
        )
