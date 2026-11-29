"""Generate the original, unrolled Nitro DSP (no state-array ABI dependency)."""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def generate():
    lines=['// Original black-box-calibrated OTT-style DSP; see devices/ott/RESEARCH.md.',
           'component ott_v1 {', '    audio_inport f32<2> input_lr;']
    controls={'depth':20,'time':100,'input':0,'output':0,'upward':100,'downward':100,
              **{b+'_'+c:default for b in ('low','mid','high') for c,default in (('gain',0),('threshold',100))}}
    for name, default in controls.items(): lines.append(f'    audio_inport f32 {name} = {float(default)};')
    for b in ('low','mid','high'):
        for name in ('up','down'): lines.append(f'    value_inport bool {b}_{name} = true;')
    lines += ['    value_inport i32 band = 1;', '    audio_outport f32<2> out;',
              '    audio_outport f32<4> ui_bands;', '    audio_outport f32<4> ui_curve;',
              '    i32 runtime_magic = 0;']
    for name,default in controls.items(): lines.append(f'    f32 s_{name} = {float(default)};')
    sections=[]
    for prefix,frequency,mode in [('lo',88.3,'lp'),('upper',88.3,'hp'),('mid',2500.,'lp'),('hi',2500.,'hp')]:
        lines += [f'    const f32 k_{prefix} = sin({frequency} * 3.141592653589793 / EC.samplerate) / cos({frequency} * 3.141592653589793 / EC.samplerate);',
                  f'    const f32 n_{prefix} = 1.0 / (1.0 + 1.4142135623730951 * k_{prefix} + k_{prefix} * k_{prefix});',
                  f'    const f32 a1_{prefix} = 2.0 * (k_{prefix} * k_{prefix} - 1.0) * n_{prefix};',
                  f'    const f32 a2_{prefix} = (1.0 - 1.4142135623730951 * k_{prefix} + k_{prefix} * k_{prefix}) * n_{prefix};',
                  f'    const f32 b0_{prefix} = '+(f'k_{prefix} * k_{prefix} * ' if mode=='lp' else '')+f'n_{prefix};']
        for stage in (1,2):
            name=f'{prefix}{stage}';sections.append((name,prefix,mode))
            lines += [f'    f32<2> {name}_z1 = 0.0;', f'    f32<2> {name}_z2 = 0.0;']
    for b in ('low','mid','high'):
        lines += [f'    f32 {b}_env = 0.0;',f'    f32 {b}_meter = 0.0;']
    lines += ['    f32 dbgain(f32 x) { return exp(x * 0.11512925464970229); }',
              '    f32 bound(f32 x, f32 lo, f32 hi) { return fmax(lo, fmin(hi, x)); }',
              '    f32 smooth(f32 x, f32 target, f32 k) {',
              '        f32 next = x + k * (target - x);',
              '        if (next == x || fabs(next - target) < 0.000001) next = target;',
              '        return next;', '    }',
              '    f32 pack(f32 level, f32 up, f32 down) {',
              '        return floor(bound((level + 100.0) * 2.55, 0.0, 255.0) + 0.5)',
              '             + 256.0 * floor(bound(up * 255.0 / 36.0, 0.0, 255.0) + 0.5)',
              '             + 65536.0 * floor(bound(down * 255.0 / 40.0, 0.0, 255.0) + 0.5);',
              '    }','    reset { runtime_magic = 0; }','    process {',
              '        if (runtime_magic != 715203) {']
    for name in controls: lines.append(f'            s_{name} = {name};')
    for name,_,_ in sections: lines.extend(f'            {name}_{state} = 0.0;' for state in ('z1','z2'))
    for b in ('low','mid','high'): lines += [f'            {b}_env = 0.0;',f'            {b}_meter = 0.0;']
    lines += ['            runtime_magic = 715203;', '        }',
              '        f32 control_k = 1.0 - exp(-100.0 / EC.samplerate);']
    for name in controls: lines.append(f'        s_{name} = smooth(s_{name}, {name}, control_k);')
    lines += ['        f32 depth_factor = bound(s_depth * 0.01, 0.0, 1.0);',
              '        f32 timing = bound(s_time * 0.01, 0.01, 10.0);',
              '        f32 pre_gain = 1.0 + 0.52 * depth_factor;',
              '        f32<2> driven = input_lr * dbgain(bound(s_input, -48.0, 20.0)) * pre_gain;']
    for name,prefix,mode in sections:
        source={'lo1':'driven','lo2':'lo1','upper1':'driven','upper2':'upper1',
                'mid1':'upper2','mid2':'mid1','hi1':'upper2','hi2':'hi1'}[name]
        sign='2.0' if mode=='lp' else '-2.0'
        lines += [f'        f32<2> {name} = b0_{prefix} * {source} + {name}_z1;',
                  f'        {name}_z1 = {sign} * b0_{prefix} * {source} - a1_{prefix} * {name} + {name}_z2;',
                  f'        {name}_z2 = b0_{prefix} * {source} - a2_{prefix} * {name};']
    for b,source,below,above,ratio,attack,release,makeup in [
        ('low','lo2',-39.8623,-32.8543,.999,47.8,282,10.3),
        ('mid','mid2',-39.9839,-28.3839,.99,22.4,282,5.7),
        ('high','hi2',-39.1215,-33.8215,.99,13.5,132,10.3)]:
        lines += [f'        f32 {b}_power = fmax({source}[0] * {source}[0], {source}[1] * {source}[1]);',
                  f'        f32 {b}_ms = {release * .5};',
                  f'        if ({b}_power > {b}_env) {b}_ms = {attack};',
                  f'        f32 {b}_k = 1.0 - exp(-4605.170186 / ({b}_ms * timing * EC.samplerate));',
                  f'        {b}_env = fmax(0.0, {b}_env + {b}_k * ({b}_power - {b}_env));',
                  f'        f32 {b}_level = 10.0 * log10(fmax(0.000000000001, 2.0 * {b}_env));',
                  f'        f32 {b}_shift = (bound(s_{b}_threshold, 0.0, 200.0) - 100.0) * 0.24;',
                  f'        f32 {b}_below = {below} + {b}_shift;',
                  f'        f32 {b}_above = {above} + {b}_shift;',
                  f'        f32 {b}_u = fmin(36.0, fmax(0.0, {b}_below - {b}_level) * 0.75 * bound(s_upward * 0.01, 0.0, 2.0) * depth_factor);',
                  f'        f32 {b}_d = fmin(40.0, fmax(0.0, {b}_level - {b}_above) * {ratio} * bound(s_downward * 0.01, 0.0, 2.0) * depth_factor);',
                  f'        if (!{b}_up) {b}_u = 0.0;',f'        if (!{b}_down) {b}_d = 0.0;',
                  f'        f32 {b}_makeup = 1.0 + (dbgain({makeup}) - 1.0) * depth_factor;',
                  f'        f32<2> wet_{b} = {source} * dbgain({b}_u - {b}_d + bound(s_{b}_gain, -60.0, 6.0)) * {b}_makeup;',
                  f'        {b}_meter = fmax(sqrt({b}_power), {b}_meter * exp(-1.0 / (0.15 * EC.samplerate)));',
                  f'        f32 {b}_visual = 20.0 * log10(fmax(0.00001, {b}_meter / pre_gain));']
    lines += ['        out = (wet_low + wet_mid + wet_high) * dbgain(bound(s_output, -48.0, 20.0));',
              '        ui_bands[0] = pack(low_visual, low_u, low_d);',
              '        ui_bands[1] = pack(mid_visual, mid_u, mid_d);',
              '        ui_bands[2] = pack(high_visual, high_u, high_d);',
              '        ui_bands[3] = band.f32;',
              '        f32 view_below = mid_below;', '        f32 view_above = mid_above;',
              '        f32 view_up = 0.0;', '        f32 view_down = 0.0;',
              '        if (mid_up) view_up = 0.75;', '        if (mid_down) view_down = 0.99;',
              '        if (band == 0) { view_below = low_below; view_above = low_above;',
              '            view_up = 0.0; view_down = 0.0; if (low_up) view_up = 0.75; if (low_down) view_down = 0.999; }',
              '        if (band == 2) { view_below = high_below; view_above = high_above;',
              '            view_up = 0.0; view_down = 0.0; if (high_up) view_up = 0.75; if (high_down) view_down = 0.99; }',
              '        ui_curve[0] = view_below;', '        ui_curve[1] = view_above;',
              '        ui_curve[2] = view_up * depth_factor * bound(s_upward * 0.01, 0.0, 2.0);',
              '        ui_curve[3] = view_down * depth_factor * bound(s_downward * 0.01, 0.0, 2.0);',
              '    }', '}']
    return '\n'.join(lines)+'\n'


if __name__=='__main__':
    output=ROOT/'components/ott/ott_v1.nitro';output.parent.mkdir(parents=True,exist_ok=True)
    output.write_text(generate(),encoding='utf-8',newline='\n')
