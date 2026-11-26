import os
from typing import BinaryIO

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC


class FileEncryptor:
    """
    Handles AES-256-GCM encryption and decryption for files.
    Each file gets a unique 12-byte nonce (IV).
    """

    NONCE_SIZE = 12  # Standard for GCM

    def __init__(self, key: bytes):
        if len(key) != 32:
            raise ValueError("Key must be 32 bytes (256 bits)")
        self.aesgcm = AESGCM(key)

    @classmethod
    def derive_key(cls, master_secret: str, salt: bytes) -> bytes:
        """
        Derives a 256-bit key from a master secret and salt using PBKDF2.
        """
        kdf = PBKDF2HMAC(
            algorithm=hashes.SHA256(),
            length=32,
            salt=salt,
            iterations=100000,
        )
        return kdf.derive(master_secret.encode())

    def encrypt_bytes(self, data: bytes) -> bytes:
        """
        Encrypts bytes and prepends the nonce.
        """
        nonce = os.urandom(self.NONCE_SIZE)
        ciphertext = self.aesgcm.encrypt(nonce, data, None)
        return nonce + ciphertext

    def decrypt_bytes(self, data: bytes) -> bytes:
        """
        Decrypts bytes using the prepended nonce.
        """
        if len(data) < self.NONCE_SIZE:
            raise ValueError("Data too short to contain nonce")
        nonce = data[: self.NONCE_SIZE]
        ciphertext = data[self.NONCE_SIZE :]
        return self.aesgcm.decrypt(nonce, ciphertext, None)

    async def encrypt_file(self, in_fh: BinaryIO, out_fh: BinaryIO):
        """
        Encrypts a file-like object. 
        Note: For GCM, we usually encrypt the whole thing at once or use a streaming mode.
        Since photos are relatively small (few MBs), we can do it in memory for now,
        or implement a chunked approach with different nonces if needed.
        For simplicity and security (GCM is best on whole messages), we'll do whole-file for now.
        """
        data = in_fh.read()
        encrypted = self.encrypt_bytes(data)
        out_fh.write(encrypted)

    async def decrypt_file(self, in_fh: BinaryIO, out_fh: BinaryIO):
        """
        Decrypts a file-like object.
        """
        data = in_fh.read()
        decrypted = self.decrypt_bytes(data)
        out_fh.write(decrypted)
