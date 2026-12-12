#!/usr/bin/env bash
# Render charts/rucio-mcp with helm and check the manifests it produces.
# Run through pixi: `pixi run -e helm helm-test`.
set -euo pipefail

CHART="$(cd "$(dirname "${BASH_SOURCE[0]}")/../../charts/rucio-mcp" && pwd)"
failures=0

render() {
  helm template r "${CHART}" --set ingress.host=rucio-mcp.example.com \
    --show-only templates/deployment.yaml "$@"
}

pass() { echo "ok   - $1"; }
fail() {
  echo "FAIL - $1"
  failures=$((failures + 1))
}

# expect_count <description> <expected count> <fixed string> <helm template args...>
# Counts occurrences of the string, so each assertion covers both the init
# container and the main container.
expect_count() {
  local desc="$1" expected="$2" needle="$3" output count
  shift 3
  if ! output="$(render "$@")"; then
    fail "${desc} (render failed)"
    return
  fi
  count="$(grep -cF -- "${needle}" <<<"${output}" || true)"
  if [[ "${count}" == "${expected}" ]]; then pass "${desc}"; else fail "${desc} (found ${count}, want ${expected})"; fi
}

# Both containers run non-root with a read-only root filesystem.
expect_count "runAsNonRoot is set on both containers" 2 "runAsNonRoot: true"
expect_count "runAsUser is 1000 on both containers" 2 "runAsUser: 1000"
expect_count "runAsGroup is 1000 on both containers" 2 "runAsGroup: 1000"
expect_count "privilege escalation is disallowed on both containers" 2 "allowPrivilegeEscalation: false"
expect_count "root filesystem is read-only on both containers" 2 "readOnlyRootFilesystem: true"
expect_count "all capabilities are dropped on both containers" 2 "- ALL"
expect_count "seccomp RuntimeDefault is set on both containers" 2 "type: RuntimeDefault"

# Writable locations: pixi's cache follows HOME onto the workspace volume,
# and /tmp is its own volume.
expect_count "HOME is /workspace on both containers" 2 "value: /workspace"
expect_count "/tmp is mounted on both containers" 2 "mountPath: /tmp"
expect_count "workspace and tmp are emptyDir volumes" 2 "emptyDir: {}"

# rucio's BaseClient calls getpass.getuser(), which fails for a uid with no
# passwd entry unless USER is set; only the main container builds clients.
expect_count "USER is set on the main container" 1 "name: USER"

# The container securityContext stays overridable through values.
expect_count "securityContext can be overridden" 0 "runAsUser: 1000" --set securityContext=null

if ((failures > 0)); then
  echo "${failures} check(s) failed"
  exit 1
fi
