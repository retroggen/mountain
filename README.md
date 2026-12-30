# Mountain Flight Radar

A Python programme to track flights and aircraft in your area.

---

## ⚡ Features

* **CLI Interactive Menu:** Input custom coordinates and a finite radar range from 1 to 1000 kilometers.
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

## 🐧 For Linux users

```bash
python3 -m venv venv
source venv/bin/activate
pip install pygame requests
python mountain.py
```

## 🎮 Controls

* **Aircraft Click / Tap:** Select the nearest visible aircraft within 24 pixels and open its details.
* **Empty Radar Click / Tap:** Clear the selection, except near the radar center.
* **Details X:** Close the aircraft card.
* **Center Click / Tap:** Toggle label mode (Aircraft Model ↔ Airline Name) when no aircraft is under the pointer.
* **F11:** Toggle Fullscreen mode.
* **ESC:** Exit radar view and return to the main CLI menu.

## 🧪 Tests

After installing the dependencies, run:

```bash
python -m unittest discover -s tests -v
```

The tests use a headless Pygame display and mocked network responses. They cover retry delays, shutdown during blocked requests, offline track expiry, geographic projection, radius filtering, input validation, aircraft selection, card updates, and selection cleanup.

## 💬 Contact & Links

* **GitHub:** [https://github.com/retroggen/mountain](https://github.com/retroggen/mountain)
* **Telegram:** [https://t.me/pelemu](https://t.me/pelemu)
