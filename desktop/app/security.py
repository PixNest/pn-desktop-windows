import secrets
import keyring
import logging

logger = logging.getLogger(__name__)

SERVICE_NAME = "PixNest"
ACCOUNT_NAME = "MasterSecret"

def get_or_create_master_secret() -> str:
    """
    Retrieves the master secret from the the operating system credential store, or generates a new one if it doesn't exist.
    """
    try:
        secret = keyring.get_password(SERVICE_NAME, ACCOUNT_NAME)
        if secret:
            return secret
        
        # Generate a new 32-byte (256-bit) secret and encode as hex
        new_secret = secrets.token_hex(32)
        keyring.set_password(SERVICE_NAME, ACCOUNT_NAME, new_secret)
        logger.info("Generated and stored new master secret in operating system credential store")
        return new_secret
    except Exception as e:
        logger.error(f"Failed to access operating system credential store: {e}")
        # Fallback to a temporary secret if operating system credential store is unavailable (not ideal for persistence)
        return "temporary-fallback-secret-not-secure"

def reset_master_secret():
    """
    Removes the master secret from the operating system credential store. Use with caution!
    """
    try:
        keyring.delete_password(SERVICE_NAME, ACCOUNT_NAME)
    except keyring.errors.PasswordDeleteError:
        pass
