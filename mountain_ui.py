"""Offline location picker and shared Pygame interface helpers."""
import json
import math
from pathlib import Path

import pygame

BG = (8, 12, 16)
PANEL = (12, 20, 26)
TEXT = (235, 243, 245)
MUTED = (113, 137, 147)
ACCENT = (255, 202, 58)
CYAN = (0, 220, 255)
ERROR = (255, 95, 105)


def write(screen, text, position, font, color=TEXT):
  screen.blit(font.render(str(text), True, color), position)


def paragraph(screen, text, position, width, font, color=MUTED):
  x, y = position
  line = ""
  for word in text.split():
    candidate = (line + " " + word).strip()
    if line and font.size(candidate)[0] > width:
      write(screen, line, (x, y), font, color)
      y += font.get_linesize()
      line = word
    else:
      line = candidate
  if line:
    write(screen, line, (x, y), font, color)
    y += font.get_linesize()
  return y


def button(screen, rect, label, font, primary=False):
  pygame.draw.rect(screen, ACCENT if primary else (23, 43, 48), rect, border_radius=4)
  image = font.render(label, True, BG if primary else TEXT)
  screen.blit(image, image.get_rect(center=rect.center))


class TextField:
  def __init__(self, text=""):
    self.text = text
    self.cursor = len(text)
    self.focused = False
    self.selected = False
    self.rect = pygame.Rect(0, 0, 1, 1)

  def set_text(self, text):
    self.text = str(text)
    self.cursor = len(self.text)
    self.selected = False

  def insert(self, text):
    text = "".join(char for char in text if char.isprintable())[:100]
    if self.selected:
      self.text = ""
      self.cursor = 0
    self.selected = False
    available = max(0, 100 - len(self.text))
    text = text[:available]
    self.text = self.text[:self.cursor] + text + self.text[self.cursor:]
    self.cursor += len(text)

  def handle(self, event):
    if not self.focused:
      return
    if event.type == pygame.TEXTINPUT:
      self.insert(event.text)
    elif event.type == pygame.KEYDOWN:
      modifiers = getattr(event, "mod", 0)
      if modifiers & (pygame.KMOD_CTRL | pygame.KMOD_META):
        if event.key == pygame.K_a:
          self.selected = True
        elif event.key == pygame.K_v:
          try:
            if not pygame.scrap.get_init():
              pygame.scrap.init()
            value = pygame.scrap.get(pygame.SCRAP_TEXT)
            if value:
              self.insert(value.decode("utf-8").rstrip("\x00"))
          except (pygame.error, UnicodeError):
            pass
        return
      if event.key in (pygame.K_BACKSPACE, pygame.K_DELETE) and self.selected:
        self.set_text("")
      elif event.key == pygame.K_BACKSPACE and self.cursor:
        self.text = self.text[:self.cursor - 1] + self.text[self.cursor:]
        self.cursor -= 1
      elif event.key == pygame.K_DELETE:
        self.text = self.text[:self.cursor] + self.text[self.cursor + 1:]
      elif event.key == pygame.K_LEFT:
        self.cursor = 0 if self.selected else max(0, self.cursor - 1)
      elif event.key == pygame.K_RIGHT:
        self.cursor = len(self.text) if self.selected else min(len(self.text), self.cursor + 1)
      elif event.key == pygame.K_HOME:
        self.cursor = 0
      elif event.key == pygame.K_END:
        self.cursor = len(self.text)
      self.selected = False

  def draw(self, screen, font):
    pygame.draw.rect(screen, BG, self.rect, border_radius=4)
    pygame.draw.rect(screen, CYAN if self.focused else (45, 70, 78),
                     self.rect, 1, border_radius=4)
    previous_clip = screen.get_clip()
    screen.set_clip(self.rect.inflate(-8, -6))
    cursor_width = font.size(self.text[:self.cursor])[0]
    offset = max(0, cursor_width - self.rect.width + 24)
    x, y = self.rect.left + 10 - offset, self.rect.centery - font.get_height() // 2
    if self.selected and self.focused:
      pygame.draw.rect(screen, (35, 70, 85),
                       (x, y, font.size(self.text)[0], font.get_linesize()))
    write(screen, self.text, (x, y), font)
    if self.focused and (pygame.time.get_ticks() // 500) % 2 == 0:
      caret = x + cursor_width
      pygame.draw.line(screen, CYAN, (caret, y), (caret, y + font.get_height()))
    screen.set_clip(previous_clip)


class MapView:
  def __init__(self, rect):
    self.rect = pygame.Rect(rect)
    self.lat = 0.0
    self.lon = 0.0
    self.zoom = 1.0
    self.cache_key = None
    self.cache = None

  @property
  def scale(self):
    return max(0.001, min(self.rect.width / 360.0, self.rect.height / 180.0)) * self.zoom

  def project(self, lat, lon):
    delta = (lon - self.lon + 180.0) % 360.0 - 180.0
    return (self.rect.centerx + delta * self.scale,
            self.rect.centery - (lat - self.lat) * self.scale)

  def coordinates(self, position):
    if not self.rect.collidepoint(position):
      return None
    lat = self.lat - (position[1] - self.rect.centery) / self.scale
    lon = self.lon + (position[0] - self.rect.centerx) / self.scale
    if not -90 <= lat <= 90:
      return None
    return lat, (lon + 180.0) % 360.0 - 180.0

  def constrain(self):
    limit = max(0.0, 90.0 - self.rect.height / (2 * self.scale))
    self.lat = max(-limit, min(limit, self.lat))
    self.lon = (self.lon + 180.0) % 360.0 - 180.0

  def pan(self, dx, dy):
    self.lon -= dx / self.scale
    self.lat += dy / self.scale
    self.constrain()

  def zoom_at(self, steps, position):
    if not self.rect.collidepoint(position):
      return
    anchor = self.coordinates(position)
    self.zoom = max(1.0, min(64.0, self.zoom * 1.5 ** max(-20, min(20, steps))))
    if anchor:
      self.lat = anchor[0] + (position[1] - self.rect.centery) / self.scale
      self.lon = anchor[1] - (position[0] - self.rect.centerx) / self.scale
    self.constrain()

  def focus(self, coordinates):
    self.lat, self.lon = coordinates
    self.zoom = max(8.0, self.zoom)
    self.constrain()


def load_world_map():
  try:
    return json.loads(Path(__file__).with_name("world_map.json").read_text(encoding="utf-8"))
  except (OSError, ValueError):
    return {"polygons": [], "places": [], "countries": []}


def draw_map(screen, view, data, font, selected):
  key = (view.rect.size, view.lat, view.lon, view.zoom)
  if view.cache_key != key:
    surface = pygame.Surface(view.rect.size)
    surface.fill((10, 24, 32))
    scale = view.scale
    cx, cy = view.rect.width // 2, view.rect.height // 2
    for polygon in data.get("polygons", []):
      for shift in (-360, 0, 360):
        points = [(round(cx + (lon - view.lon + shift) * scale),
                   round(cy - (lat - view.lat) * scale)) for lon, lat in polygon]
        bounds = pygame.Rect(min(x for x, _ in points), min(y for _, y in points),
                             max(x for x, _ in points) - min(x for x, _ in points) + 1,
                             max(y for _, y in points) - min(y for _, y in points) + 1)
        if surface.get_rect().colliderect(bounds):
          pygame.draw.polygon(surface, (20, 46, 42), points)
          pygame.draw.lines(surface, (37, 79, 67), True, points, 1)
    step = 60 if view.zoom < 2 else 30 if view.zoom < 4 else 10 if view.zoom < 8 else 5 if view.zoom < 16 else 2
    for lat in range(-90, 91, step):
      y = round(cy - (lat - view.lat) * scale)
      pygame.draw.line(surface, (19, 43, 49), (0, y), (view.rect.width, y))
    for lon in range(-540, 541, step):
      x = round(cx + (lon - view.lon) * scale)
      pygame.draw.line(surface, (19, 43, 49), (x, 0), (x, view.rect.height))
    labels = []
    if view.zoom >= 3:
      for country in data.get("countries", []):
        px, py = view.project(country["lat"], country["lon"])
        image = font.render(country["name"].upper(), True, (63, 103, 90))
        bounds = image.get_rect(center=(round(px - view.rect.x), round(py - view.rect.y)))
        if surface.get_rect().contains(bounds) and not any(bounds.colliderect(other) for other in labels):
          surface.blit(image, bounds)
          labels.append(bounds.inflate(10, 10))
    threshold = max(25000, 8_000_000 / view.zoom ** 1.6)
    for city in data.get("places", []):
      if city["population"] < threshold:
        continue
      px, py = view.project(city["lat"], city["lon"])
      position = (round(px - view.rect.x), round(py - view.rect.y))
      if not surface.get_rect().collidepoint(position):
        continue
      image = font.render(city["name"], True, (153, 184, 191))
      bounds = image.get_rect(topleft=(position[0] + 5, position[1] - 8))
      if surface.get_rect().contains(bounds) and not any(bounds.colliderect(other) for other in labels):
        pygame.draw.circle(surface, (104, 157, 158), position, 2)
        surface.blit(image, bounds)
        labels.append(bounds.inflate(8, 5))
    view.cache, view.cache_key = surface, key
  screen.blit(view.cache, view.rect)
  previous_clip = screen.get_clip()
  screen.set_clip(view.rect)
  if selected is not None:
    x, y = map(round, view.project(*selected))
    pygame.draw.circle(screen, ACCENT, (x, y), 9, 2)
    pygame.draw.line(screen, ACCENT, (x - 15, y), (x + 15, y))
    pygame.draw.line(screen, ACCENT, (x, y - 15), (x, y + 15))
  screen.set_clip(previous_clip)
  pygame.draw.rect(screen, (38, 67, 75), view.rect, 1)


def draw_help_overlay(screen, font, font_title):
  shade = pygame.Surface(screen.get_size(), pygame.SRCALPHA)
  shade.fill((0, 0, 0, 205))
  screen.blit(shade, (0, 0))
  width, height = screen.get_size()
  box = pygame.Rect(0, 0, min(620, width - 32), min(500, height - 32))
  box.center = screen.get_rect().center
  pygame.draw.rect(screen, PANEL, box, border_radius=8)
  pygame.draw.rect(screen, (42, 75, 82), box, 1, border_radius=8)
  x, y = box.left + 26, box.top + 24
  write(screen, "MOUNTAIN FLIGHT RADAR", (x, y), font_title, ACCENT)
  y += 58
  for heading, text in [
      ("CHOOSE A LOCATION", "Click the map or enter latitude and longitude in decimal degrees. Drag to move the map; use the wheel to zoom."),
      ("RADAR", "Wheel up: zoom in. Wheel down: zoom out. Click aircraft for details. Click the empty center to switch labels."),
      ("NAVIGATION", "Location button or Esc: choose another place. F11: fullscreen. F1: this help. Closing the window exits the app."),
      ("ABOUT", "Mountain Flight Radar by retroggen. github.com/retroggen/mountain. Offline map data: Natural Earth, public domain."),
  ]:
    write(screen, heading, (x, y), font, CYAN)
    y = paragraph(screen, text, (x, y + 22), box.width - 52, font) + 18
  close_rect = pygame.Rect(box.right - 126, box.bottom - 48, 100, 30)
  button(screen, close_rect, "Close", font)
  return close_rect


def picker_layout(size):
  width, height = size
  panel = pygame.Rect(width - 300, 0, 300, height)
  map_rect = pygame.Rect(20, 96, max(1, width - 340), max(1, height - 166))
  return {
      "panel": panel, "map": map_rect,
      "lat": pygame.Rect(panel.x + 22, 200, 256, 42),
      "lon": pygame.Rect(panel.x + 22, 286, 256, 42),
      "show": pygame.Rect(panel.x + 22, 350, 256, 34),
      "help": pygame.Rect(panel.x + 22, height - 126, 256, 34),
      "start": pygame.Rect(panel.x + 22, height - 76, 256, 46),
  }


def run_location_picker(parse_coordinates, initial_coordinates=None):
  pygame.init()
  screen = pygame.display.set_mode((1200, 800), pygame.RESIZABLE)
  pygame.display.set_caption("Mountain Flight Radar - Choose location")
  font = pygame.font.SysFont("consolas", 15)
  small = pygame.font.SysFont("consolas", 12)
  title = pygame.font.SysFont("consolas", 24, bold=True)
  fields = [TextField(), TextField()]
  layout = picker_layout(screen.get_size())
  view = MapView(layout["map"])
  selected = initial_coordinates
  if selected is not None:
    fields[0].set_text(f"{selected[0]:.6f}")
    fields[1].set_text(f"{selected[1]:.6f}")
    view.focus(selected)
  data = load_world_map()
  error = ""
  help_open = False
  help_close = None
  dragging = None
  moved = False
  clock = pygame.time.Clock()
  pygame.key.start_text_input()

  def coordinates():
    return parse_coordinates(f"{fields[0].text}, {fields[1].text}")

  try:
    while True:
      layout = picker_layout(screen.get_size())
      view.rect = layout["map"]
      view.constrain()
      fields[0].rect, fields[1].rect = layout["lat"], layout["lon"]
      screen.fill(BG)
      write(screen, "MOUNTAIN", (22, 22), title, ACCENT)
      write(screen, "Choose the center of your radar", (22, 58), font, MUTED)
      draw_map(screen, view, data, small, selected)
      width, height = screen.get_size()
      write(screen, "Click to select  |  Drag to move  |  Wheel to zoom", (22, height - 53), small)
      write(screen, "Map: Natural Earth (public domain)", (22, height - 30), small, MUTED)
      panel = layout["panel"]
      pygame.draw.rect(screen, PANEL, panel)
      x = panel.left + 22
      write(screen, "RADAR LOCATION", (x, 32), font, CYAN)
      paragraph(screen, "Select a point on the map, or enter decimal coordinates below.",
                (x, 78), 256, font)
      write(screen, "LATITUDE  (-90 to 90)", (x, 174), small)
      write(screen, "LONGITUDE  (-180 to 180)", (x, 260), small)
      for field in fields:
        field.draw(screen, font)
      button(screen, layout["show"], "Show point on map", small)
      if error:
        paragraph(screen, error, (x, 406), 256, small, ERROR)
      elif not data.get("polygons"):
        paragraph(screen, "Map data unavailable. You can still enter coordinates.", (x, 406), 256, small, ERROR)
      else:
        paragraph(screen, "Radar starts at 250 km. Adjust its radius with the mouse wheel.", (x, 406), 256, small)
      button(screen, layout["help"], "Help / About", small)
      button(screen, layout["start"], "Start radar", font, True)
      if help_open:
        help_close = draw_help_overlay(screen, small, title)
      pygame.display.flip()

      for event in pygame.event.get():
        if event.type == pygame.QUIT:
          return None
        if event.type == pygame.VIDEORESIZE:
          screen = pygame.display.set_mode((max(900, event.w), max(600, event.h)), pygame.RESIZABLE)
          dragging = None
          continue
        if event.type == pygame.KEYDOWN and event.key == pygame.K_F11:
          pygame.display.toggle_fullscreen()
          continue
        if help_open:
          if ((event.type == pygame.KEYDOWN and event.key in (pygame.K_ESCAPE, pygame.K_F1))
              or (event.type == pygame.MOUSEBUTTONDOWN and event.button == 1
                  and help_close is not None and help_close.collidepoint(event.pos))):
            help_open = False
          continue
        if event.type == pygame.KEYDOWN and event.key in (pygame.K_ESCAPE, pygame.K_F1):
          if event.key == pygame.K_ESCAPE:
            return None
          help_open = True
          continue
        if event.type == pygame.KEYDOWN and event.key == pygame.K_TAB:
          index = 1 if fields[0].focused else 0
          for i, field in enumerate(fields):
            field.focused = i == index
          pygame.key.set_text_input_rect(fields[index].rect)
          continue
        start_requested = event.type == pygame.KEYDOWN and event.key in (pygame.K_RETURN, pygame.K_KP_ENTER)
        show_requested = False
        if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
          for field in fields:
            field.focused = field.rect.collidepoint(event.pos)
            if field.focused:
              field.cursor = len(field.text)
              pygame.key.set_text_input_rect(field.rect)
          if layout["map"].collidepoint(event.pos):
            dragging = event.pos
            moved = False
          elif layout["help"].collidepoint(event.pos):
            help_open = True
          start_requested = layout["start"].collidepoint(event.pos)
          show_requested = layout["show"].collidepoint(event.pos)
        elif event.type == pygame.MOUSEMOTION and dragging is not None:
          dx, dy = event.pos[0] - dragging[0], event.pos[1] - dragging[1]
          if moved or math.hypot(dx, dy) > 5:
            view.pan(dx, dy)
            dragging = event.pos
            moved = True
        elif event.type == pygame.MOUSEBUTTONUP and event.button == 1 and dragging is not None:
          if not moved:
            point = view.coordinates(event.pos)
            if point is not None:
              selected = point
              fields[0].set_text(f"{point[0]:.6f}")
              fields[1].set_text(f"{point[1]:.6f}")
              error = ""
          dragging = None
        elif event.type == pygame.MOUSEWHEEL:
          view.zoom_at(event.y, pygame.mouse.get_pos())
        if start_requested or show_requested:
          parsed = coordinates()
          if parsed is None:
            error = "Enter a valid latitude and longitude using decimal points."
          elif start_requested:
            return parsed
          else:
            selected = parsed
            view.focus(parsed)
            error = ""
        for field in fields:
          field.handle(event)
      clock.tick(60)
  finally:
    pygame.key.stop_text_input()
    pygame.quit()
