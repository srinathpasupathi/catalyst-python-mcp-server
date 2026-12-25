"""Entry point. AppSail tells the app which port to listen on."""
import logging
import os

import uvicorn

from app import create_app

if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    uvicorn.run(
        create_app(),
        host="0.0.0.0",
        port=int(os.getenv("X_ZOHO_CATALYST_LISTEN_PORT", "9000")),
        access_log=False,
    )
