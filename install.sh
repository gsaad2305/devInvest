#!/usr/bin/env bash
set -euo pipefail

DEVINVEST_REPO="${DEVINVEST_REPO:-gsaad2305/devInvest}"
DEVINVEST_BRANCH="${DEVINVEST_BRANCH:-main}"

INSTALL_DIR="${HOME}/.local/share/devinvest"
BIN_DIR="${HOME}/.local/bin"
BIN_PATH="${BIN_DIR}/devinvest"

if ! command -v python3 >/dev/null 2>&1; then
  echo "Erro: python3 não encontrado. Instale Python 3.10 ou superior." >&2
  exit 1
fi

python3 -c 'import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)' || {
  echo "Erro: é necessário Python 3.10 ou superior." >&2
  exit 1
}

mkdir -p "${INSTALL_DIR}" "${BIN_DIR}"

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]:-$0}")" 2>/dev/null && pwd || true)"

if [ -n "${SCRIPT_DIR}" ] && [ -f "${SCRIPT_DIR}/devinvest/__main__.py" ]; then
  echo "Instalando devinvest a partir da pasta local..."
  rm -rf "${INSTALL_DIR}/devinvest"
  cp -r "${SCRIPT_DIR}/devinvest" "${INSTALL_DIR}/devinvest"
else
  if ! command -v curl >/dev/null 2>&1; then
    echo "Erro: curl não encontrado." >&2
    exit 1
  fi
  TMP_DIR="$(mktemp -d)"
  trap 'rm -rf "${TMP_DIR}"' EXIT
  ARCHIVE_URL="https://github.com/${DEVINVEST_REPO}/archive/refs/heads/${DEVINVEST_BRANCH}.tar.gz"
  echo "Baixando devinvest de ${ARCHIVE_URL}..."
  curl -fsSL "${ARCHIVE_URL}" -o "${TMP_DIR}/devinvest.tar.gz"
  tar -xzf "${TMP_DIR}/devinvest.tar.gz" -C "${TMP_DIR}"
  SRC_DIR="$(find "${TMP_DIR}" -mindepth 1 -maxdepth 1 -type d | head -n 1)"
  if [ -z "${SRC_DIR}" ] || [ ! -d "${SRC_DIR}/devinvest" ]; then
    echo "Erro: estrutura do repositório inválida." >&2
    exit 1
  fi
  rm -rf "${INSTALL_DIR}/devinvest"
  cp -r "${SRC_DIR}/devinvest" "${INSTALL_DIR}/devinvest"
fi

cat > "${BIN_PATH}" <<EOF
#!/usr/bin/env bash
export PYTHONPATH="${INSTALL_DIR}\${PYTHONPATH:+:\$PYTHONPATH}"
exec python3 -m devinvest "\$@"
EOF
chmod +x "${BIN_PATH}"

echo "devinvest instalado com sucesso em ${BIN_PATH}!"
case ":${PATH}:" in
  *":${BIN_DIR}:"*) ;;
  *)
    echo "Aviso: adicione '${BIN_DIR}' ao seu PATH (ex.: export PATH=\"\$HOME/.local/bin:\$PATH\")."
    ;;
esac
echo "Execute: devinvest"
