import csv
import io
import math
import os
import re
import sys
import pygame
import requests

ASCII_BANNER = r"""
___  ___                  _        _       
|  \/  |                 | |      (_)      
| .  . | ___  _   _ _ __ | |_ __ _ _ _ __  
| |\/| |/ _ \| | | | '_ \| __/ _` | | '_ \ 
| |  | | (_) | |_| | | | | || (_| | | | | |
\_|  |_/\___/ \__,_|_| |_|\__\__,_|_|_| |_|
                                           
                                           
"""

# gui settings
UPDATE_INTERVAL_MS = 3000
PLANE_TTL_MS = 35000
CLUSTER_DIST_PX = 45
FPS = 60

COLOR_BG = (8, 12, 16)
COLOR_HUD_GRID = (0, 60, 40)
COLOR_HUD_CROSS = (0, 100, 60)
COLOR_LINE = (255, 45, 85)
COLOR_PLANE = (57, 255, 20)
COLOR_DYING = (255, 30, 30)
COLOR_TEXT_PRIMARY = (255, 255, 255)
COLOR_TEXT_SECONDARY = (0, 220, 255)
COLOR_TEXT_MUTED = (100, 120, 130)

LOCAL_AIRLINE_MAP = {
    "KZR": "Air Astana",
    "VSX": "SCAT Airlines",
    "VSW": "SCAT Airlines",
    "KGA": "Qazaq Air",
    "QAZ": "Qazaq Air",
    "THY": "Turkish Airlines",
    "CSN": "China Southern",
    "AHY": "AZAL / Azerbaijan",
    "FDB": "flydubai",
    "UAE": "Emirates",
    "AFL": "Aeroflot",
    "RAM": "Royal Air Maroc",
    "IBB": "Binter Canarias",
}


def clear_screen():
  os.system("cls" if os.name == "nt" else "clear")


def load_icao_database():
  mapping = LOCAL_AIRLINE_MAP.copy()
  headers = {
      "User-Agent": (
          "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
      )
  }

  
  try:
    url_fr24 = "https://www.flightradar24.com/_json/airlines.json"
    resp = requests.get(url_fr24, headers=headers, timeout=5)
    if resp.status_code == 200:
      data = resp.json()
      rows = data.get("rows", [])
      for item in rows:
        icao = item.get("ICAO") or item.get("Code")
        name = item.get("Name")
        if icao and name:
          mapping[icao.strip().upper()] = name.strip()
  except Exception:
    pass

 
  try:
    url_of = "https://raw.githubusercontent.com/jpatokal/openflights/master/data/airlines.dat"
    resp = requests.get(url_of, timeout=4)
    if resp.status_code == 200:
      reader = csv.reader(io.StringIO(resp.text))
      for row in reader:
        if len(row) >= 5:
          name, icao = row[1], row[4]
          if len(icao) == 3 and icao != "\\N":
            if icao not in mapping:
              mapping[icao] = name
  except Exception:
    pass

  return mapping


def get_airline_name(callsign, airline_db):
  cs = (callsign or "").strip().upper()
  if not cs:
    return "Unknown"

  prefix = cs[:3]

  
  if prefix in airline_db:
    return airline_db[prefix]

  # Бортовые номера частных джетов
  if re.match(r"^N\d+[A-Z]?$", cs):
    return "Private (USA)"
  if cs.startswith(
      ("UP-", "RA-", "EX-", "4K-", "EZ-", "M-", "VP-", "VQ-", "P4-")
  ):
    return f"Private ({cs})"

  
  if len(cs) >= 3:
    return f"Operator {prefix}"

  return f"Flight {cs}"


def fetch_fr24_data(my_lat, my_lon):
  lat_min, lat_max = my_lat - 4.5, my_lat + 4.5
  lon_min, lon_max = my_lon - 5.5, my_lon + 5.5
  bounds_str = f"{lat_max:.2f},{lat_min:.2f},{lon_min:.2f},{lon_max:.2f}"
  url = f"https://data-cloud.flightradar24.com/zones/fcgi/feed.js?bounds={bounds_str}&faa=1&satellite=1&mlat=1&flarm=1&adsb=1&gnd=1&air=1&vehicles=0&estimated=1&maxage=14400&gliders=0"

  headers = {
      "User-Agent": (
          "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
      ),
      "Accept": "application/json",
  }

  try:
    resp = requests.get(url, headers=headers, timeout=4)
    if resp.status_code == 200:
      data = resp.json()
      fresh_flights = []
      for key, val in data.items():
        if isinstance(val, list) and len(val) >= 17:
          callsign = (val[16] or val[13] or key).strip()
          if not callsign:
            continue
          fresh_flights.append({
              "callsign": callsign,
              "lat": val[1],
              "lon": val[2],
              "heading": val[3] or 0,
              "alt_m": int((val[4] or 0) * 0.3048),
              "speed_kmh": int((val[5] or 0) * 1.852),
              "model": val[8] or "AIRCRAFT",
          })
      return fresh_flights
  except Exception:
    pass
  return None


def run_radar_gui(my_lat, my_lon, target_radius_km):
  pygame.init()
  screen = pygame.display.set_mode((1200, 800), pygame.RESIZABLE)
  pygame.display.set_caption(
      f"Mountain Flight Radar [{my_lat}, {my_lon}] - {target_radius_km}km"
  )

  font = pygame.font.SysFont("consolas", 13, bold=True)
  font_ui = pygame.font.SysFont("consolas", 12)

  airline_db = load_icao_database()
  ram_cache = {}
  show_airline = False
  last_update = 0
  running = True
  clock = pygame.time.Clock()

  while running:
    now = pygame.time.get_ticks()
    scr_w, scr_h = screen.get_size()
    center_x, center_y = scr_w // 2, scr_h // 2
    min_dim = min(scr_w, scr_h)

    deg_radius = target_radius_km / 111.0
    scale = (min_dim / 2 - 20) / deg_radius

    screen.fill(COLOR_BG)

    # grid rendering
    max_r = min_dim // 2 - 20
    for step in [0.25, 0.5, 0.75, 1.0]:
      pygame.draw.circle(
          screen, COLOR_HUD_GRID, (center_x, center_y), int(max_r * step), 1
      )
    pygame.draw.line(screen, COLOR_HUD_CROSS, (0, center_y), (scr_w, center_y), 1)
    pygame.draw.line(screen, COLOR_HUD_CROSS, (center_x, 0), (center_x, scr_h), 1)
    pygame.draw.circle(screen, (255, 255, 255), (center_x, center_y), 4)
    pygame.draw.circle(screen, COLOR_PLANE, (center_x, center_y), 8, 1)

    # api update
    if now - last_update > UPDATE_INTERVAL_MS or last_update == 0:
      fresh_data = fetch_fr24_data(my_lat, my_lon)
      
      
      if fresh_data is not None:
        for f in fresh_data:
          k = f["callsign"]
          if k not in ram_cache:
            ram_cache[k] = f
            ram_cache[k]["dying"] = False
          else:
            ram_cache[k].update(f)
            ram_cache[k]["dying"] = False
          ram_cache[k]["last_seen"] = now

        
        for k, plane in list(ram_cache.items()):
          if not plane["dying"] and (now - plane["last_seen"] > PLANE_TTL_MS):
            plane["dying"] = True
            plane["death_start"] = now

        last_update = now

    drawable = []
    for k, f in list(ram_cache.items()):
      if f.get("dying"):
        elapsed = now - f["death_start"]
        if elapsed > 2000:
          del ram_cache[k]
          continue
        if (elapsed // 300) % 2 != 0:
          continue

      dx = (f["lon"] - my_lon) * scale
      dy = (my_lat - f["lat"]) * scale
      sx, sy = center_x + dx, center_y + dy

      if -50 <= sx <= scr_w + 50 and -50 <= sy <= scr_h + 50:
        drawable.append({
            "data": f,
            "sx": sx,
            "sy": sy,
            "dying": f.get("dying", False),
        })

    # anticlipping
    filtered = []
    for p1 in drawable:
      neighbors = sum(
          1
          for p2 in drawable
          if math.hypot(p1["sx"] - p2["sx"], p1["sy"] - p2["sy"])
          <= CLUSTER_DIST_PX
      )
      if neighbors < 3:
        filtered.append(p1)

    # rendering
    for p in filtered:
      f = p["data"]
      x, y = p["sx"], p["sy"]
      color = COLOR_DYING if p["dying"] else COLOR_PLANE

      pygame.draw.line(
          screen, COLOR_LINE, (center_x, center_y), (int(x), int(y)), 1
      )

      surf_plane = pygame.Surface((22, 22), pygame.SRCALPHA)
      pygame.draw.polygon(
          surf_plane, color, [(11, 0), (22, 22), (11, 16), (0, 22)]
      )
      rotated = pygame.transform.rotate(surf_plane, -f["heading"])
      rect = rotated.get_rect(center=(int(x), int(y)))
      screen.blit(rotated, rect.topleft)

      display_tag = (
          get_airline_name(f["callsign"], airline_db)
          if show_airline
          else f["model"]
      )
      txt1 = font.render(
          f"{display_tag} {f['callsign']}", True, COLOR_TEXT_PRIMARY
      )
      txt2 = font.render(
          f"{f['speed_kmh']} km/h | {f['alt_m']} mts", True, COLOR_TEXT_SECONDARY
      )
      screen.blit(txt1, (int(x) + 12, int(y) + 2))
      screen.blit(txt2, (int(x) + 12, int(y) + 16))

    # overlay
    mode_str = "AIRLINE NAME" if show_airline else "AIRCRAFT MODEL"
    info_str = (
        f"MODE: {mode_str} | RADAR: {target_radius_km}km | PLANES IN RAM:"
        f" {len(ram_cache)}"
    )
    txt_ui = font_ui.render(info_str, True, COLOR_TEXT_MUTED)
    screen.blit(txt_ui, (10, scr_h - 20))

    pygame.display.flip()

    for event in pygame.event.get():
      if event.type == pygame.QUIT:
        running = False
      elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
        mx, my = event.pos
        if math.hypot(mx - center_x, my - center_y) < 80:
          show_airline = not show_airline
      elif event.type == pygame.KEYDOWN:
        if event.key == pygame.K_F11:
          pygame.display.toggle_fullscreen()
        elif event.key == pygame.K_ESCAPE:
          running = False

    clock.tick(FPS)

  pygame.quit()


def parse_coordinates(coords_str):
  try:
    parts = coords_str.split(",")
    if len(parts) != 2:
      return None
    lat = float(parts[0].strip())
    lon = float(parts[1].strip())
    if -90 <= lat <= 90 and -180 <= lon <= 180:
      return lat, lon
  except ValueError:
    pass
  return None


def main_menu():
  while True:
    clear_screen()
    print(ASCII_BANNER)
    print("[ 1 ] - Get Started.")
    print("[ 2 ] - Instructions.")
    print("[ 3 ] - About the Project.")
    print("[ 0 ] - Exit.")
    print()

    choice = input("Select an option > ").strip()

    if choice == "1":
      coords_input = input(
          "\nEnter the coordinates in the following format: 07.2512, 05.1409\n> "
      ).strip()
      parsed = parse_coordinates(coords_input)

      if not parsed:
        input(
            "\nIncorrect format. Please try again. Press Enter to return to"
            " the main menu"
        )
        continue

      lat, lon = parsed

      range_input = input(
          "\nEnter the radar range in the following format: 250"
          " (kilometers)\n> "
      ).strip()
      try:
        radar_range = float(range_input)
        if radar_range <= 0:
          raise ValueError
      except ValueError:
        input(
            "\nIncorrect format. Please try again. Press Enter to return to"
            " the main menu"
        )
        continue

      # launch
      clear_screen()
      print("\n[+] Launching Mountain Radar...")
      run_radar_gui(lat, lon, radar_range)

    elif choice == "2":
      print(
          "\nTo get started, enter 1 in the main menu and follow the"
          " instructions"
      )
      print(
          "In the radar view, tap the centre to switch from the aircraft model"
          " to its airline."
      )
      input("\nPress Enter to return to the main menu")

    elif choice == "3":
      print("\nMountain Flight Radar v1.2 ")
      print("A Python programme for tracking flights and aircraft in your area.")
      print("GitHub: https://github.com/retroggen/mountain")
      print("Telegram: https://t.me/pelemu")
      input("\nPress Enter to return to the main menu")

    elif choice == "0":
      clear_screen()
      print("Exiting Mountain Flight Radar. Goodbye!")
      sys.exit(0)


if __name__ == "__main__":
  main_menu()
