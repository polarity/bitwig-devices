"""Original OTT device using repository-owned current-format sources."""
from __future__ import annotations
import argparse
import copy
import importlib.util
import json
from pathlib import Path
import sys
import tempfile
import uuid
from devices.common import source_shell

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
from devices.common import hybrid_controls as g  # noqa: E402
h, lab, v, obj = g.h, g.lab, g.v, g.obj
portrait_spec = importlib.util.spec_from_file_location('ott_portrait', HERE/'portrait.py')
portrait = importlib.util.module_from_spec(portrait_spec)
sys.modules[portrait_spec.name] = portrait
portrait_spec.loader.exec_module(portrait)
NAME = 'OTT'
UUID = str(uuid.uuid5(uuid.NAMESPACE_URL, 'https://github.com/polarity/bitwig.devices/devices/ott/v1'))
WIDTH, HEIGHT = 180, 53
SOURCE = ROOT/'components/ott/ott_v1.nitro'
DECIMALS = (
    g.DecimalSpec('Depth', 'DEPTH', 0, 100, 20),
    g.DecimalSpec('Time', 'TIME', 1, 1000, 100),
    g.DecimalSpec('Input', 'INPUT', -48, 20, 0),
    g.DecimalSpec('Output', 'OUTPUT', -48, 20, 0),
    g.DecimalSpec('Upward', 'UPWARD', 0, 200, 100),
    g.DecimalSpec('Downward', 'DOWNWARD', 0, 200, 100),
    *(g.DecimalSpec(f'{b} {name}', f'{b.upper()}_{name.upper()}', lo, hi, default)
      for b in ('Low', 'Mid', 'High')
      for name, lo, hi, default in (('Gain', -60, 6, 0), ('Threshold', 0, 200, 100))),
)
CHOICES = (
    *(g.ChoiceSpec(f'{b} {kind}', f'{b.upper()}_{kind.upper()}', ('Off', 'On'), 1)
      for b in ('Low', 'Mid', 'High') for kind in ('Up', 'Down')),
    g.ChoiceSpec('Band', 'BAND', ('LOW', 'MID', 'HIGH'), 1, False),
)
SPECS = (*DECIMALS, *CHOICES)
PORT_NAMES = tuple(s.identifier.lower() for s in SPECS)
GRAPH_RECTS = ((65, 13, 63, 7), (65, 27, 63, 7), (65, 41, 63, 7), (136, 39, 40, 10))


def shader_source():
    return portrait.generate(HERE/'claes.png') + (HERE/'panel.sksl').read_text(encoding='utf-8')


def transform(document, ast, shader, *, stored_ast=None):
    d = copy.deepcopy(document)
    body = d['body']
    old = list(h.iter_owned_objects(body))
    old_ids = {id(o): i for i, o in enumerate(old, 1)}
    input_atom, compensation, core, drawing = [
        next(o for o in old if o['class_id'] == cid)
        for cid in (2000, 1371, 1721, 5512)
    ]
    panel = body['fields']['panels#6213']['value'][0]['Object']
    grid = next(o for o in old if o['class_id'] == 1681)
    surface = next(o for o in old if o['class_id'] == 5517)
    decimal_template = next(o for o in old if o['class_id'] == 289)
    choice_template = next(o for o in old if o['class_id'] == 180)
    controls = {s.name: g.configure_decimal(decimal_template, s) for s in DECIMALS}
    controls.update({s.name: g.configure_choice(choice_template, s) for s in CHOICES})
    bindings = []

    def bind(wrapper, target):
        wrapper.update(type='ObjectRef', value=0)
        bindings.append((wrapper, target))

    def connection(target=None, port=0):
        c = lab.connection(None, port)
        if target is not None:
            bind(c['Object']['fields']['source_component#248'], target)
        return c

    name, ports = g.compiled_ports(ast)
    assert name == 'ott_v1'
    assert [p['name#8557'] for p in ports[True]] == ['input_lr', *PORT_NAMES]
    ins = [e['Object'] for e in core['fields']['nitro_inputs#15756']['value']]
    outs = [e['Object'] for e in core['fields']['nitro_outputs#15757']['value']]
    def template(p):
        return next(o for o in ins if o['fields']['kind#8561']['value'] == p['kind#8561'] and
                    (p['kind#8561'] == 3 or o['fields']['channel_count#8559']['value'] == p['channel_count#8559']))
    lab.field(core, 'nitro_inputs#15756', [g.make_port(template(p), p) for p in ports[True]])
    lab.field(core, 'nitro_outputs#15757', [g.make_port(outs[0], p) for p in ports[False]])
    lab.field(core, 'code_storage#10421', list(b'\0' + (ast if stored_ast is None else stored_ast)))
    g.set_existing(core, 'is_code_storage_binary_ast#14616', True, 'Bool')
    g.set_existing(core, 'use_code_path#11360', False, 'Bool')
    lab.connections(core, [connection(compensation), *(connection(controls[s.name]) for s in SPECS)])
    g.set_existing(drawing, '#16316', shader, 'String')
    g.set_existing(drawing, 'preset_identifier#701', 'OTT_DRAWING', 'String')
    g.set_existing(drawing, 'prevent_parent_from_sleeping#11002', False, 'Bool')
    lab.connections(drawing, [connection(core, 1), connection(core, 2)] + [connection() for _ in range(7)])
    bind(surface['fields']['data_model#6220'], drawing)
    lab.layout(surface, 0, 0, WIDTH, HEIGHT)
    output_proxy = body['fields']['proxy_out_ports#178']['value'][0]['Object']
    lab.connections(output_proxy, [connection(core)])
    lab.field(body, 'child_components#173', [{'Object': o} for o in
              [input_atom, compensation, *controls.values(), core, drawing]])

    label_template = next(o for o in old if o['class_id'] == 1683)
    knob_template = next(o for o in old if o['class_id'] == 1687)
    popup_template = next(o for o in old if o['class_id'] == 1714)
    def label(text, x, y, w):
        o = copy.deepcopy(label_template)
        g.set_existing(o, 'text#6219', text, 'String')
        g.set_existing(o, 'color#6520', 6, 'Int16')
        lab.layout(o, x, y, w, 4)
        return o
    def knob(name, x, y, w=16, height=12):
        o = copy.deepcopy(knob_template)
        bind(o['fields']['data_model#6220'], controls[name])
        g.set_existing(o, 'title#6241', '', 'String')
        g.set_existing(o, 'tooltip_text#6867', name, 'String')
        g.set_existing(o, 'show_value_popup#10569', True, 'Bool')
        g.set_existing(o, 'attribute_id#11012', 255, 'Int16')
        lab.layout(o, x, y, w, height)
        return o
    def number(name, x, y, w=16):
        o = obj(1713, 'number_field_panel_item', {
            'layout_settings#6226': v('Object', lab.grid_layout(x, y, w, 4)),
            'is_visible#6309': v('Bool', True), 'is_enabled#6310': v('Bool', True),
            'tooltip_text#6867': v('String', name), 'data_model#6220': v('ObjectRef', 0),
            'style#6540': v('Byte', 1), 'show_value_bar#6581': v('Bool', False),
            'color#7526': v('Int16', 6), 'text_alignment#10029': v('Byte', 1),
            'value_text#10034': v('String', '')})
        bind(o['fields']['data_model#6220'], controls[name])
        return o
    def popup(name, x, y, w):
        o = copy.deepcopy(popup_template)
        bind(o['fields']['data_model#6220'], controls[name])
        g.set_existing(o, 'tooltip_text#6867', name, 'String')
        for key, value, kind in [('attribute_id#11012',457,'Int16'), ('label_style#6262',0,'Byte'),
                                 ('style#6266',7,'Byte'), ('color#7528',6,'Int16')]:
            g.set_existing(o, key, value, kind)
        lab.layout(o, x, y, w, 4)
        return o
    expressions = []
    def selected(o, band):
        for attribute in (6309, 6310):
            e = obj(1728, 'panel_expression', {'expression#6274': v('String', f'BAND=={band}'),
                    'panel_item#6275': v('ObjectRef', 0), 'attribute_id#6316': v('Int16', attribute)})
            bind(e['fields']['panel_item#6275'], o)
            expressions.append({'Object':e})
        return o
    items = [surface, label('MULTIBAND UP / DOWN', 65, 2, 63), popup('Band', 136, 2, 40)]
    for name, caption, x, y in [('Depth','DEPTH %',3,9), ('Time','TIME %',22,9), ('Input','IN dB',41,9),
                               ('Upward','UP %',3,31), ('Downward','DOWN %',22,31), ('Output','OUT dB',41,31)]:
        items.extend([label(caption,x,y,18),knob(name,x,y+4,18),number(name,x,y+16,18)])
    for b, y, index, caption in [('High',9,2,'HIGH  /  2.5k+'), ('Mid',23,1,'MID  /  88-2.5k'), ('Low',37,0,'LOW  /  <88 Hz')]:
        button = obj(3405,'grid_panel_item', {'layout_settings#6226': v('Object',lab.grid_layout(65,y,63,4)),
            'items#6221':v('ObjectList',[{'Object':label(caption,0,0,62)}]),
            'is_visible#6309':v('Bool',True),'is_enabled#6310':v('Bool',True),
            'border_style#6228':v('Byte',0),'brightness#6245':v('Byte',0),
            'click_action#10185':v('String',f'BAND.set_value({index})'), 'doubleclick_action#10186':v('String','')})
        items.append(button)
    items.extend([label('GAIN dB',136,9,18),label('THRESH %',157,9,20),
                  label('UP',136,30,8), label('DWN',157,30,9),
                  label('INPUT / OUTPUT dB',136,35,40), label('-100    LEVEL / UP / DOWN     0',65,49,63)])
    for i,b in enumerate(('Low','Mid','High')):
        band_items = [knob(b+' Gain',136,13,18), number(b+' Gain',136,25,18),
                      knob(b+' Threshold',157,13,20),number(b+' Threshold',157,25,20),
                      popup(b+' Up',145,30,10),popup(b+' Down',168,30,9)]
        items.extend(selected(o,i) for o in band_items)
    # Every native item stays outside shader plots, including hidden hit areas.
    for item in items[1:]:
        rect = item['fields']['layout_settings#6226']['value']['fields']
        x,y,w,ht = [rect[key]['value'] for key in ('x#6215','y#6216','width#6217','height#6218')]
        assert 0 <= x < x+w <= WIDTH and 0 <= y < y+ht <= HEIGHT
        for gx,gy,gw,gh in GRAPH_RECTS:
            assert x+w<=gx or gx+gw<=x or y+ht<=gy or gy+gh<=y
    lab.field(grid,'layout_settings#6226',None,'NullObject')
    lab.field(grid,'items#6221',[{'Object':o} for o in items])
    lab.field(grid,'brightness#6245',0)
    for key,value,kind in [('root_item#6212',grid,'Object'),('width#6232',WIDTH,None),
                           ('height#6233',HEIGHT,None),('name#6211','Main',None),('expressions#6277',expressions,'ObjectList')]:
        lab.field(panel,key,value,kind)
    lab.field(body,'panels#6213',[{'Object':panel}])
    for key in ('inspector_panel#9820','context_menu_panel#6834','header_area_panel#6417','maximized_panel#7549',
                'synth_display_panel#10713','synth_overview_panel#10727','mixer_eq_panel#10992'):
        body['fields'][key]=v('NullObject')
    g.set_existing(body,'prevent_sleep#14608',False,'Bool')
    meta=d['metadata']['fields']
    for key in ('device_name','preset_name'): meta[key]=v('String',NAME)
    for key in ('device_id','device_uuid'): meta[key]['value']=UUID
    for key in ('creator','device_creator'): meta[key]['value']='Polarity'
    description='Three-band upward and downward compression with linked Depth and Time'
    meta['device_description']['value']=description
    meta['tags']['value']='ott multiband dynamics compressor'
    for key,value in [('device_UUID#385',UUID),('device_name#386',NAME),('creator#387','Polarity'),
                      ('description#2057',description),('keywords#389','ott multiband dynamics compressor'),('category#390','Dynamics')]:
        g.set_existing(body,key,value,'String')
    current=list(h.iter_owned_objects(body)); ids={id(o):i for i,o in enumerate(current,1)}
    mapping={old_ids[id(o)]:ids[id(o)] for o in current if id(o) in old_ids}
    for o in current: h.update_direct_refs(o,lambda r:mapping.get(r,r))
    for wrapper,target in bindings: wrapper['value']=ids[id(target)]
    return d


def validate(d,binary):
    objects=list(h.iter_owned_objects(d['body']))
    for i,o in enumerate(objects,1):
        assert all(1<=r<=len(objects) for r in h.direct_refs(o))
        if o['class_id']==105:
            s=o['fields']['source_component#248']
            assert s['type']!='ObjectRef' or s['value']<i
    core=next(o for o in objects if o['class_id']==1721)
    assert bytes(core['fields']['code_storage#10421']['value'])[1:]==binary
    assert len(core['fields']['nitro_inputs#15756']['value'])==1+len(SPECS)
    assert len(core['fields']['nitro_outputs#15757']['value'])==3
    assert d['metadata']['fields']['device_uuid']['value']==UUID
    for unwanted in ('GLUE_', 'Caviio', '48f19fd1-d95f-57d0-9cd1-2fcc742d21ca'):
        assert unwanted not in json.dumps(d)
    return {'objects':len(objects),'parameters':len(SPECS),'nitro_inputs':1+len(SPECS),'nitro_outputs':3,'panel':[WIDTH,HEIGHT]}


def build_candidate(output=None, *, compiler_inputs: Path):
    output=Path(output or HERE/'build/direct'); output.mkdir(parents=True,exist_ok=True)
    compiler = g.load(ROOT/'scripts/compiler_profiles.py','ott_compiler_profiles')
    inputs, profile = compiler.validate_inputs(compiler_inputs)
    document_parser, _ = compiler.document_parser(inputs,profile)
    compiled=output/'ott_v1.nitrobin'
    evidence=compiler.compile_source(SOURCE,compiled,compiler_inputs)
    binary=compiled.read_bytes()
    ast=compiler.unpack_ast(binary,profile)
    d=source_shell.audio_effect()
    shader=shader_source()
    transformed=transform(d,ast,shader,stored_ast=binary)
    report=validate(transformed,binary)
    assert transformed==transform(d,ast,shader,stored_ast=binary)
    json_path=output/'ott.json';artifact=output/'OTT.bwdevice'
    json_path.write_text(json.dumps(transformed,ensure_ascii=False),encoding='utf-8')
    h.run([str(document_parser),'from-json',str(json_path),str(artifact)])
    h.run([str(document_parser),'roundtrip',str(artifact)])
    validate(json.loads(h.run([str(document_parser),'to-json',str(artifact)]).stdout),binary)
    report.update(name=NAME,uuid=UUID,artifact_sha256=h.digest_file(artifact),source_sha256=h.digest_file(SOURCE),
                  status='offline-verified',target=f"Bitwig {profile['version']} {profile['platform']} (offline candidate)",
                  compiler_evidence=evidence,host_verification='not-live-tested')
    (output/'manifest.json').write_text(json.dumps(report,indent=2)+'\n',encoding='utf-8')
    return report


def build_macos_617(compiler_inputs: Path):
    """Build the controlled macOS test artifact from a verified 6.1.3 baseline."""
    sys.path.insert(0, str(ROOT / "scripts"))
    import compiler_profiles
    import device_preflight

    inputs, profile = compiler_profiles.validate_inputs(compiler_inputs)
    compiler_profiles.require_target(profile, {"bitwigVersion": "6.1.7", "platform": "macos-arm64"})
    document_parser, _ = compiler_profiles.document_parser(inputs, profile)
    baseline_inputs = ROOT / "local/host-tools/windows-x86_64-bitwig-6.1.3/compiler-inputs.json"
    report_path = ROOT / "build/preflight/ott-613-for-617.json"
    baseline = device_preflight.preflight(HERE, report_path, compiler_inputs=baseline_inputs)
    if baseline["decision"] != "ready-for-controlled-host-test":
        raise ValueError(f"OTT baseline did not pass preflight. See {report_path}")

    output = HERE / "build/macos-6.1.7"
    with tempfile.TemporaryDirectory(prefix="ott-617-", dir=output.parent) as temporary:
        stage = Path(temporary)
        report = build_candidate(stage, compiler_inputs=compiler_inputs)
        artifact = stage / "OTT.bwdevice"
        clean = stage / "repeat"
        build_candidate(clean, compiler_inputs=compiler_inputs)
        if artifact.read_bytes() != (clean / artifact.name).read_bytes():
            raise ValueError("Two clean OTT 6.1.7 builds produced different bytes")
        parsed = json.loads(h.run([str(document_parser), "to-json", str(artifact)]).stdout)
        core = next(o for o in h.iter_owned_objects(parsed["body"]) if o["class_id"] == 1721)
        storage = core["fields"]["code_storage#10421"]["value"]
        if storage[0] != 0:
            raise ValueError("OTT Nitro storage must start with a zero prefix")
        ast = compiler_profiles.unpack_ast(bytes(storage[1:]), profile)
        core["fields"]["code_storage#10421"]["value"] = [0, *ast]
        baseline_artifact = ROOT / "build/preflight/polarity.ott/run-a.bwdevice"
        if h.digest_file(baseline_artifact) != baseline["artifactSha256"]:
            raise ValueError("OTT baseline changed after preflight")
        reference = json.loads(h.run([str(document_parser), "to-json", str(baseline_artifact)]).stdout)
        if parsed != reference:
            raise ValueError("OTT 6.1.7 differs from the preflighted baseline beyond AST compression")

        output.mkdir(parents=True, exist_ok=True)
        artifact.replace(output / artifact.name)
    report.update(artifact=str(output / "OTT.bwdevice"), baselineReport=str(report_path),
                  baselineEquivalentAfterInflation=True)
    (output / "manifest.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return report


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    destination = parser.add_mutually_exclusive_group()
    destination.add_argument('--out',type=Path)
    destination.add_argument('--macos-617', action='store_true', help='build the macOS 6.1.7 test candidate')
    parser.add_argument('--compiler-inputs',type=Path,required=True)
    args=parser.parse_args()
    if args.macos_617:
        print(json.dumps(build_macos_617(args.compiler_inputs), indent=2))
    elif args.out:
        print(json.dumps(build_candidate(args.out,compiler_inputs=args.compiler_inputs),indent=2))
    else:
        compiler = g.load(ROOT/'scripts/compiler_profiles.py', 'ott_cli_compiler_profiles')
        _, profile = compiler.validate_inputs(args.compiler_inputs)
        if profile["version"] == "6.1.7":
            parser.error("Use --macos-617 to build the macOS 6.1.7 test candidate")
        from devices.common.standard_output import build_to_manifest
        print(json.dumps(build_to_manifest(HERE,build_candidate,args.compiler_inputs),indent=2))
