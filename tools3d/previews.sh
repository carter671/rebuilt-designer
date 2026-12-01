#!/bin/bash
# Render 3D previews of the offline viewer with headless Chrome (software WebGL).
cd "$(dirname "$0")/../sample-output"
shot() { timeout 90 google-chrome --headless=new --no-sandbox --use-angle=swiftshader --enable-unsafe-swiftshader --hide-scrollbars \
  --window-size=1400,900 --virtual-time-budget=9000 --screenshot="$PWD/$1" "file://$PWD/$2" >/dev/null 2>&1; echo "$1 $(stat -c %s "$1" 2>/dev/null)"; }
shot preview-3d-kitchen.png "kitchen_wall_removal-3d-viewer.html?view=sw&cut=1.6"
shot preview-3d-kitchen-trades.png "kitchen_wall_removal-3d-viewer.html?view=sw&hide=Architecture,Finishes"
shot preview-3d-kitchen-existing.png "kitchen_wall_removal-3d-viewer.html?view=sw&cut=1.6&mode=existing"
shot preview-3d-deck.png "deck-3d-viewer.html?view=iso"
shot preview-3d-house.png "house_ranch-3d-viewer.html?view=iso&zoom=1.0"
shot preview-3d-house-mep.png "house_ranch-3d-viewer.html?view=sw&hide=Architecture,Roofing,Finishes,Concrete&zoom=1.2"
shot preview-3d-kitchen-inspect.png "kitchen_wall_removal-3d-viewer.html?view=sw&hide=Architecture,Finishes&pick=beam"
