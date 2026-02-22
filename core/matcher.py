# Python stuff
from enum   import IntEnum, auto
# from re     import compile, IGNORECASE
from typing import Dict

# class ExprClass(IntEnum):
#     BASE = 0
#     # Hidden CPU sinks
#     SERIALIZATION = auto()
#     COMPUTATION   = auto()
#     # I/O Bound
#     NETWORK_IO = auto()
#     FILE_IO    = auto()
#     # Blocking / System
#     SUBPROCESS = auto()
#     LOCKING    = auto()
#     DB_IO      = auto()

# EXPR_COST_CONFIG: Dict[str, Dict[Any, Any]] = {
#     "ast_costs": {
#         "Call": 2, "ListComp": 5, "SetComp": 6, "DictComp": 8, "GeneratorExp": 1,
#         "For": 3, "While": 3, "Yield": 1, "YieldFrom": 2, "Import": 10, "ImportFrom": 10
#     },

#     # BEHAVIORAL SIGNATURES (Suffix matches: e.g., "user.save()", "data.to_csv()")
#     "behavioral_patterns": {
#         # Database and Persistence
#         compile(r".*\.(query|execute|commit|rollback|flush|save|delete|update|insert|fetch_all|fetchone)$", IGNORECASE): ExprClass.DB_IO,
        
#         # Network and HTTP
#         compile(r".*\.(request|fetch|send|recv|listen|get|post|put|patch|download|upload|stream)$", IGNORECASE): ExprClass.NETWORK_IO,
        
#         # File Operations and OS
#         compile(r".*\.(read|write|open|close|mkdir|remove|unlink|chmod|glob|makedirs|rename)$", IGNORECASE): ExprClass.FILE_IO,
        
#         # Serialization and Parsing
#         compile(r".*\.(dump|load|dumps|loads|parse|encode|decode|to_json|to_csv|from_dict)$", IGNORECASE): ExprClass.SERIALIZATION,
        
#         # Heavy Computation and Matrix Ops
#         compile(r".*\.(transform|fit|predict|optimize|aggregate|convolve|dot|matmul|invert|broadcast)$", IGNORECASE): ExprClass.COMPUTATION,
        
#         # Concurrency and Blocking
#         compile(r".*\.(sleep|wait|acquire|lock|release|join|run_until_complete)$", IGNORECASE): ExprClass.LOCKING,
        
#         # Subprocesses
#         compile(r".*\.(popen|call|check_output|check_call|run)$", IGNORECASE): ExprClass.SUBPROCESS,
#     },

#     # HIGH-CONFIDENCE NAMESPACES
#     "namespace_patterns": {
#         # Standard Library - I/O and System
#         compile(r"^(builtins\.)?(print|input|open)$"): ExprClass.FILE_IO,
#         compile(r"^(os|pathlib|shutil|io|tempfile|glob|tarfile|zipfile)\..*"): ExprClass.FILE_IO,
#         compile(r"^(subprocess|multiprocessing|threading|concurrent|asyncio|time)\..*"): ExprClass.LOCKING,
#         compile(r"^(urllib|socket|http|xmlrpc|ftplib|smtplib)\..*"): ExprClass.NETWORK_IO,
#         compile(r"^(json|pickle|xml|csv|yaml|tomllib)\..*"): ExprClass.SERIALIZATION,
#         compile(r"^(sqlite3|dbm)\..*"): ExprClass.DB_IO,

#         # Major Third-Party: Databases and ORMs
#         compile(r"^(sqlalchemy|django\.db|psycopg|pymongo|asyncpg|redis|motor|pymysql|cassandra|couchdb)\..*"): ExprClass.DB_IO,

#         # Major Third-Party: Network, Web, Cloud
#         compile(r"^(requests|aiohttp|httpx|boto3|googleapiclient|azure|fastapi|flask|grpc|paramiko|pika)\..*"): ExprClass.NETWORK_IO,

#         # Major Third-Party: Data Science and Compute
#         compile(r"^(numpy|scipy|pandas|sklearn|torch|tensorflow|polars|dask|jax|spacy|cv2|PIL)\..*"): ExprClass.COMPUTATION,

#         # Major Third-Party: Heavy Parsers
#         compile(r"^(bs4|lxml|pydantic|msgpack)\..*"): ExprClass.SERIALIZATION,
#     }
# }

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