import csv
import io
import math
import os
import queue
import re
import sys
import threading
import time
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
MAX_RETRY_INTERVAL_MS = 30000
PLANE_TTL_MS = 35000
PLANE_FADE_MS = 2000
EARTH_RADIUS_KM = 6371.0
MIN_RADAR_RANGE_KM = 1.0
MAX_RADAR_RANGE_KM = 1000.0
CLUSTER_DIST_PX = 45
FPS = 60
AIRCRAFT_HIT_RADIUS_PX = 24

COLOR_BG = (8, 12, 16)
COLOR_HUD_GRID = (0, 60, 40)
COLOR_HUD_CROSS = (0, 100, 60)
COLOR_LINE = (255, 45, 85)
COLOR_PLANE = (57, 255, 20)
COLOR_DYING = (255, 30, 30)
COLOR_TEXT_PRIMARY = (255, 255, 255)
COLOR_TEXT_SECONDARY = (0, 220, 255)
COLOR_TEXT_MUTED = (100, 120, 130)
COLOR_SELECTED = (255, 202, 58)
COLOR_PANEL = (12, 20, 26)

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


def get_radar_bounds(my_lat, my_lon, radius_km):
  angular_radius = radius_km / EARTH_RADIUS_KM
  lat_delta = math.degrees(angular_radius)
  lat_min = max(-90.0, my_lat - lat_delta)
  lat_max = min(90.0, my_lat + lat_delta)

  if lat_min == -90.0 or lat_max == 90.0:
    longitude_ranges = [(-180.0, 180.0)]
  else:
    lon_delta = math.degrees(math.asin(min(
        1.0, math.sin(angular_radius) / math.cos(math.radians(my_lat))
    )))
    lon_min, lon_max = my_lon - lon_delta, my_lon + lon_delta
    if lon_min < -180.0:
      longitude_ranges = [(lon_min + 360.0, 180.0), (-180.0, lon_max)]
    elif lon_max > 180.0:
      longitude_ranges = [(lon_min, 180.0), (-180.0, lon_max - 360.0)]
    else:
      longitude_ranges = [(lon_min, lon_max)]

  return [(lat_max, lat_min, west, east)
          for west, east in longitude_ranges]


def fetch_fr24_data(my_lat, my_lon, target_radius_km):

  headers = {
      "User-Agent": (
          "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
      ),
      "Accept": "application/json",
  }

  try:
    fresh_flights = []
    for bounds in get_radar_bounds(my_lat, my_lon, target_radius_km):
      bounds_str = ",".join(f"{value:.6f}" for value in bounds)
      url = f"https://data-cloud.flightradar24.com/zones/fcgi/feed.js?bounds={bounds_str}&faa=1&satellite=1&mlat=1&flarm=1&adsb=1&gnd=1&air=1&vehicles=0&estimated=1&maxage=14400&gliders=0"
      resp = requests.get(url, headers=headers, timeout=4)
      if resp.status_code != 200:
        return None
      data = resp.json()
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


def publish_latest(updates, value):
  try:
    updates.put_nowait(value)
  except queue.Full:
    try:
      updates.get_nowait()
    except queue.Empty:
      pass
    updates.put_nowait(value)


def poll_flights(my_lat, my_lon, radius_km, updates, stop_event):
  normal_delay = UPDATE_INTERVAL_MS / 1000.0
  retry_delay = normal_delay
  while not stop_event.is_set():
    fresh_data = fetch_fr24_data(my_lat, my_lon, radius_km)
    if stop_event.is_set():
      return
    if fresh_data is None:
      delay = retry_delay
      retry_delay = min(retry_delay * 2, MAX_RETRY_INTERVAL_MS / 1000.0)
    else:
      publish_latest(updates, (time.monotonic() * 1000.0, fresh_data))
      retry_delay = normal_delay
      delay = normal_delay
    if stop_event.wait(delay):
      return


def load_airlines_in_background(updates, stop_event):
  airline_db = load_icao_database()
  if not stop_event.is_set():
    publish_latest(updates, airline_db)


def update_tracks(ram_cache, fresh_data, seen_at):
  for flight in fresh_data:
    ram_cache[flight["callsign"]] = dict(
        flight, last_seen=seen_at, dying=False
    )


def expire_tracks(ram_cache, now):
  for key, plane in list(ram_cache.items()):
    expires_at = plane["last_seen"] + PLANE_TTL_MS
    if now >= expires_at and not plane["dying"]:
      plane["dying"] = True
      plane["death_start"] = expires_at
    if plane["dying"] and now - plane["death_start"] >= PLANE_FADE_MS:
      del ram_cache[key]


def radar_offset_km(my_lat, my_lon, lat, lon):
  # Great-circle distance and bearing preserve the scale at every latitude.
  center_lat, plane_lat = math.radians(my_lat), math.radians(lat)
  delta_lon = math.radians((lon - my_lon + 180.0) % 360.0 - 180.0)
  east = math.cos(plane_lat) * math.sin(delta_lon)
  north = (math.cos(center_lat) * math.sin(plane_lat)
           - math.sin(center_lat) * math.cos(plane_lat) * math.cos(delta_lon))
  dot = (math.sin(center_lat) * math.sin(plane_lat)
         + math.cos(center_lat) * math.cos(plane_lat) * math.cos(delta_lon))
  distance = EARTH_RADIUS_KM * math.atan2(math.hypot(east, north), dot)
  bearing = math.atan2(east, north)
  return distance * math.sin(bearing), distance * math.cos(bearing)


def get_radar_layout(width, height):
  panel_width = min(300, width // 3)
  radar_rect = pygame.Rect(0, 0, width - panel_width, height)
  panel_rect = pygame.Rect(radar_rect.right, 0, panel_width, height)
  return radar_rect, panel_rect


def pick_aircraft(planes, position):
  if not planes:
    return None
  nearest = min(planes, key=lambda plane: math.hypot(
      plane["sx"] - position[0], plane["sy"] - position[1]
  ))
  if math.hypot(nearest["sx"] - position[0],
                nearest["sy"] - position[1]) <= AIRCRAFT_HIT_RADIUS_PX:
    return nearest["data"]["callsign"]
  return None


def wrap_panel_text(text, font, max_width):
  lines = [""]
  for word in str(text).split():
    candidate = (lines[-1] + " " + word).strip()
    if font.size(candidate)[0] <= max_width:
      lines[-1] = candidate
      continue
    if lines[-1]:
      lines.append("")
    for character in word:
      if lines[-1] and font.size(lines[-1] + character)[0] > max_width:
        lines.append("")
      lines[-1] += character
  return lines


def draw_aircraft_panel(screen, panel_rect, plane, airline_db,
                        my_lat, my_lon, font, font_ui, font_title):
  previous_clip = screen.get_clip()
  screen.set_clip(panel_rect)
  pygame.draw.rect(screen, COLOR_PANEL, panel_rect)
  pygame.draw.line(screen, COLOR_HUD_CROSS, panel_rect.topleft,
                   panel_rect.bottomleft, 1)
  padding = min(18, max(8, panel_rect.width // 12))
  x = panel_rect.left + padding
  width = max(1, panel_rect.width - 2 * padding)

  def text(value, y, color=COLOR_TEXT_PRIMARY, face=font):
    for line in wrap_panel_text(value, face, width):
      screen.blit(face.render(line, True, color), (x, y))
      y += face.get_linesize()
    return y

  close_rect = None
  try:
    text("FLIGHT DETAILS", 20, COLOR_TEXT_MUTED, font_ui)
    if plane is None:
      y = text("No aircraft selected", 70)
      text("Click an aircraft on the radar to inspect its flight data.",
           y + 16, COLOR_TEXT_MUTED, font_ui)
    else:
      close_rect = pygame.Rect(panel_rect.right - 34, 14, 22, 22)
      close_label = font.render("X", True, COLOR_TEXT_MUTED)
      screen.blit(close_label, close_label.get_rect(center=close_rect.center))
      y = text(plane["callsign"], 58, COLOR_SELECTED, font_title)
      fading = plane.get("dying", False)
      y = text("SIGNAL LOST" if fading else "TRACKING", y + 7,
               COLOR_DYING if fading else COLOR_PLANE, font_ui)
      distance = math.hypot(*radar_offset_km(
          my_lat, my_lon, plane["lat"], plane["lon"]
      ))
      fields = [
          ("AIRLINE", get_airline_name(plane["callsign"], airline_db)),
          ("AIRCRAFT", plane["model"]),
          ("SPEED", f"{plane['speed_kmh']} km/h"),
          ("ALTITUDE", f"{plane['alt_m']} m"),
          ("DISTANCE", f"{distance:.1f} km"),
          ("POSITION", f"{plane['lat']:.4f}, {plane['lon']:.4f}"),
      ]
      y += 26
      for label, value in fields:
        y = text(label, y, COLOR_TEXT_MUTED, font_ui)
        y = text(value, y + 3) + 16
      if y + 55 < panel_rect.height:
        text("Click empty radar space to clear the selection.",
             panel_rect.bottom - 48, COLOR_TEXT_MUTED, font_ui)
  finally:
    screen.set_clip(previous_clip)
  return close_rect


def run_radar_gui(my_lat, my_lon, target_radius_km):
  target_radius_km = parse_radar_range(target_radius_km)
  if target_radius_km is None:
    raise ValueError("Radar range must be between 1 and 1000 kilometers")
  pygame.init()
  screen = pygame.display.set_mode((1200, 800), pygame.RESIZABLE)
  pygame.display.set_caption(
      f"Mountain Flight Radar [{my_lat}, {my_lon}] - {target_radius_km}km"
  )

  font = pygame.font.SysFont("consolas", 13, bold=True)
  font_ui = pygame.font.SysFont("consolas", 12)
  font_title = pygame.font.SysFont("consolas", 22, bold=True)

  airline_db = LOCAL_AIRLINE_MAP.copy()
  ram_cache = {}
  show_airline = False
  selected_callsign = None
  running = True
  clock = pygame.time.Clock()
  stop_event = threading.Event()
  flight_updates = queue.Queue(maxsize=1)
  airline_updates = queue.Queue(maxsize=1)
  workers = [
      threading.Thread(target=poll_flights,
                       args=(my_lat, my_lon, target_radius_km,
                             flight_updates, stop_event), daemon=True),
      threading.Thread(target=load_airlines_in_background,
                       args=(airline_updates, stop_event), daemon=True),
  ]

  try:
    for worker in workers:
      worker.start()
    while running:
      now = time.monotonic() * 1000.0
      scr_w, scr_h = screen.get_size()
      radar_rect, panel_rect = get_radar_layout(scr_w, scr_h)
      center_x, center_y = radar_rect.center
      min_dim = min(radar_rect.size)

      max_r = max(1, min_dim // 2 - 20)
      scale = max_r / target_radius_km

      screen.fill(COLOR_BG)
      screen.set_clip(radar_rect)

      # grid rendering
      for step in [0.25, 0.5, 0.75, 1.0]:
        pygame.draw.circle(
            screen, COLOR_HUD_GRID, (center_x, center_y), int(max_r * step), 1
        )
      pygame.draw.line(screen, COLOR_HUD_CROSS, (0, center_y),
                       (radar_rect.right, center_y), 1)
      pygame.draw.line(screen, COLOR_HUD_CROSS, (center_x, 0), (center_x, scr_h), 1)
      pygame.draw.circle(screen, (255, 255, 255), (center_x, center_y), 4)
      pygame.draw.circle(screen, COLOR_PLANE, (center_x, center_y), 8, 1)

      # Workers only publish data; all cache and Pygame changes stay here.
      try:
        seen_at, fresh_data = flight_updates.get_nowait()
      except queue.Empty:
        pass
      else:
        update_tracks(ram_cache, fresh_data, seen_at)
      try:
        airline_db = airline_updates.get_nowait()
      except queue.Empty:
        pass
      expire_tracks(ram_cache, now)
      selected_plane = ram_cache.get(selected_callsign)
      if selected_plane is not None:
        distance = math.hypot(*radar_offset_km(
            my_lat, my_lon, selected_plane["lat"], selected_plane["lon"]
        ))
        if distance > target_radius_km:
          selected_plane = None
      if selected_plane is None:
        selected_callsign = None

      drawable = []
      for f in ram_cache.values():
        if f.get("dying"):
          elapsed = now - f["death_start"]
          if (elapsed // 300) % 2 != 0:
            continue

        east_km, north_km = radar_offset_km(
            my_lat, my_lon, f["lat"], f["lon"]
        )
        if math.hypot(east_km, north_km) > target_radius_km:
          continue
        sx = center_x + east_km * scale
        sy = center_y - north_km * scale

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
        if neighbors < 3 or p1["data"]["callsign"] == selected_callsign:
          filtered.append(p1)

      # rendering
      for p in filtered:
        f = p["data"]
        x, y = p["sx"], p["sy"]
        selected = f["callsign"] == selected_callsign
        color = (COLOR_DYING if p["dying"] else
                 COLOR_SELECTED if selected else COLOR_PLANE)
        if selected:
          pygame.draw.circle(screen, COLOR_SELECTED, (int(x), int(y)), 18, 2)

        pygame.draw.line(
            screen, COLOR_SELECTED if selected else COLOR_LINE,
            (center_x, center_y), (int(x), int(y)), 1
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

      screen.set_clip(None)
      close_rect = draw_aircraft_panel(
          screen, panel_rect, selected_plane, airline_db,
          my_lat, my_lon, font, font_ui, font_title
      )
      pygame.display.flip()

      for event in pygame.event.get():
        if event.type == pygame.QUIT:
          running = False
        elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
          mx, my = event.pos
          if close_rect is not None and close_rect.collidepoint(event.pos):
            selected_callsign = None
          elif radar_rect.collidepoint(event.pos):
            clicked_callsign = pick_aircraft(filtered, event.pos)
            if clicked_callsign is not None:
              selected_callsign = clicked_callsign
            elif math.hypot(mx - center_x, my - center_y) < 80:
              show_airline = not show_airline
            else:
              selected_callsign = None
        elif event.type == pygame.KEYDOWN:
          if event.key == pygame.K_F11:
            pygame.display.toggle_fullscreen()
          elif event.key == pygame.K_ESCAPE:
            running = False

      clock.tick(FPS)

  finally:
    stop_event.set()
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


def parse_radar_range(value):
  try:
    radius = float(value)
  except (TypeError, ValueError, OverflowError):
    return None
  if (math.isfinite(radius)
      and MIN_RADAR_RANGE_KM <= radius <= MAX_RADAR_RANGE_KM):
    return radius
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
          "\nEnter the radar range from 1 to 1000 kilometers"
          " (for example, 250)\n> "
      ).strip()
      radar_range = parse_radar_range(range_input)
      if radar_range is None:
        input(
            "\nEnter a finite number from 1 to 1000. Press Enter to return to"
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
      print("Click an aircraft to highlight it and open its flight details.")
      print("Click empty radar space or the card's X to clear the selection.")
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
