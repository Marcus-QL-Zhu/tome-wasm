"""Read and backfill the DM view of a committed battle."""
from hashlib import sha256
import json
import os
import re
from tempfile import NamedTemporaryFile


MAP_DETAILS = ('party_positions', 'tiles', 'legend', 'room_labels', 'visibility', 'visibility_legend')
MAP_SUMMARY = ('width', 'height', 'room_mode', 'rooms', 'player', 'coordinate_origin', 'same_room', 'other_room')
LIMIT = 512 * 1024


def browser_checkpoint_script(script):
    anchor = b' const exported=await normalizePartitionExport(scope,parent,out,b.generation);'
    if script.count(anchor) != 1:
        return script
    return script.replace(anchor, anchor+b"""
 if(b.state().map_available===true){
  try {native.dm_scene=await b.rpc('scene_query',{include_tiles:true},b.generation);}
  catch {console.warn('DM map observation unavailable for this checkpoint');}
 }
""", 1)


def project(scene, view):
    if not isinstance(scene, dict) or not all(key in scene for key in MAP_SUMMARY + MAP_DETAILS):
        raise ValueError('DM map projection missing')
    width, height = scene['width'], scene['height']
    if (type(width) is not int or type(height) is not int or not 1 <= width <= 128 or not 1 <= height <= 128
            or view.get('map_available') is False):
        raise ValueError('DM map dimensions invalid')
    for name, pattern in [('tiles', r'[.#@]+'), ('visibility', r'[ps.]+')]:
        rows = scene[name]
        if (not isinstance(rows, list) or len(rows) != height
                or any(not isinstance(r, str) or len(r) != width or not re.fullmatch(pattern, r) for r in rows)):
            raise ValueError('DM map grid invalid')
    labels = scene['room_labels']
    if not isinstance(labels, list) or len(labels) != width*height or any(type(i) is not int or not 0 <= i <= width*height for i in labels):
        raise ValueError('DM room labels invalid')
    player = scene['player']
    if (not isinstance(player, dict) or type(player.get('x')) is not int or type(player.get('y')) is not int
            or not 0 <= player['x'] < width or not 0 <= player['y'] < height
            or player.get('room_id') != labels[player['x']+player['y']*width]):
        raise ValueError('DM map player position invalid')
    scene = {key:scene[key] for key in (*MAP_SUMMARY, *MAP_DETAILS, 'world_people', 'enemy_sources') if key in scene}
    if len(json.dumps(scene, ensure_ascii=False).encode('utf8')) > LIMIT:
        raise ValueError('DM map projection exceeds capacity')
    return scene


def binding(saved):
    archive = saved['archive']
    return [saved['battle_id'], saved['version'], archive.get('build'), archive.get('final'),
            (archive.get('base') or {}).get('manifest_sha256')]


def projection_path(path, battle_id):
    suffix = sha256(battle_id.encode('utf8')).hexdigest()
    return path.with_name('dm-scene-' + suffix + '.json')


def backfill(store, battle_id):
    """Run only via maintenance. Write a derived file without changing the battle."""
    with store.lock, store.connect() as db:
        db.execute('BEGIN')
        saved = store.get(battle_id)
        if saved['view'].get('map_available') is False:
            return False
        scene = store._compute_scene(db, saved, {'include_tiles':True})
        scene = project(scene, saved['view'])
    path = projection_path(store.path, battle_id)
    document = json.dumps({'binding':binding(saved), 'scene':scene}, ensure_ascii=False)
    with NamedTemporaryFile(dir=path.parent, delete=False) as stream:
        temporary = stream.name
        stream.write(document.encode('utf8'))
    try:
        if binding(store.get(battle_id)) != binding(saved):
            raise ValueError('battle advanced during DM map backfill')
        if os.name != 'nt' and os.geteuid() == 0:
            owner = store.path.stat()
            os.chown(temporary,owner.st_uid,owner.st_gid)
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)
    return True


def read_scene(path, saved, query, lookup_catalog=None):
    native = saved.get('native') or {}
    if query.get('catalog_only'):
        scene = {'world_people':native.get('world_people', {})}
        if lookup_catalog is None:
            raise ValueError('saved enemy catalog unavailable')
        scene.update(lookup_catalog(query.get('source')))
        return scene
    if saved['view'].get('map_available') is False:
        raise ValueError('DM map unavailable outside a battle floor')
    scene = native.get('dm_scene')
    if scene is None:
        sidecar = projection_path(path, saved['battle_id'])
        try:
            with sidecar.open('rb') as stream:
                document = json.loads(stream.read(LIMIT * 2))
        except (FileNotFoundError, json.JSONDecodeError):
            raise ValueError('DM map projection unavailable for this checkpoint') from None
        if not isinstance(document, dict) or document.get('binding') != binding(saved):
            raise ValueError('DM map projection unavailable for this checkpoint')
        scene = document.get('scene')
    answer = project(scene, saved['view'])
    if not query.get('include_tiles'):
        for name in MAP_DETAILS:
            answer.pop(name)
    if 'source' in query:
        if lookup_catalog is None:
            raise ValueError('saved enemy catalog unavailable')
        answer.pop('enemy_sources', None)
        answer.update(lookup_catalog(query['source']))
    return answer
