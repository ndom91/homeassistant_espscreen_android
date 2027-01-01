"""What Home Assistant and Tessera Screen Manager do with a running screen: pages of sensors, charts and controls sent as
Screen Manager sends them, and the language read and chosen on the tablet's device page. No Home Assistant: the states
are made up. Uses tessera/diagnostics/send_layout.py for the messages; run with the build's Python (it has aioesphomeapi).
"""
import asyncio
import functools
import json
from pathlib import Path
import sys

TESSERA = Path(__file__).resolve().parents[1] / 'tessera'
sys.path[:0] = [str(TESSERA / 'diagnostics'), str(TESSERA / 'screen_manager' / 'app')]
import send_layout  # noqa: E402
from aioesphomeapi import APIClient  # noqa: E402
from core import parse_shape, shape_of  # noqa: E402

SENSORS = [{}, {'display': 'graph'}, {'size': 'wide'}, {'display': 'graph', 'size': 'wide'}, {'size': 'tall'},
           {'display': 'meter'}, {'display': 'graph', 'icon': 'thermometer'}]


def sensor_layout():
    tiles = [{'entity': f'sensor.t{i}', 'name': f'Temperature {i}', 'options': dict(options)}
             for i, options in enumerate(SENSORS)]
    return send_layout.validate_layout({'title': 'Sensors', 'tiles': tiles + [
        {'entity': 'media_player.demo', 'name': 'Music', 'options': {}}]})


def sensor_states(_now, step=0):
    states = {f'sensor.t{i}': {'state': f'{20 + i * 1.7 + step / 10:.1f}',
                               'attributes': {'unit_of_measurement': '°C', 'device_class': 'temperature'}}
              for i in range(len(SENSORS))}
    states['media_player.demo'] = {'state': 'playing', 'attributes': {'media_title': 'Song', 'volume_level': .3,
                                                                      'supported_features': 8321599}}
    return states


async def connect(port, patience):
    """The screen's API, waiting for an app that is still starting."""
    for attempt in range(patience):
        client = APIClient('127.0.0.1', port, None, client_info='test')
        try:
            await client.connect(login=True)
            return client
        except Exception:
            if attempt == patience - 1:
                raise
            await asyncio.sleep(1)


async def send(port, rounds, pause, patience):
    client = await connect(port, patience)
    try:
        entities, services = await client.list_entities_services()
        inbox = next(e for e in entities if type(e).__name__ == 'TextInfo' and e.name == 'Tile settings')
        grid = await send_layout.screen_grid(client, entities)
        sender = send_layout.api_sender(client, services)
        # Tessera's own demo pages (every kind of card, then the controls), and the sensor page last: it stays shown.
        pages = [functools.partial(send_layout.configuration, grid),
                 functools.partial(send_layout.configuration, grid, controls=True)]
        for page in pages:
            record, values, bars, region = page()
            await sender.synchronize(inbox.object_id, record, region, values, bars)
            await asyncio.sleep(pause)
        send_layout.demo_layout = sensor_layout
        for step in range(rounds):
            send_layout.demo_states = functools.partial(sensor_states, step=step)
            record, values, bars, region = send_layout.configuration(grid, step % 3)
            await sender.synchronize(inbox.object_id, record, region, values, bars)
            await asyncio.sleep(pause)
    finally:
        await client.disconnect()


def send_pages(port, rounds=3, pause=1.0, patience=60):
    demo = send_layout.demo_layout, send_layout.demo_states
    try:
        asyncio.run(asyncio.wait_for(send(port, rounds, pause, patience), 120 + patience))
    finally:
        send_layout.demo_layout, send_layout.demo_states = demo


async def ask_screen_shape(port):
    client = await connect(port, patience=20)
    try:
        entities, services = await client.list_entities_services()
        layout = next(entity for entity in entities if entity.name == 'Screen layout')
        found = asyncio.get_running_loop().create_future()

        def state(update):
            if update.key == layout.key and not found.done():
                shape = parse_shape(getattr(update, 'state', None))
                if shape:
                    found.set_result(shape)

        client.subscribe_states(state)
        reported = await asyncio.wait_for(found, 10)
        rotation = next(entity for entity in entities if entity.name == 'Rotation')
        expected = ['0°', '90°', '180°', '270°'] if reported['width'] == reported['height'] else ['0°', '180°']
        if list(rotation.options) != expected:
            raise AssertionError(f'Rotation options {rotation.options} for {reported}, expected {expected}')
        sender = send_layout.api_sender(client, services)
        await sender.probe()
        screen = shape_of({'shape': reported})
        return {key: screen[key] for key in ('width', 'height', 'dpi', 'columns', 'rows')}, sender.grids
    finally:
        await client.disconnect()


def check_screen_shape(port, width, height):
    """Check that the canvas seen by Screen Manager fits the viewport and agrees with the layout protocol."""
    shape, grids = asyncio.run(ask_screen_shape(port))
    if abs(shape['width'] * height / (shape['height'] * width) - 1) > .01:
        raise AssertionError(f'{width}x{height} viewport: Screen Manager sees {shape}')
    if not grids:
        raise AssertionError('The screen did not return valid grid limits')
    grid = grids['portrait' if grids['upright'] else 'landscape']
    if (grid['columns'], grid['rows']) != (shape['columns'], shape['rows']):
        raise AssertionError(f'The layout sensor {shape} and the protocol grid {grid} disagree')
    if min(grids['landscape']['max']) < 5:
        raise AssertionError(f"The fixed APK's default 5x5 layout cannot sync: {grids}")
    return shape, grid


def tessera_languages():
    """{its own name: code} of every language of the Tessera release in tessera/."""
    return {json.loads(path.read_text(encoding='utf-8'))['_meta']['name']: path.stem
            for path in (TESSERA / 'screen_manager' / 'translations').glob('*.json')}


async def ask_language(port, choose, patience):
    client = await connect(port, patience)
    try:
        entities, _ = await client.list_entities_services()
        select = next(e for e in entities if type(e).__name__ == 'SelectInfo' and e.name == 'Language')
        spoken = next(e for e in entities if type(e).__name__ == 'TextSensorInfo' and e.name == 'Screen language')
        if choose is not None:
            client.select_command(select.key, choose)
            await asyncio.sleep(1)  # on its way before the connection closes
            return None
        states = {}
        told = asyncio.Event()

        def state(new):
            if new.key in (select.key, spoken.key) and not new.missing_state:
                states[new.key] = new.state
                if len(states) == 2:
                    told.set()

        client.subscribe_states(state)
        await told.wait()
        return {'options': select.options, 'chosen': states[select.key], 'spoken': states[spoken.key]}
    finally:
        await client.disconnect()


def language(port, choose=None, patience=60):
    """What the tablet's device page says: the Language select's `options` and the one `chosen`, and the code of the
    language `spoken`. Or, with `choose`, that option chosen."""
    # The Screen language sensor speaks once a minute.
    return asyncio.run(asyncio.wait_for(ask_language(port, choose, patience), 90 + patience))


if __name__ == '__main__':
    send_pages(int(sys.argv[1]))
