# Mountain Flight Radar

A desktop flight radar built with Python and Pygame. Choose a location on the map or enter decimal coordinates, then explore nearby aircraft in the radar window.

---

## ⚡ Features

* **Window-Based Setup:** Select a point on the offline world map or enter decimal latitude and longitude. Start, help, about, and location changes are available in the UI.
* **Mouse-Wheel Zoom:** The radar opens at 250 km. Scroll up to zoom in and down to zoom out, between 1 and 1000 km. Background flight requests follow the current radius.
* **Offline Location Map:** Pan and zoom an overview map with country outlines and major cities. Exact coordinates can be entered in the fields; the map does not provide street-level detail.
* **Responsive Networking:** Flight and airline data load in background threads; failed flight requests retry with increasing delays up to 30 seconds.
* **Geographic Radar:** Great-circle distances keep aircraft positions accurate across latitudes, and only aircraft within the selected radius are displayed.
* **Dynamic ESP HUD:** Real-time flight rendering using Pygame.
* **Aircraft Selection:** Click an aircraft to highlight it and inspect its callsign, airline, model, speed, altitude, distance, and position in the sidebar. The card follows incoming updates and clears when the track expires or leaves the radar range.
* **Interactive Mode Switch:** Tap or click near the radar center to toggle between aircraft model and airline name.
* **Anti-Clustering System:** Automatically hides grouped clusters (3+ aircraft) to avoid text overlaps, while keeping the selected aircraft visible.
* **Timeout Signal Animation:** Lost signals expire after 35 seconds and fade for 2 seconds before removal, including during network outages.
* **Global ICAO Mapping:** Automatically fetches OpenFlights airline databases on startup.

---

## 🚀 Quick Start

```bash
git clone https://github.com/retroggen/mountain.git
cd mountain
pip install pygame requests
python mountain.py
```

The application opens its location picker immediately. No terminal input is required. Keep `mountain_ui.py` and `world_map.json` alongside `mountain.py`; cloning or pulling the repository includes both files.

## 🐧 For Linux users

```bash
python3 -m venv venv
source venv/bin/activate
pip install pygame requests
python mountain.py
```

## 🎮 Controls

### Location picker

* **Map Click / Tap:** Set the radar center and fill the latitude/longitude fields.
* **Map Drag:** Pan the map.
* **Mouse Wheel:** Zoom the map around the pointer.
* **Decimal Fields:** Enter latitude from -90 to 90 and longitude from -180 to 180, using a dot as the decimal separator. Tab switches fields; Ctrl/Cmd+A and Ctrl/Cmd+V are supported.
* **Show point on map:** Center the map on the entered coordinates.
* **Start radar / Enter:** Open the radar at the chosen location.
* **Help / About or F1:** Open the in-window instructions.

### Radar

* **Mouse Wheel over Radar:** Change the radar radius. Scrolling over the sidebar does not change it.
* **Aircraft Click / Tap:** Select the nearest visible aircraft within 24 pixels and open its details.
* **Empty Radar Click / Tap:** Clear the selection, except near the radar center.
* **Details X:** Close the aircraft card.
* **Center Click / Tap:** Toggle label mode (Aircraft Model ↔ Airline Name) when no aircraft is under the pointer.
* **F11:** Toggle Fullscreen mode.
* **Change location / L / ESC:** Return to the map and coordinate fields, keeping the previous location.
* **F1:** Open help. Escape closes help first when it is open.
* **Window Close:** Exit the application.

## 🧪 Tests

After installing the dependencies, run:

```bash
python -m unittest discover -s tests -v
```

The tests use a headless Pygame display and mocked network responses. They cover networking, offline track expiry, geographic projection, aircraft selection, mouse-wheel zoom, changing request bounds, map interaction, decimal input, validation errors, and UI navigation.

## Map data

`world_map.json` contains country outlines from Natural Earth 1:110m and cities from Natural Earth 1:50m. Natural Earth data is [public domain](https://www.naturalearthdata.com/about/terms-of-use/). Original source blob identifiers are included in the JSON file.

Sources: [countries](https://github.com/nvkelso/natural-earth-vector/blob/master/geojson/ne_110m_admin_0_countries.geojson), [populated places](https://github.com/nvkelso/natural-earth-vector/blob/master/geojson/ne_50m_populated_places_simple.geojson).

## 💬 Contact & Links

* **GitHub:** [https://github.com/retroggen/mountain](https://github.com/retroggen/mountain)
* **Telegram:** [https://t.me/pelemu](https://t.me/pelemu)
