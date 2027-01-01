#!/usr/bin/env bash
# OS, sudo-rs target user, uv, and GPU backend detection helpers for Shire.
# Sourced by scripts/setup_host.sh and scripts/setup.sh. No side effects on source.

shire_is_wsl() {
  local wsl_smi="${SHIRE_WSL_NVIDIA_SMI:-/usr/lib/wsl/lib/nvidia-smi}"
  local proc_ver="${SHIRE_PROC_VERSION_PATH:-/proc/version}"
  [[ -x "$wsl_smi" ]] && return 0
  [[ -r "$proc_ver" ]] && grep -qiE 'microsoft|wsl' "$proc_ver" && return 0
  return 1
}

shire_read_os_release() {
  local path="${1:-${SHIRE_OS_RELEASE_PATH:-/etc/os-release}}"
  SHIRE_OS_ID="" SHIRE_OS_VERSION_ID="" SHIRE_OS_CODENAME=""
  local vc="" uc="" line key val
  if [[ -r "$path" ]]; then
    while IFS= read -r line || [[ -n "$line" ]]; do
      [[ -z "$line" || "$line" == \#* || "$line" != *=* ]] && continue
      key="${line%%=*}"; val="${line#*=}"
      val="${val#\"}"; val="${val%\"}"; val="${val#\'}"; val="${val%\'}"
      case "$key" in
        ID) SHIRE_OS_ID="${val,,}" ;;
        VERSION_ID) SHIRE_OS_VERSION_ID="$val" ;;
        VERSION_CODENAME) vc="${val,,}" ;;
        UBUNTU_CODENAME) uc="${val,,}" ;;
      esac
    done < "$path"
  fi
  SHIRE_OS_CODENAME="${uc:-$vc}"
  if [[ -z "$SHIRE_OS_CODENAME" && "$SHIRE_OS_ID" == "ubuntu" ]]; then
    case "$SHIRE_OS_VERSION_ID" in
      22.04) SHIRE_OS_CODENAME="jammy" ;;
      24.04) SHIRE_OS_CODENAME="noble" ;;
      26.04) SHIRE_OS_CODENAME="resolute" ;;
    esac
  fi
}

shire_resolve_target_user() {
  SHIRE_TARGET_USER="${SUDO_USER:-$(id -un)}"
  SHIRE_TARGET_HOME=""
  if command -v getent >/dev/null 2>&1; then
    SHIRE_TARGET_HOME="$(getent passwd "$SHIRE_TARGET_USER" 2>/dev/null | cut -d: -f6 || true)"
  fi
  if [[ -z "$SHIRE_TARGET_HOME" ]]; then
    if [[ "$SHIRE_TARGET_USER" == "$(id -un)" ]]; then
      SHIRE_TARGET_HOME="${HOME:-/root}"
    else
      SHIRE_TARGET_HOME="/home/$SHIRE_TARGET_USER"
    fi
  fi
}

shire_find_uv() {
  local th="${1:-${SHIRE_TARGET_HOME:-${HOME:-}}}" c
  for c in /usr/local/bin/uv "$(command -v uv 2>/dev/null || true)" "${th:+$th/.local/bin/uv}"; do
    [[ -n "$c" && -x "$c" ]] && { printf '%s\n' "$c"; return 0; }
  done
  return 1
}

shire_detect_gpu_backend() {
  local wsl_smi="${SHIRE_WSL_NVIDIA_SMI:-/usr/lib/wsl/lib/nvidia-smi}"
  local kfd_dev="${SHIRE_KFD_DEV:-/dev/kfd}" kfd_sys="${SHIRE_KFD_SYS:-/sys/class/kfd}"
  if [[ -x "$wsl_smi" ]] && "$wsl_smi" >/dev/null 2>&1; then
    printf 'nvidia\n'
  elif command -v nvidia-smi >/dev/null 2>&1 && nvidia-smi >/dev/null 2>&1; then
    printf 'nvidia\n'
  elif [[ -e "$kfd_dev" && -d "$kfd_sys" ]] || command -v rocminfo >/dev/null 2>&1 || \
       (declare -F shire_find_rocm_home >/dev/null 2>&1 && shire_find_rocm_home >/dev/null 2>&1); then
    printf 'amd\n'
  else
    printf 'none\n'
  fi
}
