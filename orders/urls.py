
from django.urls import path

from .views import (
    # Customer
    PlaceOrderView,
    UserOrderListView,
    UserOrderDetailView,
    CancelOrderView,

    # Delivery Address
    CreateDeliveryAddressView,
    ListDeliveryAddressesView,
    DeliveryAddressDetailView,

    # Tracking
    TrackOrderView,
    UpdateDriverLocationView,

    # Chef
    ChefOrderListView,
    ChefAcceptOrderView,
    ChefUpdateStatusView,
    ChefEarningsView,
    ChefLocationUpdateView,

    # Captain
    CaptainOrderListView,
    CaptainUpdateStatusView,
    CaptainAvailableOrdersView,
    CaptainAcceptOrderView,
    CaptainRejectOrderView,
    AssignCaptainView,
    CaptainEarningsView,
    CaptainEarningsChartView,
    CaptainDashboardView,

    # Captain Notifications
    CaptainNotificationListView,
    CaptainNotificationUnreadCountView,
    CaptainNotificationMarkReadView,
    CaptainNotificationReadAllView,
    CaptainNotificationClearView,

    # Captain Wallet
    CaptainWalletSummaryView,
    CaptainBankAccountListCreateView,
    CaptainBankAccountDeleteView,
    CaptainWithdrawalRequestView,
    CaptainWithdrawalHistoryView,
    CaptainWalletTransactionHistoryView,
)

from .captain_earnings_views import (
    CaptainIncentivesView,
    CaptainAdjustmentHistoryView,
    CaptainPaymentDisputeView,
    CaptainMonthlyEarningsStatementView,
)


urlpatterns = [
    # CUSTOMER ORDER APIs
    path('place/', PlaceOrderView.as_view(), name='place-order'),
    path('my-orders/', UserOrderListView.as_view(), name='user-orders'),
    path('my-orders/<int:pk>/', UserOrderDetailView.as_view(), name='order-detail'),
    path('cancel/<int:order_id>/', CancelOrderView.as_view(), name='cancel-order'),

    # DELIVERY ADDRESS APIs
    path('address/create/', CreateDeliveryAddressView.as_view(), name='create-address'),
    path('address/', ListDeliveryAddressesView.as_view(), name='list-addresses'),
    path('address/<int:pk>/', DeliveryAddressDetailView.as_view(), name='address-detail'),

    # TRACKING APIs
    path('track/<int:order_id>/', TrackOrderView.as_view(), name='track-order'),
    path('track/update-location/<int:order_id>/', UpdateDriverLocationView.as_view(), name='update-driver-location'),

    # CHEF APIs
    path('chef/orders/', ChefOrderListView.as_view(), name='chef-orders'),
    path('chef/accept/<int:order_id>/', ChefAcceptOrderView.as_view(), name='chef-accept-order'),
    path('chef/update-status/<int:order_id>/', ChefUpdateStatusView.as_view(), name='chef-update-status'),
    path('chef/location/', ChefLocationUpdateView.as_view(), name='chef-location-update'),
    path('chef/earnings/', ChefEarningsView.as_view(), name='chef-earnings'),

    # CAPTAIN APIs
    path('captain/orders/', CaptainOrderListView.as_view(), name='captain-orders'),
    path('captain/available-orders/', CaptainAvailableOrdersView.as_view(), name='captain-available-orders'),
    path('captain/accept/<int:order_id>/', CaptainAcceptOrderView.as_view(), name='captain-accept-order'),
    path('captain/reject/<int:order_id>/', CaptainRejectOrderView.as_view(), name='captain-reject-order'),
    path('captain/update-status/<int:order_id>/', CaptainUpdateStatusView.as_view(), name='captain-update-status'),
    path('assign-captain/<int:order_id>/', AssignCaptainView.as_view(), name='assign-captain'),
    path('captain/earnings/', CaptainEarningsView.as_view(), name='captain-earnings'),
    path('captain/earnings-chart/', CaptainEarningsChartView.as_view(), name='captain-earnings-chart'),
    path('captain/dashboard/', CaptainDashboardView.as_view(), name='captain-dashboard'),

    # CAPTAIN NOTIFICATION APIs
    path('captain/notifications/', CaptainNotificationListView.as_view(), name='captain-notifications'),
    path('captain/notifications/unread-count/', CaptainNotificationUnreadCountView.as_view(), name='captain-notification-unread-count'),
    path('captain/notifications/<int:notification_id>/read/', CaptainNotificationMarkReadView.as_view(), name='captain-notification-mark-read'),
    path('captain/notifications/read-all/', CaptainNotificationReadAllView.as_view(), name='captain-notifications-read-all'),
    path('captain/notifications/clear/', CaptainNotificationClearView.as_view(), name='captain-notifications-clear'),

    # CAPTAIN WALLET APIs
    path('captain/wallet/', CaptainWalletSummaryView.as_view(), name='captain-wallet'),
    path('captain/bank-accounts/', CaptainBankAccountListCreateView.as_view(), name='captain-bank-accounts'),
    path('captain/bank-accounts/<int:account_id>/', CaptainBankAccountDeleteView.as_view(), name='captain-bank-account-delete'),
    path('captain/withdraw/', CaptainWithdrawalRequestView.as_view(), name='captain-withdraw'),
    path('captain/withdrawals/', CaptainWithdrawalHistoryView.as_view(), name='captain-withdrawal-history'),
    path('captain/transactions/', CaptainWalletTransactionHistoryView.as_view(), name='captain-wallet-transactions'),

    # CAPTAIN INCENTIVES & REWARDS
    path('captain/incentives/', CaptainIncentivesView.as_view(), name='captain-incentives'),

    # CAPTAIN DEDUCTIONS & ADJUSTMENTS
    path('captain/adjustments/', CaptainAdjustmentHistoryView.as_view(), name='captain-adjustment-history'),

    # CAPTAIN PAYMENT SUPPORT / DISPUTES
    path('captain/disputes/', CaptainPaymentDisputeView.as_view(), name='captain-payment-disputes'),

    # CAPTAIN MONTHLY PDF STATEMENT
    path('captain/earnings-statement/', CaptainMonthlyEarningsStatementView.as_view(), name='captain-earnings-statement'),
]
