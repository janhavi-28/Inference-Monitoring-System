#!/usr/bin/env bash
# Same thing as `python -m swatah.signing keygen/sign/verify`, using the OpenSSL CLI directly.
set -e
cd "$(dirname "$0")/.."
mkdir -p keys models
[ -f keys/private_key.pem ] || {
  openssl genrsa -out keys/private_key.pem 2048
  openssl rsa -in keys/private_key.pem -pubout -out keys/public_key.pem
}
openssl dgst -sha256 -sign keys/private_key.pem -out models/model.sig models/model.onnx
openssl dgst -sha256 -verify keys/public_key.pem -signature models/model.sig models/model.onnx
