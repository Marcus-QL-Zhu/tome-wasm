"""Persist player-owned native snapshots. Never replay player combat here."""
import hashlib
import json
import math
import os
import tempfile
from pathlib import Path


def wire(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'), allow_nan=False)


COMPACT_RECEIPT_PREFIX = '{"checkpoint_receipt_version":1,'


def submission_digest(request):
    original = {key: value for key, value in request.items() if key != 'snapshot'}
    return hashlib.sha256(wire(original).encode('utf8')).hexdigest()


def compact_receipt_request(original_digest, raw):
    return wire({'checkpoint_receipt_version': 1, 'original_sha256': original_digest,
                 'request_sha256': hashlib.sha256(raw).hexdigest()})


def compact_receipt_matches(stored, raw, *, has_snapshot):
    key = 'request_sha256' if has_snapshot else 'original_sha256'
    return json.loads(stored)[key] == hashlib.sha256(raw).hexdigest()


def retain_submission(database, original_digest, raw):
    """Keep the original submission even if validation or SQLite commit fails."""
    folder = Path(database).parent / 'checkpoint-submissions'
    folder.mkdir(mode=0o700, exist_ok=True)
    target = folder / (original_digest + '.json')
    if target.exists():
        if target.read_bytes() != raw:
            raise ValueError('checkpoint submission digest conflict')
        return
    fd, name = tempfile.mkstemp(dir=folder, prefix='.incoming-')
    try:
        with os.fdopen(fd, 'wb') as stream:
            stream.write(raw)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(name, target)
        if os.name != 'nt':
            directory = os.open(folder, os.O_RDONLY | os.O_DIRECTORY)
            try:
                os.fsync(directory)
            finally:
                os.close(directory)
    finally:
        if os.path.exists(name):
            os.unlink(name)


def restore_submission(database, request, original_digest):
    """An old page may retry its exact request after its snapshot was retained."""
    path = Path(database).parent / 'checkpoint-submissions' / (original_digest + '.json')
    if not path.is_file():
        return request, None
    if path.stat().st_size > 80 * 1024 * 1024:
        raise ValueError('retained checkpoint exceeds capacity')
    raw = path.read_bytes()
    saved = json.loads(raw)
    if {k: v for k, v in saved.items() if k != 'snapshot'} != request or 'snapshot' not in saved:
        raise ValueError('retained checkpoint request mismatch')
    if wire(saved).encode('utf8') != raw:
        raise ValueError('checkpoint submission digest conflict')
    return saved, raw


def _browser_number(value):
    if type(value) is int and abs(value)<2**53:
        return str(value)
    number=float(value)
    if not math.isfinite(number):
        raise ValueError('non-finite browser number')
    if not number:
        return '0'

    # Python and ECMAScript use the shortest round-tripping binary64 digits.
    # ECMAScript changes notation at 1e-6 and 1e21 and omits leading exponent zeroes.
    sign='-' if number<0 else ''
    mantissa,_,exponent=repr(abs(number)).partition('e')
    whole,_,fraction=mantissa.partition('.')
    raw_digits=whole+fraction
    significant=raw_digits.lstrip('0')
    digits=significant.rstrip('0')
    point=len(whole)+int(exponent or '0')-(len(raw_digits)-len(significant))
    if -5<=point<=21:
        if point<=0:
            return sign+'0.'+'0'*(-point)+digits
        if point>=len(digits):
            return sign+digits+'0'*(point-len(digits))
        return sign+digits[:point]+'.'+digits[point:]
    mantissa=digits[0]+('.'+digits[1:] if len(digits)>1 else '')
    return sign+mantissa+f'e{point-1:+d}'


def _browser_canonical(value):
    if type(value) in (int,float):
        return _browser_number(value)
    if isinstance(value,list):
        return '['+','.join(_browser_canonical(item) for item in value)+']'
    if isinstance(value,dict):
        keys=sorted(value,key=lambda key:key.encode('utf-16-be',errors='surrogatepass'))
        return '{'+','.join(wire(key)+':'+_browser_canonical(value[key]) for key in keys)+'}'
    return wire(value)


def _browser_view_digest(view):
    return hashlib.sha256(_browser_canonical(view).encode('utf8')).hexdigest()


def accept_snapshot(db, battle_id, version, previous, incoming, snapshot):
    """Check scope, parent and state bindings; blob integrity is checked at commit."""
    from . import native_partition_store as parts
    if not isinstance(snapshot, dict) or set(snapshot) != {'manifest', 'blobs', 'archive', 'view', 'native'}:
        raise ValueError('complete browser native snapshot required')
    row = db.execute('SELECT manifest FROM native_partition_versions WHERE battle_id=? AND version=?', (battle_id, version)).fetchone()
    if not row:
        raise ValueError('snapshot parent unavailable')
    parent = json.loads(row[0])
    manifest = snapshot['manifest']
    parts.validate_manifest(manifest)
    if any(manifest[k] != parent[k] for k in ('build', 'world_id', 'campaign_id')):
        raise ValueError('snapshot scope mismatch')
    old = db.execute('SELECT view,native FROM battles WHERE id=? AND version=?', (battle_id, version)).fetchone()
    old_view, old_native = (json.loads(x) for x in old)
    accept_snapshot_state(version,previous,incoming,snapshot,hashlib.sha256(wire(manifest).encode('utf8')).hexdigest(),old_view,old_native)
    return snapshot


def accept_snapshot_state(version,previous,incoming,snapshot,manifest_digest,old_view,old_native,*,campaign_admin=False):
    """Validate state bindings after the caller separately authenticates the manifest."""
    archive, view, native = (snapshot[k] for k in ('archive', 'view', 'native'))
    if not all(isinstance(x, dict) for x in (archive, view, native)):
        raise ValueError('snapshot state missing')
    base = archive.get('base', {})
    envelope = base.get('envelope', {})
    final = hashlib.sha256(wire(view).encode('utf8')).hexdigest()
    claimed=archive.get('final')
    if (claimed!=final and isinstance(claimed,str) and len(claimed)==64
            and claimed==incoming.get('final')==envelope.get('final')):
        final=_browser_view_digest(view)
    if (set(archive) != set(previous) or archive.get('format') != previous['format']
            or archive.get('build') != previous['build'] or archive.get('seed') != previous['seed']
            or archive.get('audit') != previous['audit'] or archive.get('events') != []
            or base.get('version') != version + 1
            or base.get('manifest_sha256') != manifest_digest
            or archive.get('final') != final or incoming.get('final') != final or envelope.get('final') != final
            or envelope.get('native_boundary') != ('campaign_admin' if campaign_admin else 'decision')
            or any(type(envelope.get(k)) is not int or envelope[k] < (1 if k == 'generation' else 0) for k in ('generation', 'revision', 'epoch'))
            or envelope.get('generation') != view.get('generation')
            or envelope.get('revision') != view.get('revision')
            or view.get('input_request') is not None
            or (view.get('area_outside') is not True or view.get('map_available') is not False
                if campaign_admin else view.get('paused') is not True)
            or view.get('ai_status') not in ('stopped', 'idle')
            or type(view.get('turn')) is not int or view['turn'] < 0
            or view.get('status') not in ('active', 'victory', 'defeat')):
        raise ValueError('snapshot state binding mismatch')
    identities = lambda doc: [(p.get('uid'), p.get('world_id'), p.get('origin')) for p in doc.get('party', [])]
    if (not native.get('party') or identities(native) != identities(old_native)
            or [p.get('id') for p in view.get('party', [])] != [p.get('uid') for p in native['party']]
            or view['turn'] < old_view.get('turn', 0)):
        raise ValueError('snapshot party or turn mismatch')
    return snapshot
