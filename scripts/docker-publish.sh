#!/usr/bin/env bash
#
# Build the blohg image and push it to GitHub Container Registry.
#
# Usage:
#   scripts/docker-publish.sh <repo> <token> [tag]
#
#   repo   Docker Hub repo, e.g. "ghcr.io/thermcampos/blohg". The part before the
#          slash is used as the login username.
#   token  Docker Hub access token (or password). Read from the GITHUB_TOKEN
#          env var if omitted or passed as "-".
#   tag    Extra tag to push in addition to "latest" and the version
#          read from pyproject.toml. Optional.
#
# Examples:
#   scripts/docker-publish.sh ghcr.io/thermcampos/blohg "$GITHUB_TOKEN"
#   DOCKER_TOKEN=xxx scripts/docker-publish.sh ghcr.io/thermcampos/blohg -
#   scripts/docker-publish.sh ghcr.io/thermcampos/blohg "$GITHUB_TOKEN" 0.13-rc1

set -euo pipefail

usage() {
    echo "Usage: $0 <repo> <token> [tag]" >&2
    echo "  repo   GitHub Container Registry, e.g. ghcr.io/thermcampos/blohg" >&2
    echo "  token  Docker Hub access token ('-' or omitted to read \$GITHUB_TOKEN)" >&2
    echo "  tag    Optional extra tag to push" >&2
    exit 1
}

[ $# -ge 1 ] || usage

repo="$1"
token="${2:-}"
extra_tag="${3:-}"

if [[ "$repo" != */* ]]; then
    echo "error: repo must be in '<username>/<name>' form, got: $repo" >&2
    exit 1
fi
username="${repo%%/*}"

if [ -z "$token" ] || [ "$token" = "-" ]; then
    token="${GITHUB_TOKEN:-}"
fi
if [ -z "$token" ]; then
    echo "error: no token given and \$GITHUB_TOKEN is not set" >&2
    usage
fi

script_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
repo_root="$(cd "$script_dir/.." && pwd)"
cd "$repo_root"

version="$(sed -n 's/^version = "\(.*\)"$/\1/p' pyproject.toml)"
if [ -z "$version" ]; then
    echo "error: could not read version from pyproject.toml" >&2
    exit 1
fi

tags=("latest" "$version")
if [ -n "$extra_tag" ]; then
    tags+=("$extra_tag")
fi

build_args=()
for t in "${tags[@]}"; do
    build_args+=(-t "$repo:$t")
done

echo "==> building $repo (tags: ${tags[*]})"
docker build "${build_args[@]}" .

echo "==> logging in to Docker Hub as $username"
docker login ghcr.io --username "$username" --password-stdin <<<"$token"

for t in "${tags[@]}"; do
    echo "==> pushing $repo:$t"
    docker push "$repo:$t"
done

echo "==> logging out"
docker logout >/dev/null

echo "done: pushed ${tags[*]/#/$repo:}"
