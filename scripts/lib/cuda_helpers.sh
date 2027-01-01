#!/usr/bin/env bash
# CUDA toolkit discovery, NVIDIA repo resolution, and compute_cap helpers.
# Requires scripts/lib/os_and_user.sh to be sourced first. No side effects on source.

shire_find_cuda_home() {
  local prefix="${SHIRE_CUDA_ROOT_PREFIX:-/usr/local}" cand
  if [[ -n "${CUDA_HOME:-}" && -x "${CUDA_HOME}/bin/nvcc" ]]; then
    printf '%s\n' "$CUDA_HOME"
    return 0
  fi
  if [[ -x "${prefix}/cuda/bin/nvcc" ]]; then
    printf '%s\n' "${prefix}/cuda"
    return 0
  fi
  while IFS= read -r cand; do
    if [[ -n "$cand" && -x "${cand}/bin/nvcc" ]]; then
      printf '%s\n' "$cand"
      return 0
    fi
  done < <(ls -d "${prefix}"/cuda-* 2>/dev/null | sort -Vr)
  if command -v nvcc >/dev/null 2>&1; then
    cand="$(dirname "$(dirname "$(command -v nvcc)")")"
    if [[ -x "${cand}/bin/nvcc" ]]; then
      printf '%s\n' "$cand"
      return 0
    fi
  fi
  return 1
}

shire_resolve_cuda_arch() {
  local arch="${1:-$(dpkg --print-architecture 2>/dev/null || uname -m)}"
  case "$arch" in
    amd64|x86_64)  printf 'x86_64\n' ;;
    arm64|aarch64) printf 'sbsa\n' ;;
    *)
      printf '[host] Unsupported CUDA repository architecture: %s\n' "$arch" >&2
      return 1
      ;;
  esac
}

shire_resolve_cuda_repo() {
  local override="${SHIRE_CUDA_REPO:-${SHIRE_CUDA_CODENAME:-}}"
  if [[ -n "$override" ]]; then
    printf '%s\n' "$override"
    return 0
  fi
  if shire_is_wsl; then
    # NVIDIA's wsl-ubuntu repo is Ubuntu-version-independent and ships both
    # CUDA 12.x and 13.x toolkits without display drivers.
    printf 'wsl-ubuntu\n'
    return 0
  fi
  shire_read_os_release "${1:-}"
  case "$SHIRE_OS_ID" in
    ubuntu)
      if [[ "$SHIRE_OS_VERSION_ID" =~ ^[0-9]+\.[0-9]+$ ]]; then
        printf 'ubuntu%s\n' "${SHIRE_OS_VERSION_ID//./}"
        return 0
      fi
      ;;
    debian)
      if [[ "$SHIRE_OS_VERSION_ID" =~ ^[0-9]+ ]]; then
        printf 'debian%s\n' "${SHIRE_OS_VERSION_ID%%.*}"
        return 0
      fi
      ;;
  esac
  printf '[host] Unrecognized distro (%s %s); defaulting CUDA repo to ubuntu2404 (override with SHIRE_CUDA_REPO).\n' \
    "${SHIRE_OS_ID:-?}" "${SHIRE_OS_VERSION_ID:-?}" >&2
  printf 'ubuntu2404\n'
}

shire_parse_cuda_arch() {
  local stripped
  stripped="$(printf '%s' "${1:-}" | head -n 1 | tr -d '[:space:].')"
  if [[ "$stripped" =~ ^[0-9]{2,3}$ ]]; then
    printf '%s\n' "$stripped"
  else
    printf 'native\n'
  fi
}
