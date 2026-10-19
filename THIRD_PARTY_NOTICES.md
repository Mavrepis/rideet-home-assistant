# Third-party assets

## Leaflet 1.9.4

Vendored from the upstream distribution linked by
https://leafletjs.com/download.html. Runtime code and styles are bundled locally;
there is no runtime CDN dependency. The JavaScript and CSS were checked against
the SHA-256 integrity values published on that page.

Copyright (c) 2010–2023, Vladimir Agafonkin; Copyright (c) 2010–2011, CloudMade.
BSD-2-Clause license: `custom_components/rideet/frontend/vendor/LEAFLET-LICENSE.txt`.

## Rideet artwork

The app icon was obtained from Apple's public App Store artwork linked by the
Rideet listing for bundle ID `com.rideet.rideetapp`, using the public lookup
endpoint `https://itunes.apple.com/lookup?bundleId=com.rideet.rideetapp`.
The downloaded JPEG was converted to PNG without altering its artwork.

Wordmarks were obtained from Rideet's official website:

- Light UI `brand/logo.png`: https://rideet.com/assets/img/footer-logo.png
- Dark UI `brand/dark_logo.png`: https://rideet.com/assets/img/logo.png

Rideet artwork and trademarks belong to Rideet/Solectric Italia. They identify
the supported service and are not licensed under the integration's MIT license.
This is an independent, unofficial integration.

## OpenStreetMap

The map loads tiles from `https://tile.openstreetmap.org/` with on-map
OpenStreetMap attribution. The map library and application assets are local;
base-map tiles require internet access.
