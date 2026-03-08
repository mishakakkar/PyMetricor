# Python stuff
from enum   import IntEnum, auto
# from re     import compile, IGNORECASE
from typing import Dict

class SecurityClass(IntEnum):
    SAFE           = 0
    WEAK_CRYPTO    = auto()   # Explicitly broken algorithms
    CODE_EXECUTION = auto()   # Direct RCE

SECURITY_RISK_CONFIG: Dict[str, SecurityClass] = {
    # DIRECT RCE
    "eval": SecurityClass.CODE_EXECUTION,
    "exec": SecurityClass.CODE_EXECUTION,
    "builtins.eval": SecurityClass.CODE_EXECUTION,
    "builtins.exec": SecurityClass.CODE_EXECUTION,

    # BROKEN CRYPTO - Standard Library (hashlib)
    "hashlib.md5": SecurityClass.WEAK_CRYPTO,
    "hashlib.sha1": SecurityClass.WEAK_CRYPTO,

    # BROKEN CRYPTO - Standard Library (ssl)
    "ssl.PROTOCOL_SSLv2": SecurityClass.WEAK_CRYPTO,
    "ssl.PROTOCOL_SSLv3": SecurityClass.WEAK_CRYPTO,
    "ssl.PROTOCOL_TLSv1": SecurityClass.WEAK_CRYPTO,
    "ssl.PROTOCOL_TLSv1_1": SecurityClass.WEAK_CRYPTO,

    # BROKEN CRYPTO - cryptography (PyCA)
    "cryptography.hazmat.primitives.ciphers.algorithms.ARC4": SecurityClass.WEAK_CRYPTO,
    "cryptography.hazmat.primitives.ciphers.algorithms.Blowfish": SecurityClass.WEAK_CRYPTO,
    "cryptography.hazmat.primitives.ciphers.algorithms.CAST5": SecurityClass.WEAK_CRYPTO,
    "cryptography.hazmat.primitives.ciphers.algorithms.TripleDES": SecurityClass.WEAK_CRYPTO,
    "cryptography.hazmat.primitives.ciphers.algorithms.IDEA": SecurityClass.WEAK_CRYPTO,
    "cryptography.hazmat.primitives.ciphers.algorithms.SEED": SecurityClass.WEAK_CRYPTO,
    "cryptography.hazmat.primitives.ciphers.modes.ECB": SecurityClass.WEAK_CRYPTO,
    "cryptography.hazmat.primitives.hashes.MD5": SecurityClass.WEAK_CRYPTO,
    "cryptography.hazmat.primitives.hashes.SHA1": SecurityClass.WEAK_CRYPTO,

    # BROKEN CRYPTO - PyCryptodome / PyCrypto
    "Crypto.Cipher.DES": SecurityClass.WEAK_CRYPTO,
    "Crypto.Cipher.DES3": SecurityClass.WEAK_CRYPTO,
    "Crypto.Cipher.ARC2": SecurityClass.WEAK_CRYPTO,
    "Crypto.Cipher.ARC4": SecurityClass.WEAK_CRYPTO,
    "Crypto.Cipher.Blowfish": SecurityClass.WEAK_CRYPTO,
    "Crypto.Cipher.CAST": SecurityClass.WEAK_CRYPTO,
    "Crypto.Cipher.XOR": SecurityClass.WEAK_CRYPTO,
    "Crypto.Cipher.PKCS1_v1_5": SecurityClass.WEAK_CRYPTO,
    "Crypto.Signature.PKCS1_v1_5": SecurityClass.WEAK_CRYPTO,
    "Crypto.Hash.MD2": SecurityClass.WEAK_CRYPTO,
    "Crypto.Hash.MD4": SecurityClass.WEAK_CRYPTO,
    "Crypto.Hash.MD5": SecurityClass.WEAK_CRYPTO,
    "Crypto.Hash.SHA1": SecurityClass.WEAK_CRYPTO,

    # BROKEN CRYPTO - M2Crypto
    "M2Crypto.EVP.md5": SecurityClass.WEAK_CRYPTO,
    "M2Crypto.EVP.sha1": SecurityClass.WEAK_CRYPTO,
    "M2Crypto.RC4.RC4": SecurityClass.WEAK_CRYPTO,

    # BROKEN CRYPTO - Passlib
    "passlib.hash.md5_crypt": SecurityClass.WEAK_CRYPTO,
    "passlib.hash.sha1_crypt": SecurityClass.WEAK_CRYPTO,
    "passlib.hash.des_crypt": SecurityClass.WEAK_CRYPTO,
    "passlib.hash.lmhash": SecurityClass.WEAK_CRYPTO,
    "passlib.hash.nthash": SecurityClass.WEAK_CRYPTO,
    "passlib.hash.apr_md5_crypt": SecurityClass.WEAK_CRYPTO,
    "passlib.hash.bsdi_crypt": SecurityClass.WEAK_CRYPTO,
    "passlib.hash.hex_md4": SecurityClass.WEAK_CRYPTO,
    "passlib.hash.hex_md5": SecurityClass.WEAK_CRYPTO,
    "passlib.hash.hex_sha1": SecurityClass.WEAK_CRYPTO,
}