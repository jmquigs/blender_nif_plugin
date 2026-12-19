#!/bin/bash
# Windows (Git Bash) version of install-workingtree.sh.
# Uses NTFS directory junctions (mklink /J), which need no admin rights or
# Developer Mode. Git Bash's "ln -s" would silently copy instead of linking.
set -e

BLENDER_ADDONS_DIR='C:\Users\john\AppData\Roaming\Blender Foundation\Blender\2.79\scripts\addons'

junction() {
    # $1 = link to create, $2 = existing target directory (both Unix-style paths)
    local link_w target_w
    link_w=$(cygpath -w "$1")
    target_w=$(cygpath -w "$2")
    if [ -e "$1" ]; then
        echo "exists, skipping: $link_w"
        return
    fi
    MSYS_NO_PATHCONV=1 cmd /c mklink /J "$link_w" "$target_w"
}

mkdir -p io_scene_nif/dependencies
junction "$PWD/io_scene_nif/dependencies/pyffi" "$PWD/pyffi/pyffi"

addons_dir=$(cygpath -u "$BLENDER_ADDONS_DIR")
mkdir -p "$addons_dir"
junction "$addons_dir/io_scene_nif" "$PWD/io_scene_nif"
