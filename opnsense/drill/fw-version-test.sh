#!/usr/bin/env bash
# Self-test for opnsense/drill/fw-version.sh (FU-297). Expected values come from the helpers' header
# contract and the MINT layout read off pkg.opnsense.org (MINT/26.7.6 holds opnsense-26.7.6_3,
# MINT/26.7.10 holds 26.7.10p2), NOT from running the code. The drill runs this before it trusts a
# version reading; by hand:  bash opnsense/drill/fw-version-test.sh
set -euo pipefail
cd "$(dirname "$0")"
# shellcheck source=fw-version.sh
. ./fw-version.sh
fail=0
check() { # check <name> <want> <got>
  if [ "$2" = "$3" ]; then echo "ok   $1"; else echo "FAIL $1: want '$2', got '$3'"; fail=1; fi
}

# fw_point: the hotfix suffix (_N or pN) drops; a release with no suffix is its own point.
check "point of a plain release"   26.7.5  "$(fw_point 26.7.5)"
check "point of an _N hotfix"      26.7.6  "$(fw_point 26.7.6_3)"
check "point of a pN hotfix"       26.7.10 "$(fw_point 26.7.10p2)"
check "point of a series base"     26.7    "$(fw_point 26.7)"
check "point of junk is empty"     ""      "$(fw_point 26.7.5-rc1 || true)"
check "point of '-' is empty"      ""      "$(fw_point - || true)"
check "series of a hotfix"         26.7    "$(fw_series 26.7.10p2)"
check "series of a base"           27.1    "$(fw_series 27.1)"

# fw_info_version: the shape node_exporter served on 2026-12-13 (labels sorted alphabetically).
scrape='# TYPE mgmt_router_firmware_info gauge
mgmt_router_firmware_info{node="opnsense-nx02",offered="26.7.11p1",role="node",version="26.7.5"} 1
mgmt_router_firmware_info{node="opnsense-pve",offered="-",role="node",version="26.7.11p1"} 1
mgmt_router_firmware_info{node="opnsense-test",offered="-",role="test",version="26.7.11p1"} 1
mgmt_router_firmware_read_ok{node="opnsense-nx02",role="node"} 1
mgmt_router_firmware_read_ok{node="opnsense-pve",role="node"} 1
mgmt_router_firmware_read_ok{node="opnsense-test",role="test"} 1'
check "the MASTER's version, not the BACKUP's" 26.7.5    "$(fw_info_version opnsense-nx02 <<<"$scrape")"
check "the BACKUP's own version"               26.7.11p1 "$(fw_info_version opnsense-pve <<<"$scrape")"
# the label order mgmt-probe.sh prints (node, role, version, offered) parses the same
check "probe-order labels" 26.7.5 "$(fw_info_version opnsense-nx02 <<<'mgmt_router_firmware_info{node="opnsense-nx02",role="node",version="26.7.5",offered="-"} 1
mgmt_router_firmware_read_ok{node="opnsense-nx02",role="node"} 1')"
# `offered` holds a version too: it must never be read as the running one
check "offered is not version" 26.7.5 "$(fw_info_version opnsense-nx02 <<<'mgmt_router_firmware_info{node="opnsense-nx02",offered="26.7.11p1",version="26.7.5"} 1
mgmt_router_firmware_read_ok{node="opnsense-nx02"} 1')"
# no usable reading → empty + rc 1, never a stale info line
unread='mgmt_router_firmware_info{node="opnsense-nx02",offered="-",role="node",version="26.7.5"} 1
mgmt_router_firmware_read_ok{node="opnsense-nx02",role="node"} 0'
check "read_ok 0 gives nothing"    "" "$(fw_info_version opnsense-nx02 <<<"$unread" || true)"
fw_info_version opnsense-nx02 <<<"$unread" >/dev/null && { echo "FAIL read_ok 0 returned rc 0"; fail=1; } || echo "ok   read_ok 0 returns rc 1"
check "absent node gives nothing"  "" "$(fw_info_version opnsense-gone <<<"$scrape" || true)"
check "a node-name prefix is not the node" "" "$(fw_info_version opnsense <<<"$scrape" || true)"
check "empty scrape gives nothing" "" "$(fw_info_version opnsense-nx02 <<<'' || true)"
check "version '-' gives nothing"  "" "$(fw_info_version opnsense-nx02 <<<'mgmt_router_firmware_info{node="opnsense-nx02",version="-"} 1
mgmt_router_firmware_read_ok{node="opnsense-nx02"} 1' || true)"

[ "$fail" -eq 0 ] && echo "fw-version-test: all checks pass" || { echo "fw-version-test: FAILED"; exit 1; }
