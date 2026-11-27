#!/usr/bin/env bash
set -Eeuo pipefail

# Run this script from the project directory.
# It creates a Gradle init script and asks for GitHub credentials securely.
# The token is NOT saved in this file or written to the terminal.

PROJECT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$PROJECT_DIR"

if ! command -v buildozer >/dev/null 2>&1; then
    echo "ERROR: buildozer was not found. Activate your build environment first."
    exit 1
fi

GRADLE_INIT_DIR="$HOME/.gradle/init.d"
GRADLE_INIT_FILE="$GRADLE_INIT_DIR/kivmob-auth.gradle"

mkdir -p "$GRADLE_INIT_DIR"

cat > "$GRADLE_INIT_FILE" <<'GROOVY'
allprojects {
    repositories {
        maven {
            name = "KivMobGitHubPackages"
            url = uri("https://maven.pkg.github.com/michaelstott/kivmob")
            credentials {
                username = System.getenv("GITHUB_USERNAME")
                password = System.getenv("GITHUB_TOKEN")
            }
            authentication {
                basic(BasicAuthentication)
            }
        }
    }
}
GROOVY

echo "Gradle authentication configuration created at:"
echo "$GRADLE_INIT_FILE"
echo

read -r -p "GitHub username: " GITHUB_USERNAME
if [[ -z "$GITHUB_USERNAME" ]]; then
    echo "ERROR: GitHub username cannot be empty."
    exit 1
fi

read -r -s -p "New GitHub token (input hidden): " GITHUB_TOKEN
echo
if [[ -z "$GITHUB_TOKEN" ]]; then
    echo "ERROR: token cannot be empty."
    exit 1
fi

export GITHUB_USERNAME GITHUB_TOKEN

echo
echo "Starting: buildozer android debug"
echo "The token is held only in this process environment and is not saved by this script."
echo

cleanup() {
    unset GITHUB_TOKEN GITHUB_USERNAME
}
trap cleanup EXIT

buildozer android debug
