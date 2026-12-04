
from django.contrib import admin
from django.db import transaction

from .models import User, DeliveryAddress


@admin.register(User)
class UserAdmin(admin.ModelAdmin):

    list_display = (
        'id',
        'username',
        'email',
        'phone',
        'role',
        'captain_id',
        'vehicle_number',
        'city',
        'documents_submitted',
        'registration_paid',
        'is_approved',
    )

    list_filter = (
        'role',
        'city',
        'documents_submitted',
        'registration_paid',
        'is_approved',
    )

    search_fields = (
        'username',
        'email',
        'phone',
        'captain_id',
    )

    def save_model(self, request, obj, form, change):

        old_data = None

        if change and obj.pk:
            old_data = User.objects.filter(
                pk=obj.pk
            ).values(
                'is_approved',
                'role',
                'documents_submitted',
            ).first()

        super().save_model(request, obj, form, change)

        # Notify only existing Captain accounts
        if not old_data:
            return

        if obj.role != "captain":
            return

        if not obj.documents_submitted:
            return

        old_approval = old_data['is_approved']
        new_approval = obj.is_approved

        # No approval status change
        if old_approval == new_approval:
            return

        if new_approval is True:

            title = "KYC Approved"
            body = (
                "Congratulations! Your KYC documents "
                "have been approved. Welcome to Naripaka!"
            )
            notification_type = "kyc_approved"

        else:

            title = "KYC Rejected"
            body = (
                "Your KYC documents were rejected. "
                "Please contact support for further details."
            )
            notification_type = "kyc_rejected"

        captain_id = obj.pk

        def send_notification():

            try:
                from orders.notification_service import (
                    send_captain_notification
                )

                captain = User.objects.get(
                    pk=captain_id,
                    role="captain"
                )

                send_captain_notification(
                    captain=captain,
                    title=title,
                    body=body,
                    notification_type=notification_type,
                )

            except Exception as e:
                print(
                    f"Captain KYC notification error: {e}"
                )

        transaction.on_commit(send_notification)


@admin.register(DeliveryAddress)
class DeliveryAddressAdmin(admin.ModelAdmin):

    list_display = (
        'id',
        'user',
        'full_name',
        'phone',
        'city',
        'state',
        'pincode',
        'default',
    )

    search_fields = (
        'full_name',
        'phone',
        'city',
    )

    list_filter = (
        'city',
        'state',
        'default',
    )
