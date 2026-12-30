import builtins
from contextlib import ExitStack
import os
from pathlib import Path
import queue
import sys
import unittest
from unittest.mock import patch

os.environ['PYGAME_HIDE_SUPPORT_PROMPT'] = '1'
os.environ['SDL_VIDEODRIVER'] = 'dummy'
os.environ['SDL_AUDIODRIVER'] = 'dummy'
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import mountain
import mountain_ui as ui
import test_mountain as fixtures


class ZoomTests(unittest.TestCase):
    def test_wheel_direction_limits_and_round_trip(self):
        self.assertEqual(mountain.zoom_radar_range(250, 1), 200)
        self.assertEqual(mountain.zoom_radar_range(250, -1), 312.5)
        self.assertEqual(mountain.zoom_radar_range(200, -1), 250)
        self.assertEqual(mountain.zoom_radar_range(250, 10000), 1)
        self.assertEqual(mountain.zoom_radar_range(250, -10000), 1000)

    def test_worker_reads_latest_radius_for_each_request(self):
        values = iter([250, 1000])
        with patch.object(mountain, 'fetch_fr24_data', return_value=[]) as fetch:
            mountain.poll_flights(0, 0, lambda: next(values), queue.Queue(maxsize=1),
                                  fixtures.StopAfterWaits(2))
        self.assertEqual([call.args[2] for call in fetch.call_args_list], [250, 1000])

    def run_wheel(self, position, help_open=False):
        controls = []
        original = mountain.RadarRange
        def create(radius):
            control = original(radius)
            controls.append(control)
            return control
        events = []
        if help_open:
            events.append(mountain.pygame.event.Event(mountain.pygame.KEYDOWN, key=mountain.pygame.K_F1))
        events.append(mountain.pygame.event.Event(mountain.pygame.MOUSEWHEEL, y=1, x=0))
        with patch.object(mountain, 'RadarRange', side_effect=create):
            with patch.object(mountain.pygame.mouse, 'get_pos', return_value=position):
                fixtures.SelectionTests().run_frames([], [events, []])
        return controls[0].get()

    def test_wheel_over_radar_changes_range(self):
        self.assertEqual(self.run_wheel((450, 400)), 200)

    def test_wheel_over_sidebar_does_not_change_range(self):
        self.assertEqual(self.run_wheel((1000, 300)), 250)

    def test_help_overlay_blocks_wheel_changes(self):
        self.assertEqual(self.run_wheel((450, 400), help_open=True), 250)

    def test_hit_testing_tracks_the_new_scale(self):
        item = fixtures.flight()
        new_x = round(450 + mountain.radar_offset_km(0, 0, 0, 1)[0] * 380 / 200)
        wheel = mountain.pygame.event.Event(mountain.pygame.MOUSEWHEEL, x=0, y=1)
        with patch.object(mountain.pygame.mouse, 'get_pos', return_value=(450, 400)):
            states, _ = fixtures.SelectionTests().run_frames([item], [
                [wheel], [fixtures.SelectionTests().click((new_x, 400))], []
            ])
        self.assertEqual(states[2]['callsign'], item['callsign'])


class MapTests(unittest.TestCase):
    def setUp(self):
        self.view = ui.MapView((20, 96, 860, 634))

    def test_projection_and_selection_round_trip(self):
        self.view.focus((43.2, 76.9))
        point = self.view.project(44.0, 77.5)
        lat, lon = self.view.coordinates(point)
        self.assertAlmostEqual(lat, 44.0)
        self.assertAlmostEqual(lon, 77.5)

    def test_letterbox_and_outside_clicks_are_rejected(self):
        self.assertIsNone(self.view.coordinates((0, 0)))
        self.assertIsNone(self.view.coordinates((450, 97)))
        self.assertEqual(self.view.coordinates(self.view.rect.center), (0.0, 0.0))

    def test_zoom_keeps_the_cursor_coordinate_fixed(self):
        self.view.zoom = 4
        self.view.lat, self.view.lon = 10, 40
        position = (550, 353)
        before = self.view.coordinates(position)
        self.view.zoom_at(1, position)
        after = self.view.coordinates(position)
        self.assertAlmostEqual(before[0], after[0])
        self.assertAlmostEqual(before[1], after[1])

    def test_pan_and_zoom_stay_within_geographic_limits(self):
        self.view.zoom_at(10000, self.view.rect.center)
        self.assertEqual(self.view.zoom, 64)
        self.view.pan(100000, 100000)
        self.assertTrue(-180 <= self.view.lon < 180)
        self.assertTrue(-90 <= self.view.lat <= 90)
        self.view.zoom_at(-10000, self.view.rect.center)
        self.assertEqual(self.view.zoom, 1)
        self.assertEqual(self.view.lat, 0)

    def test_bundled_map_contains_countries_and_cities(self):
        data = ui.load_world_map()
        self.assertGreater(len(data['polygons']), 100)
        self.assertGreater(len(data['places']), 200)
        self.assertTrue(any(city['name'] == 'Almaty' for city in data['places']))


class TextFieldTests(unittest.TestCase):
    def test_decimal_typing_select_all_and_cursor_editing(self):
        field = ui.TextField('43.2')
        field.focused = True
        field.handle(ui.pygame.event.Event(ui.pygame.KEYDOWN, key=ui.pygame.K_a, mod=ui.pygame.KMOD_CTRL))
        field.handle(ui.pygame.event.Event(ui.pygame.TEXTINPUT, text='-12.5'))
        self.assertEqual(field.text, '-12.5')
        field.handle(ui.pygame.event.Event(ui.pygame.KEYDOWN, key=ui.pygame.K_LEFT))
        field.handle(ui.pygame.event.Event(ui.pygame.KEYDOWN, key=ui.pygame.K_BACKSPACE))
        field.handle(ui.pygame.event.Event(ui.pygame.TEXTINPUT, text='.'))
        self.assertEqual(field.text, '-12.5')

    def test_clipboard_paste_replaces_selected_text(self):
        field = ui.TextField('0')
        field.focused, field.selected = True, True
        with patch.object(ui.pygame.scrap, 'get_init', return_value=True):
            with patch.object(ui.pygame.scrap, 'get', return_value=b'76.8897\x00'):
                field.handle(ui.pygame.event.Event(ui.pygame.KEYDOWN, key=ui.pygame.K_v, mod=ui.pygame.KMOD_CTRL))
        self.assertEqual(field.text, '76.8897')


class PickerTests(unittest.TestCase):
    def key(self, value):
        return ui.pygame.event.Event(ui.pygame.KEYDOWN, key=value)

    def mouse(self, kind, position):
        return ui.pygame.event.Event(kind, button=1, pos=position)

    def run_picker(self, batches, initial=None, screenshot=None,
                    screenshot_frame=0, size=None):
        frame_sizes = []
        messages = []
        original_flip = ui.pygame.display.flip
        original_paragraph = ui.paragraph

        def flip():
            screen = ui.pygame.display.get_surface()
            if screenshot and len(frame_sizes) == screenshot_frame:
                ui.pygame.image.save(screen, str(screenshot))
            frame_sizes.append(screen.get_size())
            original_flip()

        def paragraph(screen, text, *args, **kwargs):
            messages.append(text)
            return original_paragraph(screen, text, *args, **kwargs)

        with ExitStack() as stack:
            stack.enter_context(patch.object(ui.pygame.event, 'get', side_effect=batches))
            stack.enter_context(patch.object(ui.pygame.display, 'flip', side_effect=flip))
            stack.enter_context(patch.object(ui, 'paragraph', side_effect=paragraph))
            stack.enter_context(patch.object(mountain.requests, 'get', side_effect=AssertionError('Picker must work offline')))
            if size:
                original = ui.pygame.display.set_mode
                stack.enter_context(patch.object(ui.pygame.display, 'set_mode', side_effect=lambda *args: original(size)))
            result = ui.run_location_picker(mountain.parse_coordinates, initial)
        self.assertFalse(ui.pygame.get_init())
        return result, frame_sizes, messages

    def test_map_click_populates_coordinates_and_starts(self):
        center = ui.picker_layout((1200, 800))['map'].center
        result, _, _ = self.run_picker([[
            self.mouse(ui.pygame.MOUSEBUTTONDOWN, center),
            self.mouse(ui.pygame.MOUSEBUTTONUP, center),
            self.key(ui.pygame.K_RETURN),
        ]])
        self.assertEqual(result, (0, 0))

    def test_decimal_fields_start_without_terminal_input(self):
        layout = ui.picker_layout((1200, 800))
        with patch.object(builtins, 'input', side_effect=AssertionError('No terminal input')):
            result, _, _ = self.run_picker([[
                self.mouse(ui.pygame.MOUSEBUTTONDOWN, layout['lat'].center),
                ui.pygame.event.Event(ui.pygame.TEXTINPUT, text='43.238949'),
                self.key(ui.pygame.K_TAB),
                ui.pygame.event.Event(ui.pygame.TEXTINPUT, text='76.889709'),
                self.key(ui.pygame.K_RETURN),
            ]])
        self.assertEqual(result, (43.238949, 76.889709))

    def test_invalid_coordinates_show_an_error_in_the_window(self):
        layout = ui.picker_layout((1200, 800))
        result, sizes, messages = self.run_picker([[
            self.mouse(ui.pygame.MOUSEBUTTONDOWN, layout['lat'].center),
            ui.pygame.event.Event(ui.pygame.TEXTINPUT, text='nan'),
            self.key(ui.pygame.K_TAB),
            ui.pygame.event.Event(ui.pygame.TEXTINPUT, text='0'),
            self.key(ui.pygame.K_RETURN),
        ], [ui.pygame.event.Event(ui.pygame.QUIT)]])
        self.assertIsNone(result)
        self.assertEqual(len(sizes), 2)
        self.assertTrue(any('Enter a valid latitude' in text for text in messages))

    def test_map_drag_does_not_replace_selected_coordinates(self):
        center = ui.picker_layout((1200, 800))['map'].center
        result, _, _ = self.run_picker([[
            self.mouse(ui.pygame.MOUSEBUTTONDOWN, center),
            ui.pygame.event.Event(ui.pygame.MOUSEMOTION, pos=(center[0] + 70, center[1] + 20)),
            self.mouse(ui.pygame.MOUSEBUTTONUP, (center[0] + 70, center[1] + 20)),
            self.key(ui.pygame.K_RETURN),
        ]], initial=(43.2, 76.9))
        self.assertEqual(result, (43.2, 76.9))

    def test_help_blocks_start_until_dismissed(self):
        result, sizes, _ = self.run_picker([
            [self.key(ui.pygame.K_F1), self.key(ui.pygame.K_RETURN)],
            [self.key(ui.pygame.K_ESCAPE)],
            [self.key(ui.pygame.K_RETURN)],
        ], initial=(43.2, 76.9))
        self.assertEqual(result, (43.2, 76.9))
        self.assertEqual(len(sizes), 3)

    def test_resize_keeps_the_form_usable(self):
        result, sizes, _ = self.run_picker([
            [ui.pygame.event.Event(ui.pygame.VIDEORESIZE, w=640, h=400)],
            [self.key(ui.pygame.K_RETURN)],
        ], initial=(43.2, 76.9))
        self.assertEqual(result, (43.2, 76.9))
        self.assertEqual(sizes[-1], (900, 600))


class AppNavigationTests(unittest.TestCase):
    def test_escape_returns_to_picker_with_the_previous_coordinates(self):
        with patch.object(mountain, 'run_location_picker', side_effect=[(43.2, 76.9), None]) as picker:
            with patch.object(mountain, 'run_radar_gui', return_value='location') as radar:
                with patch.object(builtins, 'input', side_effect=AssertionError('No terminal input')):
                    mountain.main()
        self.assertEqual(picker.call_count, 2)
        self.assertEqual(picker.call_args_list[1].args[1], (43.2, 76.9))
        radar.assert_called_once_with(43.2, 76.9)

    def test_closing_radar_exits_instead_of_reopening_picker(self):
        with patch.object(mountain, 'run_location_picker', return_value=(43.2, 76.9)) as picker:
            with patch.object(mountain, 'run_radar_gui', return_value='quit'):
                mountain.main()
        self.assertEqual(picker.call_count, 1)


if __name__ == '__main__':
    unittest.main()
