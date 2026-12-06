#!/bin/bash

BLENDER_DIR="$HOME/Applications/Binaries/blender-5.2.5-linux-x64/blender"
PROJECT_DIR="$HOME/Documents/GitHub/Python/blender-r0-simple-toolbox"
SOURCE_DIR="$PROJECT_DIR/src/r0tools_simple_toolbox"
REPO_DIR="$PROJECT_DIR/../blender-addons-repo/release"

# Build the extension
"$BLENDER_DIR" -b --factory-startup --command extension build --source-dir "$SOURCE_DIR" --output-dir "$REPO_DIR"

echo -e "\nPress ENTER to continue generating server files. This is your chance to rename the file(s) if needed."
read -r

# Generate server files
"$BLENDER_DIR" -b --factory-startup --command extension server-generate --repo-dir "$REPO_DIR"