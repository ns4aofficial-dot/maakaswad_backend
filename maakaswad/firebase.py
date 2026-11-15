
import os
import logging

import firebase_admin
from firebase_admin import credentials
from django.conf import settings

logger = logging.getLogger(__name__)


def initialize_firebase():

    if firebase_admin._apps:
        return firebase_admin.get_app()

    service_account_path = settings.FIREBASE_SERVICE_ACCOUNT_PATH

    if not os.path.isfile(service_account_path):
        raise FileNotFoundError(
            "Firebase service account file was not found."
        )

    credential = credentials.Certificate(service_account_path)

    app = firebase_admin.initialize_app(credential)

    logger.info("Firebase Admin SDK initialized successfully.")

    return app
