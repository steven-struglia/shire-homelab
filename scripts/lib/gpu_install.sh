#!/usr/bin/env bash
# Root-only CUDA and ROCm installation routines for scripts/setup_host.sh.
# Requires os_and_user.sh, cuda_helpers.sh, and rocm_helpers.sh to be sourced first.

shire_install_cuda_toolkit() {
  local arch cuda_repo tmp_deb cuda_pkg
  arch="$(shire_resolve_cuda_arch)"
  cuda_repo="$(shire_resolve_cuda_repo)"
  printf '[host] Installing CUDA toolkit from NVIDIA repo %s/%s...\n' "$cuda_repo" "$arch"
  tmp_deb="$(mktemp /tmp/cuda-keyring.XXXXXX.deb)"
  trap 'rm -f "$tmp_deb"' RETURN
  curl -fsSL -o "$tmp_deb" \
    "https://developer.download.nvidia.com/compute/cuda/repos/${cuda_repo}/${arch}/cuda-keyring_1.1-1_all.deb"
  dpkg -i "$tmp_deb"
  apt-get update
  cuda_pkg="${SHIRE_CUDA_TOOLKIT_PKG:-}"
  if [[ -z "$cuda_pkg" ]]; then
    if apt-cache show cuda-toolkit-12-8 >/dev/null 2>&1; then
      cuda_pkg="cuda-toolkit-12-8"
    else
      # Ubuntu 26.04 (resolute) ships CUDA 13.x only; cuda-toolkit is driverless.
      cuda_pkg="cuda-toolkit"
    fi
  fi
  printf '[host] Installing driverless CUDA toolkit package: %s\n' "$cuda_pkg"
  apt-get install -y "$cuda_pkg"
}

shire_ensure_amd_groups() {
  local user="${1:-$SHIRE_TARGET_USER}" grp added=()
  [[ -n "$user" && "$user" != "root" ]] || return 0
  for grp in render video; do
    if getent group "$grp" >/dev/null 2>&1 && ! id -nG "$user" | tr ' ' '\n' | grep -qx "$grp"; then
      usermod -aG "$grp" "$user"
      added+=("$grp")
    fi
  done
  if (( ${#added[@]} > 0 )); then
    printf '[host] Added %s to group(s): %s. Log out/in (or run "newgrp render") before setup.sh.\n' \
      "$user" "${added[*]}"
  fi
}

shire_install_rocm_userland() {
  local tmp_deb gfx rocm_pkgs
  shire_resolve_rocm_install
  printf '[host] Installing ROCm (%s for %s, mode=%s)...\n' \
    "$SHIRE_ROCM_RESOLVED_VERSION" "$SHIRE_ROCM_RESOLVED_CODENAME" "$SHIRE_ROCM_INSTALL_MODE"
  tmp_deb="$(mktemp /tmp/amdgpu-install.XXXXXX.deb)"
  trap 'rm -f "$tmp_deb"' RETURN
  curl -fsSL -o "$tmp_deb" "$SHIRE_ROCM_RESOLVED_URL"
  dpkg -i "$tmp_deb"
  apt-get update
  if [[ "$SHIRE_ROCM_INSTALL_MODE" == "unified-31x" ]]; then
    gfx="$(shire_detect_rocm_gfx_target || true)"
    rocm_pkgs=(amdrocm-base amdrocm-runtime-dev amdrocm-blas-dev amdrocm-hipblas-common-dev)
    if [[ -n "$gfx" ]] && apt-cache show "amdrocm-blas10.2-${gfx}" >/dev/null 2>&1; then
      rocm_pkgs+=("amdrocm-blas10.2-${gfx}")
    else
      rocm_pkgs+=(amdrocm-blas)
    fi
    printf '[host] Installing ROCm dev packages: %s\n' "${rocm_pkgs[*]}"
    apt-get install -y "${rocm_pkgs[@]}"
  else
    if ! amdgpu-install --usecase=rocm --no-dkms -y; then
      printf '[host] amdgpu-install --usecase=rocm failed; falling back to rocm-hip-sdk.\n' >&2
      apt-get install -y rocm-hip-sdk
    fi
  fi
}
