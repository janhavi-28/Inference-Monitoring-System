"""RSA-2048 / SHA-256 model signing and verification.

Signatures are PKCS#1 v1.5, so they are interchangeable with:
    openssl dgst -sha256 -sign private_key.pem -out model.sig model.onnx
    openssl dgst -sha256 -verify public_key.pem -signature model.sig model.onnx
"""
import argparse
import sys
from pathlib import Path

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa

from . import config


def generate_keys(private_path, public_path):
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    Path(private_path).parent.mkdir(parents=True, exist_ok=True)
    Path(private_path).write_bytes(
        key.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        )
    )
    Path(public_path).write_bytes(
        key.public_key().public_bytes(
            serialization.Encoding.PEM,
            serialization.PublicFormat.SubjectPublicKeyInfo,
        )
    )


def sign_file(model_path, private_path, sig_path):
    key = serialization.load_pem_private_key(Path(private_path).read_bytes(), password=None)
    sig = key.sign(Path(model_path).read_bytes(), padding.PKCS1v15(), hashes.SHA256())
    Path(sig_path).write_bytes(sig)


def verify_file(model_path, public_path, sig_path):
    """Return True only if the signature matches the model bytes."""
    try:
        pub = serialization.load_pem_public_key(Path(public_path).read_bytes())
        pub.verify(
            Path(sig_path).read_bytes(),
            Path(model_path).read_bytes(),
            padding.PKCS1v15(),
            hashes.SHA256(),
        )
        return True
    except (InvalidSignature, FileNotFoundError, ValueError):
        return False


def main(argv=None):
    p = argparse.ArgumentParser(description="Model signing tool")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("keygen")
    s = sub.add_parser("sign")
    s.add_argument("--model", default=str(config.MODEL_PATH))
    v = sub.add_parser("verify")
    v.add_argument("--model", default=str(config.MODEL_PATH))
    a = p.parse_args(argv)

    if a.cmd == "keygen":
        generate_keys(config.PRIVATE_KEY, config.PUBLIC_KEY)
        print(f"Keys written to {config.PRIVATE_KEY.parent}  (keep private_key.pem secret)")
    elif a.cmd == "sign":
        sign_file(a.model, config.PRIVATE_KEY, config.SIG_PATH)
        print(f"Signed {a.model} -> {config.SIG_PATH}")
    else:
        ok = verify_file(a.model, config.PUBLIC_KEY, config.SIG_PATH)
        print("Verified OK" if ok else "Verification FAILURE")
        sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
