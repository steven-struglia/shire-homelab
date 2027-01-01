#!/usr/bin/env bash
# ROCm installation discovery, AMD repo resolution, and gfx ISA target helpers.
# Requires scripts/lib/os_and_user.sh to be sourced first. No side effects on source.

shire_find_rocm_home() {
  local opt_prefix="${SHIRE_ROCM_ROOT_PREFIX:-/opt}" cand
  _shire_is_rocm_dir() {
    [[ -x "$1/bin/hipcc" || -x "$1/lib/llvm/bin/clang++" || -x "$1/bin/rocminfo" ]]
  }
  if [[ -n "${ROCM_HOME:-}" ]] && _shire_is_rocm_dir "$ROCM_HOME"; then
    printf '%s\n' "$ROCM_HOME"; return 0
  fi
  if [[ -x "${opt_prefix}/rocm/bin/hipcc" ]]; then
    printf '%s\n' "${opt_prefix}/rocm"; return 0
  fi
  while IFS= read -r cand; do
    if [[ -n "$cand" ]] && _shire_is_rocm_dir "$cand"; then
      printf '%s\n' "$cand"; return 0
    fi
  done < <(ls -d "${opt_prefix}"/rocm/core-* "${opt_prefix}"/rocm-* 2>/dev/null | sort -Vr)
  if _shire_is_rocm_dir "${opt_prefix}/rocm"; then
    printf '%s\n' "${opt_prefix}/rocm"; return 0
  fi
  return 1
}

shire_find_hip_compiler() {
  local rocm_home="${1:-}" cand
  for cand in \
    "${rocm_home:+$rocm_home/bin/hipcc}" \
    "${rocm_home:+$rocm_home/lib/llvm/bin/clang++}" \
    "${rocm_home:+$rocm_home/llvm/bin/clang++}"; do
    [[ -n "$cand" && -x "$cand" ]] && { printf '%s\n' "$cand"; return 0; }
  done
  return 1
}

shire_resolve_rocm_install() {
  shire_read_os_release "${1:-}"
  local codename="${SHIRE_ROCM_CODENAME:-$SHIRE_OS_CODENAME}"
  local version="${SHIRE_ROCM_VERSION:-}" pkg="${SHIRE_ROCM_INSTALL_PKG:-}" mode=""
  if [[ -z "$version" ]]; then
    case "$codename" in
      jammy|noble) version="7.2.4"; mode="legacy-7x" ;;
      resolute)    version="31.70.1"; mode="unified-31x" ;;
      *)
        printf '[host] Unrecognized codename "%s" for ROCm; defaulting to resolute / 31.70.1 (override via SHIRE_ROCM_CODENAME / SHIRE_ROCM_VERSION).\n' "${codename:-?}" >&2
        codename="resolute"; version="31.70.1"; mode="unified-31x" ;;
    esac
  else
    case "$version" in 30.*|31.*|latest) mode="unified-31x" ;; *) mode="legacy-7x" ;; esac
    [[ -n "$codename" ]] || codename="noble"
    if [[ "$mode" == "legacy-7x" && "$codename" == "resolute" ]]; then
      printf '[host] WARNING: ROCm %s has no resolute repo; use SHIRE_ROCM_VERSION=31.70.1 or SHIRE_ROCM_CODENAME=noble.\n' "$version" >&2
    fi
  fi
  if [[ -z "$pkg" ]]; then
    case "$version" in
      7.2.4)   pkg="amdgpu-install_7.2.4.70204-1_all.deb" ;;
      31.70.1) pkg="amdgpu-install_31.70.1.317001-1_all.deb" ;;
      31.70)   pkg="amdgpu-install_31.70.317000-1_all.deb" ;;
      *) printf '[host] Custom SHIRE_ROCM_VERSION=%s requires SHIRE_ROCM_INSTALL_PKG.\n' "$version" >&2; return 1 ;;
    esac
  fi
  SHIRE_ROCM_RESOLVED_CODENAME="$codename"
  SHIRE_ROCM_RESOLVED_VERSION="$version"
  SHIRE_ROCM_RESOLVED_PKG="$pkg"
  SHIRE_ROCM_RESOLVED_URL="https://repo.radeon.com/amdgpu-install/${version}/ubuntu/${codename}/${pkg}"
  SHIRE_ROCM_INSTALL_MODE="$mode"
}

shire_decode_kfd_gfx_version() {
  local raw="${1:-}"
  [[ "$raw" =~ ^[0-9]+$ ]] && (( raw > 0 )) || return 1
  printf 'gfx%d%x%x\n' "$(( raw / 10000 ))" "$(( (raw / 100) % 100 ))" "$(( raw % 100 ))"
}

shire_parse_rocminfo_gfx() {
  awk '/^[[:space:]]*Name:[[:space:]]*gfx[0-9a-fA-F]+/ { t = tolower($2); if (t != "gfx000") { print t; exit } }'
}

shire_detect_rocm_gfx_target() {
  local rocm_home="${1:-}" rocminfo_bin="" parsed="" prop_file dec
  [[ -n "${SHIRE_ROCM_GPU_TARGET:-}" ]] && { printf '%s\n' "$SHIRE_ROCM_GPU_TARGET"; return 0; }
  if [[ -n "$rocm_home" && -x "$rocm_home/bin/rocminfo" ]]; then rocminfo_bin="$rocm_home/bin/rocminfo"
  elif command -v rocminfo >/dev/null 2>&1; then rocminfo_bin="$(command -v rocminfo)"; fi
  if [[ -n "$rocminfo_bin" ]]; then
    parsed="$("$rocminfo_bin" 2>/dev/null | shire_parse_rocminfo_gfx || true)"
    [[ -n "$parsed" ]] && { printf '%s\n' "$parsed"; return 0; }
  fi
  for prop_file in "${SHIRE_KFD_SYS:-/sys/class/kfd}"/kfd/topology/nodes/*/properties; do
    [[ -r "$prop_file" ]] || continue
    dec="$(awk '$1 == "gfx_target_version" { print $2; exit }' "$prop_file" 2>/dev/null || true)"
    parsed="$(shire_decode_kfd_gfx_version "$dec" 2>/dev/null || true)"
    [[ -n "$parsed" ]] && { printf '%s\n' "$parsed"; return 0; }
  done
  printf '[rocm] Could not auto-detect AMD GPU target; defaulting to gfx1100 (RX 7900 XT/XTX). Override with SHIRE_ROCM_GPU_TARGET.\n' >&2
  printf 'gfx1100\n'
}
