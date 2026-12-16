#!/bin/bash
# Runs as root inside the E2B Firecracker guest.
# Installs hash-pinned Jibril v2.17.0 and ensures curl/python3/iptables are present.
set -eu

export HOME=/root
export DEBIAN_FRONTEND=noninteractive

JIBRIL_VERSION="v2.17.0"
JIBRIL_URL="https://github.com/garnet-org/jibril-releases/releases/download/${JIBRIL_VERSION}/jibril-${JIBRIL_VERSION}-linux-x86_64.tar.gz"
JIBRIL_SHA256="7a5160e4555bd526b8673f9497f0827e7ba356b8b2e3777b9cfedd4e4d2f423f"

mkdir -p /opt/garnet /workspace /var/log/jibril /var/run/jibril

if ! command -v curl >/dev/null 2>&1 || ! command -v iptables >/dev/null 2>&1; then
  apt-get -qq update >/dev/null 2>&1 || true
  apt-get -qq install -y curl iptables ca-certificates >/dev/null 2>&1 || true
fi

cd /opt/garnet
if [ ! -x /opt/garnet/jibril ]; then
  curl -fsSL -o jibril.tgz "${JIBRIL_URL}"
  echo "${JIBRIL_SHA256}  jibril.tgz" | sha256sum -c -
  tar -xzf jibril.tgz jibril
  chmod 755 jibril
  rm -f jibril.tgz
fi

./jibril --version 2>&1 | head -1
echo "setup-done"
