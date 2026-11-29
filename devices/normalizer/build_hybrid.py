"""Version-bound Normalizer hybrid graph built from repository-owned sources.

The narrow projection below consumes only the original graph produced by the
Normalizer builder. It is not a general legacy document converter.
"""
from __future__ import annotations

import argparse
import copy
import importlib.util
import json
import math
from pathlib import Path
import re
import sys
from devices.normalizer import current_format, original_seed

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
def load(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module

legacy = load(HERE / 'build.py', 'normalizer_hybrid_legacy')
from devices.common import panel_helpers as lab  # noqa: E402
h = lab.helpers
v, obj, field = lab.value, lab.obj, lab.field
WIDTH, HEIGHT = 104, 53
# One definition owns the native hit rectangle and shader center/radius.
DIALS = {
    'Gain': (5, 12, 28, 26, 38.0),
    'Target': (39, 11, 19, 19, 27.0),
    'Ceiling': (63, 11, 19, 19, 27.0),
}
STATE_INPUTS = (
    legacy.PortSpec('gain_db', 1, 1), legacy.PortSpec('target_lufs', 1, 1),
    legacy.PortSpec('ceiling_dbfs', 1, 1), legacy.PortSpec('clip_enabled', 1, 3),
    legacy.PortSpec('theme_id', 1, 3),
)
STATE_OUTPUTS = (legacy.PortSpec('ui', 4, 1), legacy.PortSpec('style', 4, 1))
PALETTE_ROLES = ('background', 'surface', 'divider', 'accent', 'track', 'tick', 'rim', 'knobTop', 'knobBottom', 'pointer')

def themes():
    data = json.loads((HERE/'themes.json').read_text(encoding='utf-8'))
    assert data['schemaVersion'] == 1
    entries = data['themes']
    assert 1 <= len(entries) <= 8
    assert len({t['name'] for t in entries}) == len(entries)
    for index, theme in enumerate(entries):
        assert theme['id'] == index, 'Keep stable, sequential theme IDs for project recall'
        assert set(theme['colors']) == set(PALETTE_ROLES)
        for rgb in theme['colors'].values():
            assert len(rgb) == 3 and all(isinstance(c, (float, int)) and math.isfinite(c) and 0 <= c <= 1 for c in rgb)
    return entries

def shader_source():
    definitions = [f'const float2 DESIGN_SIZE = float2({WIDTH * 4}., {HEIGHT * 4}.);']
    for name, (x, y, w, height, radius) in DIALS.items():
        definitions += [f'const float2 {name.upper()}_CENTER = float2({(x+w/2)*4}, {(y+height/2)*4});',
                        f'const float {name.upper()}_RADIUS = {radius};']
    for role in PALETTE_ROLES:
        definitions.append(f'float3 theme_{role}(float theme) {{')
        for index, theme in enumerate(themes()):
            rgb = ', '.join(str(float(c)) for c in theme['colors'][role])
            definitions.append(f'    if (theme < {index + .5}) return float3({rgb});')
        rgb = ', '.join(str(float(c)) for c in themes()[0]['colors'][role])
        definitions += [f'    return float3({rgb});', '}']
    return '\n'.join(definitions) + '\n' + (HERE / 'panel.sksl').read_text(encoding='utf-8')

def original_graph():
    return original_seed.graph(*[
        (HERE / name).read_text(encoding='utf-8')
        for name in ('gain_clipper.nitro', 'loudness_controller.nitro', 'trigger_counter.nitro')
    ])

def project_graph(document, shell, binaries, *, root_defaults=True):
    # Field wire types/names observed in the reviewed current-format shell.
    known = current_format.field_types()
    converted = {}
    # Deprecated source/connection fields do not participate in the new graph.
    omitted = {6264, 1943, 6384, 179, 297, 298, 823}

    def convert_value(value, fid):
        if value is None:
            return v('NullObject')
        if isinstance(value, dict):
            if 'object_ref' in value:
                return v('ObjectRef', value['object_ref'])
            if value.get('type') == 'color':
                rgba = value['data']
                return v('Color', rgba + [1.0] if len(rgba) == 3 else rgba)
            return v('Object', convert(value))
        if isinstance(value, list):
            return v('ObjectList', [
                {'ObjectRef': x['object_ref']} if 'object_ref' in x else {'Object': convert(x)}
                for x in value])
        if isinstance(value, bool):
            return v('Bool', value)
        if fid in known:
            kind = known[fid][1]
            # Integer wire width is a value encoding, not a parameter range.
            if kind == 'Byte' and isinstance(value, int) and not 0 <= value <= 255:
                kind = 'Int32'
            return v(kind, value)
        if isinstance(value, str):
            return v('String', value)
        if isinstance(value, float):
            return v('Double', value)
        return v('Int32', value)

    def convert(source):
        match = re.fullmatch(r'(?:\w+\.)?(\w+)\((\d+)\)', source['class'])
        name, cid = match.group(1), int(match.group(2))
        target = obj(cid, name, {})
        converted[source['object_id']] = target
        for key, value in source['data'].items():
            fid = int(key.split('(')[-1][:-1])
            if fid in omitted:
                continue
            current_key = known.get(fid, (key.split('(')[0] + '#' + str(fid), None))[0]
            target['fields'][current_key] = convert_value(value, fid)
        if cid == 1721:
            component = re.search(r'component\s+(\w+)', source['data']['code(6264)']).group(1)
            target['fields'].update({
                'code_storage#10421': v('ByteArray', list(b'\0' + binaries[component])),
                'is_code_storage_binary_ast#14616': v('Bool', True),
                'use_code_path#11360': v('Bool', False),
                'code_path#11357': v('String', ''),
            })
        return target

    body = convert(document.contents)
    result = copy.deepcopy(shell)
    result['body'] = body
    if not root_defaults:
        return result, converted
    # Preserve the current host root defaults but replace all graph/UI branches.
    for key, value in shell['body']['fields'].items():
        if key not in body['fields']:
            body['fields'][key] = copy.deepcopy(value)
    for key in ('inspector_panel#9820', 'context_menu_panel#6834', 'header_area_panel#6417',
                'maximized_panel#7549', 'synth_display_panel#10713', 'synth_overview_panel#10727',
                'mixer_eq_panel#10992'):
        body['fields'][key] = v('NullObject')
    body['fields']['prevent_sleep#14608'] = v('Bool', False)
    body['fields']['keywords#389'] = v('String', 'normalizer loudness gain clip hybrid')
    metadata = result['metadata']['fields']
    for key, value in document.metadata['data'].items():
        if key in metadata:
            metadata[key]['value'] = value
    for key in ('has_audio_input', 'has_audio_output'):
        metadata[key]['value'] = True
    metadata['preset_name']['value'] = legacy.DEVICE_NAME
    metadata['device_creator']['value'] = 'Polarity'
    metadata['tags']['value'] = 'normalizer loudness gain clip hybrid'
    return result, converted

def transform(document, shell, binaries, shader):
    d, converted = project_graph(document, shell, binaries)
    body = d['body']
    models = {o['data'].get('name(374)'): o['object_id']
              for o in legacy.walk_objects(document.contents) if 'name(374)' in o['data']}
    current_objects = list(h.iter_owned_objects(body))
    panel = next(o for o in current_objects if o['class_id'] == 1680)
    grid = panel['fields']['root_item#6212']['value']
    items = [x['Object'] for x in grid['fields']['items#6221']['value']]
    knobs = [o for o in items if o['class_id'] == 1687]
    for knob in knobs:
        model = knob['fields']['data_model#6220']['value']
        name = next(n for n in DIALS if models[n] == model)
        lab.layout(knob, *DIALS[name][:4])
        knob['fields']['title#6241'] = v('String', '')
        knob['fields']['show_value_popup#10569'] = v('Bool', True)
        knob['fields']['attribute_id#11012'] = v('Int16', 255)  # Explicit host-default decimal binding.

    # Use the observed indexed-control schema, with original names and colors.
    theme = current_format.theme_atom(themes())
    theme_id = max(converted) + 1
    converted[theme_id] = theme
    body['fields']['child_components#173']['value'].append({'Object': theme})
    # Add original display state, retaining the already proven DSP graph.
    ids = legacy.ObjectIds(max(converted) + 1)
    state = legacy.make_nitro(ids, source=(HERE/'panel_state.nitro').read_text(),
        connections=[legacy.connection(ids, {'object_ref': models[name]}, 0)
                     for name in ('Gain', 'Target', 'Ceiling', 'Clip')]
                    + [legacy.connection(ids, {'object_ref': theme_id}, 0)],
        inputs=STATE_INPUTS, outputs=STATE_OUTPUTS, x=680, y=80, persist_port_metadata=True)
    state_doc = legacy.LegacyDocument(document.header, document.metadata, state)
    state_result, state_converted = project_graph(state_doc, shell, binaries, root_defaults=False)
    state_atom = state_result['body']
    converted.update(state_converted)
    drawing = current_format.drawing_atom(shader)
    surface = current_format.surface_item(0, lab.grid_layout(0, 0, WIDTH, HEIGHT))
    drawing_id = max(converted) + 1
    converted[drawing_id] = drawing
    field(drawing, '#16316', shader)
    # Match the fresh-instance-tested Panel Lab structure. Removing this ID
    # did NOT fix older-project shader recall; see HYBRID-LIVE-TEST.md.
    field(drawing, 'preset_identifier#701', 'PANEL_DRAWING')
    field(drawing, 'prevent_parent_from_sleeping#11002', False)
    lab.connections(drawing, [lab.connection(state['object_id'], 0), lab.connection(state['object_id'], 1)]
                    + [lab.connection() for _ in range(7)])
    field(surface, 'data_model#6220', drawing_id)
    lab.layout(surface, 0, 0, WIDTH, HEIGHT)
    body['fields']['child_components#173']['value'] += [{'Object': state_atom}, {'Object': drawing}]

    def label(text, x, y, width):
        return obj(1683, 'label_panel_item', {
            'layout_settings#6226': v('Object', lab.grid_layout(x,y,width,4)),
            'text#6219': v('String', text), 'color#6520': v('Int16', 6),
            'horizontal_alignment#6400': v('Byte', 1), 'vertical_alignment#6401': v('Byte', 1)})
    def number(name, x, y, width):
        return current_format.number_item(models[name], lab.grid_layout(x, y, width, 4))
    chooser = obj(1714, 'popup_chooser_panel_item', {
        'layout_settings#6226': v('Object', lab.grid_layout(69, 1, 32, 5)),
        'data_model#6220': v('ObjectRef', theme_id), 'attribute_id#11012': v('Int16', 457),
        'label_style#6262': v('Byte', 0), 'style#6266': v('Byte', 7),
        'color#7528': v('Int16', 6), 'tooltip_text#6867': v('String', 'Panel theme (audio is unchanged)')})
    foreground = [label('NORMALIZER',4,2,35), chooser,
        label('GAIN',6,8,26), label('TARGET',39,7,19), label('CEILING',63,7,19),
        number('Gain',7,34,24), number('Target',39,28,19), number('Ceiling',63,28,19)]
    for name,x in [('Current S',5), ('Held Max S',32), ('Auto Gain',59)]:
        foreground += [label(name.upper(),x,39,24), number(name,x,44,24)]
    for item in items:
        cid = item['class_id']
        if cid == 1702:
            lab.layout(item,67,33,14,5)
        elif cid == 1880:
            name = item['fields']['title#6241']['value']
            lab.layout(item,37 if name == 'Normalize' else 54,33,16 if name == 'Normalize' else 11,5)
        elif cid == 1723:
            # Existing ordered Ready, Limit, Clip models remain unchanged.
            n = sum(o['class_id']==1723 for o in foreground)
            lab.layout(item,37+n*16,49,3,3)
            foreground.append(label(('READY','LIMIT','CLIP')[n],40+n*16,49,12))
        elif cid == 1724:
            lab.layout(item,90,12,6,35)
        else:
            continue
        foreground.append(item)
    foreground += [label('OUT',88,7,10), label('0',97,11,6), label('-30',96,28,8), label('-60',96,44,8)]
    field(grid, 'items#6221', [{'Object': x} for x in knobs + [surface] + foreground])
    field(panel, 'width#6232', WIDTH)
    field(panel, 'height#6233', HEIGHT)
    field(panel, 'expressions#6277', [])
    objects = list(h.iter_owned_objects(body))
    identity = {id(o): i for i,o in enumerate(objects,1)}
    remap = {old_id: identity[id(o)] for old_id,o in converted.items() if id(o) in identity}
    for o in objects:
        h.update_direct_refs(o, lambda r: remap[r])
    return d

def compiled_ports(binary):
    """Read the compiled AST, not a regex approximation of the source ABI."""
    ast = lab.decompile_nitrobin(binary)
    component = ast.children[0][0]
    assert component.kind == 'ComponentDeclaration'
    ports = {True: [], False: []}
    for declaration in component.children[1]:
        if declaration.kind != 'PortDeclaration':
            continue
        port_type, name = declaration.children[:2]
        is_input = port_type.kind.startswith('Input')
        kind = {'Audio': 1, 'Event': 2, 'Value': 3}[
            port_type.kind.removeprefix('Input').removeprefix('Output').removesuffix('PortType')]
        dtype = port_type.children[0]
        channels = 2 if dtype is None else 1  # Host-managed stereo audio.
        if dtype is not None and dtype.kind == 'VectorType':
            scalar, length = dtype.children
            assert length.kind == 'IntegerValueExpression'
            channels, dtype = length.children[1], scalar
        scalar = 'Float32Type' if dtype is None else dtype.kind
        assert scalar in ('Float32Type', 'Int32Type', 'BooleanType', 'VoidType'), scalar
        event_type = {'Float32Type': 'f32', 'VoidType': 'void'}.get(scalar, '') if kind == 2 else ''
        ports[is_input].append({
            'name#8557': name, 'channel_count#8559': channels,
            'index#8560': len(ports[is_input]), 'kind#8561': kind,
            'is_input#8562': is_input, 'is_double_precision#10071': False,
            'event_size#8565': 4 if event_type == 'f32' else 0,
            'event_type#8566': event_type,
        })
        if name == 'auto_gain_request':
            assert kind == 2 and declaration.children[5] is None, 'Auto Gain must not initialize on recall'
    return component.children[0], ports


def validate(document, shader):
    objects = list(h.iter_owned_objects(document['body']))
    active = document['body']['fields']['child_components#173']['value']
    active_ids = {id(entry['Object'] if 'Object' in entry else objects[entry['ObjectRef'] - 1]) for entry in active}
    components = {}
    for i,o in enumerate(objects,1):
        for r in h.direct_refs(o):
            assert 1 <= r <= len(objects), (i,r)
        if o['class_id']==105:
            source = o['fields']['source_component#248']
            assert source['type']!='ObjectRef' or source['value'] < i, (i,source)
    assert sum(o['class_id']==5512 for o in objects)==1
    assert sum(o['class_id']==5517 for o in objects)==1
    assert sum(o['class_id']==1721 for o in objects)==5
    for o in objects:
        if o['class_id']==1721:
            binary=bytes(o['fields']['code_storage#10421']['value'])[1:]
            assert lab.serialize_nitrobin(lab.decompile_nitrobin(binary))==binary
            name, ports = compiled_ports(binary)
            components[id(o)] = name
            assert id(o) in active_ids, 'Nitro component must be registered as active'
            for is_input, key in ((True, 'nitro_inputs#15756'), (False, 'nitro_outputs#15757')):
                stored = o['fields'][key]['value']
                assert len(stored) == len(ports[is_input]), name
                for entry, expected in zip(stored, ports[is_input]):
                    for key, value in expected.items():
                        assert entry['Object']['fields'][key]['value'] == value, (name, key, value)
            assert len(o['fields']['settings#6194']['value']['fields']['inport_connections#614']['value']) == len(ports[True]), name
        if o['class_id']==5512:
            assert id(o) in active_ids
            assert o['fields']['#16316']['value']==shader
            assert len(o['fields']['settings#6194']['value']['fields']['inport_connections#614']['value'])==9
    text=json.dumps(document)
    for forbidden in ('Caviio','GLUE_','glue comp','glyph37','48f19fd1-d95f-57d0-9cd1-2fcc742d21ca'):
        assert forbidden not in text, forbidden
    assert document['metadata']['fields']['device_uuid']['value']==legacy.DEVICE_UUID
    assert sorted(components.values()) == ['gain_clipper', 'loudness_controller', 'panel_state', 'trigger_counter', 'trigger_counter']
    parameters = {o['fields']['name#374']['value']: o for o in objects
                  if o['class_id'] in (289, 2037)}
    for spec in legacy.PARAMETERS:
        p = parameters[spec.name]['fields']
        assert p['preset_identifier#701']['value'] == spec.name.upper().replace(' ', '_')
        vt = p['value_type#702']['value']['fields']
        for key, expected in (('min#292', spec.minimum), ('max#293', spec.maximum), ('default_value#891', spec.default)):
            assert vt[key]['value'] == expected, (spec.name, key)
        assert p['value#712']['value'] == spec.default
    for name in ('Current S', 'Held Max S'):
        assert not parameters[name]['fields'].get('preset_identifier#701', {}).get('value')
    grid = next(o for o in objects if o['class_id'] == 1681)
    items = [x['Object'] for x in grid['fields']['items#6221']['value']]
    assert [x['class_id'] for x in items[:4]] == [1687, 1687, 1687, 5517]
    assert not any(x['class_id'] in (1687, 5517) for x in items[4:])
    for knob in items[:3]:
        p = objects[knob['fields']['data_model#6220']['value'] - 1]
        geometry = knob['fields']['layout_settings#6226']['value']['fields']
        assert tuple(geometry[k]['value'] for k in ('x#6215', 'y#6216', 'width#6217', 'height#6218')) == DIALS[p['fields']['name#374']['value']][:4]
    assert document['body']['fields']['prevent_sleep#14608']['value'] is False
    def resolve(value):
        return objects[value['value'] - 1] if value['type'] == 'ObjectRef' else value['value']
    for o in objects:
        if o['class_id'] != 105:
            continue
        source = o['fields']['source_component#248']
        if source['type'] == 'NullObject':
            continue
        source = resolve(source)
        port = o['fields']['outport_index#249']['value']
        if source['class_id'] == 1721:
            assert 0 <= port < len(source['fields']['nitro_outputs#15757']['value'])
        else:
            assert source['class_id'] in (154, 239, 289, 2037, 87, 180), source['class_id']
            assert port == 0
    state = next(o for o in objects if components.get(id(o)) == 'panel_state')
    state_connections = state['fields']['settings#6194']['value']['fields']['inport_connections#614']['value']
    assert [resolve(c['Object']['fields']['source_component#248'])['fields']['name#374']['value']
            for c in state_connections] == ['Gain', 'Target', 'Ceiling', 'Clip', 'Theme']
    drawing = next(o for o in objects if o['class_id'] == 5512)
    drawing_connections = drawing['fields']['settings#6194']['value']['fields']['inport_connections#614']['value']
    assert resolve(drawing_connections[0]['Object']['fields']['source_component#248']) is state
    assert resolve(drawing_connections[1]['Object']['fields']['source_component#248']) is state
    assert drawing_connections[1]['Object']['fields']['outport_index#249']['value'] == 1
    assert all(c['Object']['fields']['source_component#248']['type'] == 'NullObject' for c in drawing_connections[2:])
    assert drawing['fields']['prevent_parent_from_sleeping#11002']['value'] is False
    theme = next(o for o in objects if o['class_id'] == 180)
    assert id(theme) in active_ids
    assert theme['fields']['preset_identifier#701']['value'] == 'THEME'
    assert theme['fields']['value#457']['value'] == 0
    assert theme['fields']['allow_automation#7489']['value'] is False
    assert theme['fields']['allow_modulation#7490']['value'] is False
    choices = theme['fields']['value_type#702']['value']['fields']
    assert choices['default_value#6958']['value'] == 0
    assert [(x['Object']['fields']['id#650']['value'], x['Object']['fields']['name#651']['value'])
            for x in choices['items#393']['value']] == [(t['id'], t['name']) for t in themes()]
    for o in items:
        if o['class_id'] == 1713:
            assert o['fields']['style#6540']['value'] == 1
            assert o['fields']['show_value_bar#6581']['value'] is False
            assert o['fields']['color#7526']['value'] == 6
    return {'objects':len(objects), 'nitro_components':5, 'drawing_surfaces':1,
            'panel_grid':[WIDTH,HEIGHT], 'status':'offline-verified'}

def build_candidate(output, *, compiler_inputs):
    compiler=load(ROOT/'scripts/compiler_profiles.py','normalizer_compiler_profiles')
    inputs, profile=compiler.validate_inputs(compiler_inputs)
    parser,_=compiler.document_parser(inputs,profile)
    output.mkdir(parents=True,exist_ok=True)
    shell=current_format.shell()
    binaries={}
    compiler_evidence=[]
    for name in ('gain_clipper','loudness_controller','trigger_counter','panel_state'):
        ast=output/(name+'.nitrobin')
        compiler_evidence.append(compiler.compile_source(HERE/(name+'.nitro'),ast,compiler_inputs))
        binaries[name]=ast.read_bytes()
    original=original_graph()
    shader=shader_source()
    candidate=transform(original,shell,binaries,shader)
    assert candidate==transform(original,shell,binaries,shader)
    report=validate(candidate,shader)
    doc=output/'normalizer-hybrid.json'
    doc.write_text(json.dumps(candidate,ensure_ascii=False),encoding='utf-8')
    artifact=output/'Normalizer.bwdevice'
    h.run([str(parser),'from-json',str(doc),str(artifact)])
    h.run([str(parser),'roundtrip',str(artifact)])
    recovered=json.loads(h.run([str(parser),'to-json',str(artifact)]).stdout)
    validate(recovered,shader)
    report.update({'uuid':legacy.DEVICE_UUID,'sha256':h.digest_file(artifact),
                   'release_status':'new-gui-default',
                   'host_verification': 'not-live-tested',
                   'live_test_evidence':'devices/normalizer/HYBRID-LIVE-TEST.md',
                   'target':f"Bitwig {compiler_evidence[0]['version']} {compiler_evidence[0]['platform']} (offline candidate)",
                   'compiler_evidence':compiler_evidence})
    (output/'manifest.json').write_text(json.dumps(report,indent=2)+'\n',encoding='utf-8')
    return report

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out',type=Path,help="folder for the artifact and intermediate files; default writes only the artifact to the manifest path")
    parser.add_argument('--compiler-inputs',type=Path,required=True,help='Explicit hash-pinned offline compiler profile JSON')
    args=parser.parse_args()
    if args.out:
        print(json.dumps(build_candidate(args.out,compiler_inputs=args.compiler_inputs),indent=2))
        return
    from devices.common.standard_output import build_to_manifest
    print(json.dumps(build_to_manifest(HERE,build_candidate,args.compiler_inputs),indent=2))

if __name__=='__main__':
    main()
