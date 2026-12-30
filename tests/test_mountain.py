import math
import os
from contextlib import ExitStack
from pathlib import Path
import queue
import sys
import threading
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch
from urllib.parse import parse_qs, urlparse

os.environ['PYGAME_HIDE_SUPPORT_PROMPT'] = '1'
os.environ['SDL_VIDEODRIVER'] = 'dummy'
os.environ['SDL_AUDIODRIVER'] = 'dummy'
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import mountain


def flight(callsign='TEST1', lat=0.0, lon=1.0):
    return dict(callsign=callsign, lat=lat, lon=lon, heading=90,
                alt_m=1000, speed_kmh=250, model='TEST')


class StopAfterWaits:
    def __init__(self, count):
        self.count = count
        self.delays = []
        self.stopped = False

    def is_set(self):
        return self.stopped

    def wait(self, timeout):
        self.delays.append(timeout)
        self.stopped = len(self.delays) >= self.count
        return self.stopped


class RangeTests(unittest.TestCase):
    def test_accepts_finite_values_in_range(self):
        for value, expected in [('1', 1.0), (' 250.5 ', 250.5), ('1000', 1000.0)]:
            with self.subTest(value=value):
                self.assertEqual(mountain.parse_radar_range(value), expected)

    def test_rejects_invalid_and_unusable_values(self):
        for value in ['nan', 'inf', '-inf', '0', '-1', '0.1', '1001',
                      '1e999', '5e-324', 'oops', '', None, 10 ** 400]:
            with self.subTest(value=str(value)):
                self.assertIsNone(mountain.parse_radar_range(value))

    def test_gui_rejects_invalid_range_before_initializing(self):
        with patch.object(mountain.pygame, 'init') as initialize:
            with self.assertRaises(ValueError):
                mountain.run_radar_gui(0, 0, float('nan'))
            initialize.assert_not_called()


class TrackTests(unittest.TestCase):
    def test_offline_track_expires_and_then_disappears(self):
        cache = {}
        mountain.update_tracks(cache, [flight()], 1000)
        mountain.expire_tracks(cache, 35999)
        self.assertFalse(cache['TEST1']['dying'])
        mountain.expire_tracks(cache, 36000)
        self.assertTrue(cache['TEST1']['dying'])
        mountain.expire_tracks(cache, 38000)
        self.assertEqual(cache, {})

    def test_long_pause_does_not_restart_the_fade(self):
        cache = {}
        mountain.update_tracks(cache, [flight()], 1000)
        mountain.expire_tracks(cache, 80000)
        self.assertEqual(cache, {})

    def test_new_observation_revives_a_fading_track(self):
        cache = {}
        original = flight()
        mountain.update_tracks(cache, [original], 1000)
        mountain.expire_tracks(cache, 36000)
        mountain.update_tracks(cache, [flight(lon=0.5)], 37000)
        mountain.expire_tracks(cache, 38000)
        self.assertFalse(cache['TEST1']['dying'])
        self.assertEqual(cache['TEST1']['lon'], 0.5)
        self.assertNotIn('last_seen', original)


class PollingTests(unittest.TestCase):
    def test_failures_wait_and_back_off_to_a_cap(self):
        stop = StopAfterWaits(6)
        updates = queue.Queue(maxsize=1)
        with patch.object(mountain, 'fetch_fr24_data', return_value=None) as fetch:
            mountain.poll_flights(0, 0, 250, updates, stop)
        self.assertEqual(stop.delays, [3, 6, 12, 24, 30, 30])
        self.assertEqual(fetch.call_count, 6)
        self.assertTrue(updates.empty())

    def test_success_resets_retry_delay_and_publishes_empty_feed(self):
        stop = StopAfterWaits(4)
        updates = queue.Queue(maxsize=1)
        with patch.object(mountain, 'fetch_fr24_data', side_effect=[None, None, [], None]):
            with patch.object(mountain.time, 'monotonic', return_value=12.0):
                mountain.poll_flights(0, 0, 250, updates, stop)
        self.assertEqual(stop.delays, [3, 6, 3, 3])
        self.assertEqual(updates.get_nowait(), (12000.0, []))

    def test_pending_updates_keep_only_the_latest_observation(self):
        updates = queue.Queue(maxsize=1)
        stop = StopAfterWaits(2)
        with patch.object(mountain, 'fetch_fr24_data', side_effect=[[flight('OLD')], [flight('NEW')]]):
            mountain.poll_flights(0, 0, 250, updates, stop)
        _, flights = updates.get_nowait()
        self.assertEqual([item['callsign'] for item in flights], ['NEW'])
        self.assertTrue(updates.empty())

    def test_cancellation_before_start_skips_the_network(self):
        stop = threading.Event()
        stop.set()
        with patch.object(mountain, 'fetch_fr24_data') as fetch:
            mountain.poll_flights(0, 0, 250, queue.Queue(), stop)
        fetch.assert_not_called()

    def test_cancellation_during_fetch_discards_the_result(self):
        stop = threading.Event()
        updates = queue.Queue()
        def fetch(*args):
            stop.set()
            return [flight()]
        with patch.object(mountain, 'fetch_fr24_data', side_effect=fetch):
            mountain.poll_flights(0, 0, 250, updates, stop)
        self.assertTrue(updates.empty())


class GeographyTests(unittest.TestCase):
    def test_center_and_cardinal_directions(self):
        self.assertEqual(mountain.radar_offset_km(0, 0, 0, 0), (0.0, 0.0))
        for lat, lon, expected_east, expected_north in [
            (0, 1, 111.195, 0), (0, -1, -111.195, 0),
            (1, 0, 0, 111.195), (-1, 0, 0, -111.195),
        ]:
            with self.subTest(lat=lat, lon=lon):
                east, north = mountain.radar_offset_km(0, 0, lat, lon)
                self.assertAlmostEqual(east, expected_east, places=2)
                self.assertAlmostEqual(north, expected_north, places=2)

    def test_longitude_distance_accounts_for_latitude(self):
        equator = math.hypot(*mountain.radar_offset_km(0, 0, 0, 1))
        high_latitude = math.hypot(*mountain.radar_offset_km(60, 0, 60, 1))
        self.assertAlmostEqual(high_latitude, 55.597, places=2)
        self.assertAlmostEqual(equator / high_latitude, 2.0, places=3)

    def test_dateline_uses_the_short_distance(self):
        east, north = mountain.radar_offset_km(0, 179, 0, -179)
        self.assertAlmostEqual(east, 222.390, places=2)
        self.assertAlmostEqual(north, 0.0, places=5)

    def test_projection_stays_finite_at_both_poles(self):
        for pole in [-90, 90]:
            east, north = mountain.radar_offset_km(pole, 0, pole * 89 / 90, 90)
            self.assertTrue(math.isfinite(east) and math.isfinite(north))
            self.assertAlmostEqual(math.hypot(east, north), 111.195, places=2)

    def test_bounds_grow_with_the_selected_range(self):
        small = mountain.get_radar_bounds(60, 0, 250)[0]
        large = mountain.get_radar_bounds(60, 0, 1000)[0]
        self.assertGreater(large[0], small[0])
        self.assertLess(large[1], small[1])
        self.assertLess(large[2], small[2])
        self.assertGreater(large[3], small[3])

    def test_bounds_wrap_at_dateline_and_cover_polar_caps(self):
        for longitude in [-179, 179]:
            bounds = mountain.get_radar_bounds(0, longitude, 250)
            self.assertEqual(len(bounds), 2)
            for north, south, west, east in bounds:
                self.assertTrue(-90 <= south <= north <= 90)
                self.assertTrue(-180 <= west <= east <= 180)
        self.assertEqual(mountain.get_radar_bounds(89, 0, 250)[0][2:], (-180.0, 180.0))

    def test_fetch_requests_both_sides_of_the_dateline(self):
        response = Mock(status_code=200)
        response.json.return_value = {}
        with patch.object(mountain.requests, 'get', return_value=response) as get:
            self.assertEqual(mountain.fetch_fr24_data(0, 179, 250), [])
        self.assertEqual(get.call_count, 2)
        for call in get.call_args_list:
            bounds = parse_qs(urlparse(call.args[0]).query)['bounds'][0]
            north, south, west, east = map(float, bounds.split(','))
            self.assertTrue(-90 <= south <= north <= 90)
            self.assertTrue(-180 <= west <= east <= 180)


class GuiTests(unittest.TestCase):
    def test_quit_is_processed_while_both_network_workers_are_blocked(self):
        release = threading.Event()
        flight_started = threading.Event()
        airline_started = threading.Event()
        flight_finished = threading.Event()
        airline_finished = threading.Event()

        def fetch(*args):
            flight_started.set()
            release.wait(5)
            flight_finished.set()
            return []

        def airlines():
            airline_started.set()
            release.wait(5)
            airline_finished.set()
            return {}

        def events():
            self.assertTrue(flight_started.wait(1))
            self.assertTrue(airline_started.wait(1))
            self.assertFalse(release.is_set())
            return [mountain.pygame.event.Event(mountain.pygame.QUIT)]

        try:
            with patch.object(mountain, 'fetch_fr24_data', side_effect=fetch):
                with patch.object(mountain, 'load_icao_database', side_effect=airlines):
                    with patch.object(mountain.pygame.event, 'get', side_effect=events):
                        mountain.run_radar_gui(0, 0, 250)
            self.assertFalse(release.is_set())
        finally:
            release.set()
            self.assertTrue(flight_finished.wait(1))
            self.assertTrue(airline_finished.wait(1))

    def run_one_frame(self, flights, seen_at=1000, now=1000, event=None):
        workers = []
        def start_immediately(target, args, daemon):
            self.assertTrue(daemon)
            workers.append(args[-1])
            return SimpleNamespace(start=lambda: target(*args))
        def publish(lat, lon, radius, updates, stop_event):
            updates.put((seen_at, flights))
        if event is None:
            event = mountain.pygame.event.Event(mountain.pygame.QUIT)
        with patch.object(mountain.threading, 'Thread', side_effect=start_immediately):
            with patch.object(mountain, 'poll_flights', side_effect=publish):
                with patch.object(mountain, 'load_airlines_in_background'):
                    with patch.object(mountain.time, 'monotonic', return_value=now / 1000):
                        with patch.object(mountain.pygame.event, 'get', return_value=[event]):
                            with patch.object(mountain.pygame.transform, 'rotate', wraps=mountain.pygame.transform.rotate) as rotate:
                                mountain.run_radar_gui(0, 0, 250)
        self.assertTrue(all(stop.is_set() for stop in workers))
        return rotate.call_count

    def test_gui_draws_inside_aircraft_and_filters_outside_aircraft(self):
        count = self.run_one_frame([flight('INSIDE', lon=1), flight('OUTSIDE', lon=3)])
        self.assertEqual(count, 1)

    def test_gui_expires_aircraft_without_a_fresh_network_update(self):
        self.assertEqual(self.run_one_frame([flight()], seen_at=1000, now=80000), 0)

    def test_escape_closes_the_radar_and_signals_workers(self):
        event = mountain.pygame.event.Event(mountain.pygame.KEYDOWN, key=mountain.pygame.K_ESCAPE)
        self.assertEqual(self.run_one_frame([], event=event), 0)


class SelectionTests(unittest.TestCase):
    def click(self, position):
        return mountain.pygame.event.Event(
            mountain.pygame.MOUSEBUTTONDOWN, button=1, pos=position
        )

    def aircraft_position(self, item, size=(1200, 800)):
        radar_rect, _ = mountain.get_radar_layout(*size)
        scale = max(1, min(radar_rect.size) // 2 - 20) / 250
        east, north = mountain.radar_offset_km(0, 0, item['lat'], item['lon'])
        return (round(radar_rect.centerx + east * scale),
                round(radar_rect.centery - north * scale))

    def run_frames(self, flights, event_batches, updates=None, times=None,
                   size=(1200, 800), screenshot=None, screenshot_frame=1):
        states, icons = [], []
        updates = updates or {}
        times = times or [1000 + 100 * i for i in range(len(event_batches))]
        pending = []
        original_panel = mountain.draw_aircraft_panel
        original_set_mode = mountain.pygame.display.set_mode

        def start_immediately(target, args, daemon):
            return SimpleNamespace(start=lambda: target(*args))

        def publish(lat, lon, radius, queue, stop):
            pending.append(queue)
            queue.put((times[0], flights))

        def panel(screen, rectangle, selected, *args):
            result = original_panel(screen, rectangle, selected, *args)
            states.append(dict(selected) if selected else None)
            icons.append(rotate.call_count - sum(icons))
            if screenshot is not None and len(states) - 1 == screenshot_frame:
                mountain.pygame.image.save(screen, str(screenshot))
            return result

        def events():
            index = len(states) - 1
            if index in updates:
                pending[0].put_nowait((times[index + 1], updates[index]))
            batch = list(event_batches[index])
            if index == len(event_batches) - 1:
                batch.append(mountain.pygame.event.Event(mountain.pygame.QUIT))
            return batch

        with ExitStack() as stack:
            stack.enter_context(patch.object(mountain.threading, 'Thread', side_effect=start_immediately))
            stack.enter_context(patch.object(mountain, 'poll_flights', side_effect=publish))
            stack.enter_context(patch.object(mountain, 'load_airlines_in_background'))
            stack.enter_context(patch.object(mountain.time, 'monotonic', side_effect=lambda: times[len(states)] / 1000))
            stack.enter_context(patch.object(mountain.pygame.event, 'get', side_effect=events))
            stack.enter_context(patch.object(mountain, 'draw_aircraft_panel', side_effect=panel))
            stack.enter_context(patch.object(mountain.pygame.display, 'set_mode', side_effect=lambda *args: original_set_mode(size)))
            rotate = stack.enter_context(patch.object(mountain.pygame.transform, 'rotate', wraps=mountain.pygame.transform.rotate))
            mountain.run_radar_gui(0, 0, 250)
        return states, icons

    def test_hit_testing_picks_nearest_visible_aircraft(self):
        planes = [dict(data=flight('A'), sx=100, sy=100),
                  dict(data=flight('B'), sx=120, sy=100)]
        self.assertEqual(mountain.pick_aircraft(planes, (117, 100)), 'B')
        self.assertEqual(mountain.pick_aircraft(planes, (100, 124)), 'A')
        self.assertIsNone(mountain.pick_aircraft(planes, (100, 125)))
        self.assertIsNone(mountain.pick_aircraft([], (100, 100)))

    def test_clicking_aircraft_opens_its_card(self):
        item = flight('KZR901')
        states, _ = self.run_frames([item], [[self.click(self.aircraft_position(item))], []])
        self.assertIsNone(states[0])
        self.assertEqual(states[1]['callsign'], 'KZR901')

    def test_empty_radar_click_clears_selection(self):
        item = flight()
        states, _ = self.run_frames([item], [
            [self.click(self.aircraft_position(item))], [self.click((50, 50))], []
        ])
        self.assertEqual(states[1]['callsign'], item['callsign'])
        self.assertIsNone(states[2])

    def test_card_close_button_clears_selection(self):
        item = flight()
        states, _ = self.run_frames([item], [
            [self.click(self.aircraft_position(item))], [self.click((1177, 25))], []
        ])
        self.assertIsNone(states[2])

    def test_sidebar_click_preserves_selection(self):
        item = flight()
        states, _ = self.run_frames([item], [
            [self.click(self.aircraft_position(item))], [self.click((1000, 250))], []
        ])
        self.assertEqual(states[2]['callsign'], item['callsign'])

    def test_card_refreshes_data_for_the_selected_callsign(self):
        item = flight()
        changed = dict(item, speed_kmh=700, alt_m=9000, lon=1.1)
        states, _ = self.run_frames([item], [
            [self.click(self.aircraft_position(item))], [], []
        ], updates={1: [changed]})
        self.assertEqual(states[2]['speed_kmh'], 700)
        self.assertEqual(states[2]['alt_m'], 9000)
        self.assertEqual(states[2]['lon'], 1.1)

    def test_card_shows_lost_signal_then_clears_when_track_expires(self):
        item = flight()
        states, _ = self.run_frames([item], [
            [self.click(self.aircraft_position(item))], [], [], []
        ], times=[1000, 1100, 37000, 39000])
        self.assertTrue(states[2]['dying'])
        self.assertIsNone(states[3])

    def test_selection_clears_when_aircraft_leaves_the_radius(self):
        item = flight()
        states, _ = self.run_frames([item], [
            [self.click(self.aircraft_position(item))], [], []
        ], updates={1: [dict(item, lon=3)]})
        self.assertIsNone(states[2])

    def test_selected_aircraft_remains_visible_in_a_cluster(self):
        item = flight('SELECTED')
        states, icons = self.run_frames([item], [
            [self.click(self.aircraft_position(item))], [], []
        ], updates={1: [item, flight('B', lon=1.01), flight('C', lon=1.02)]})
        self.assertEqual(states[2]['callsign'], 'SELECTED')
        self.assertEqual(icons[2], 1)

    def test_aircraft_at_center_is_selected_instead_of_toggling_labels(self):
        item = flight(lon=0)
        states, _ = self.run_frames([item], [[self.click((450, 400))], []])
        self.assertEqual(states[1]['callsign'], item['callsign'])

    def test_selection_works_in_a_smaller_window(self):
        item = flight()
        size = (800, 500)
        states, _ = self.run_frames([item], [
            [self.click(self.aircraft_position(item, size))], []
        ], size=size)
        self.assertEqual(states[1]['callsign'], item['callsign'])

    def test_panel_wraps_long_operator_names_within_its_width(self):
        mountain.pygame.font.init()
        try:
            font = mountain.pygame.font.SysFont('consolas', 13)
            lines = mountain.wrap_panel_text('InternationalAirlineWithAVeryLongName Regional Services', font, 90)
            self.assertTrue(all(font.size(line)[0] <= 90 for line in lines))
            self.assertGreater(len(lines), 1)
        finally:
            mountain.pygame.font.quit()


if __name__ == '__main__':
    unittest.main()
