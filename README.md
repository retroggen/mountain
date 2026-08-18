# Mountain Flight Radar

A Python programme to track flights and aircraft in your area.

---

## ⚡ Features

* **CLI Interactive Menu:** Input custom coordinates and radar range in kilometers.
* **Dynamic ESP HUD:** Real-time flight rendering using Pygame.
* **Interactive Mode Switch:** Tap or click near the radar center to toggle between aircraft model and airline name.
* **Anti-Clustering System:** Automatically hides grouped clusters (3+ aircraft) to avoid text overlaps.
* **Timeout Signal Animation:** 3-flicker deletion sequence before removing lost signals from RAM.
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

* **Center Click / Tap:** Toggle label mode (Aircraft Model ↔ Airline Name).
* **F11:** Toggle Fullscreen mode.
* **ESC:** Exit radar view and return to the main CLI menu.

## 💬 Contact & Links

* **GitHub:** [https://github.com/retroggen/mountain](https://github.com/retroggen/mountain)
* **Telegram:** [https://t.me/pelemu](https://t.me/pelemu)
