"""DSP, measured landmarks, panel and lifecycle contracts for OTT."""
import importlib.util
import json
from pathlib import Path
import struct
import sys
import unittest
import hashlib
import numpy as np

ROOT=Path(__file__).resolve().parents[1]
def load(name, path):
    spec=importlib.util.spec_from_file_location(name,path)
    module=importlib.util.module_from_spec(spec);sys.modules[name]=module;spec.loader.exec_module(module)
    return module
r=load('ott_reference',ROOT/'devices/ott/reference.py')
b=load('ott_builder',ROOT/'devices/ott/build.py')
generator=load('ott_generator',ROOT/'devices/ott/generate_source.py')


class OTTTests(unittest.TestCase):
    def test_source_reproducibility_and_no_state_arrays(self):
        self.assertEqual(b.SOURCE.read_text(),generator.generate())
        self.assertIn('runtime_magic != 715203',generator.generate())
        self.assertNotIn('zero_init',generator.generate())

    def test_depth_changes_ratios_and_zero_disables_dynamics(self):
        levels=np.array([-80.,-50.,-30.,0.])
        for band in range(3):
            up,down=r.gains(levels,band,0)
            np.testing.assert_array_equal(up,0)
            np.testing.assert_array_equal(down,0)
            u,d=r.gains(levels,band,.2)
            self.assertGreater(u[0],0);self.assertGreater(d[-1],0)
            self.assertEqual(d[0],0);self.assertEqual(u[-1],0)

    def test_threshold_mapping_and_gain_caps(self):
        up,down=r.gains(-60.,1,threshold=100)
        shifted,_=r.gains(-60.,1,threshold=150)
        self.assertAlmostEqual(shifted-up,9.)
        for level in (-300.,300.):
            u,d=r.gains(level,1,1,2,2)
            self.assertLessEqual(u,36);self.assertLessEqual(d,40)

    def test_silence_stays_silent_and_asymmetric_input_is_linked(self):
        x=np.zeros((2,4096))
        y,_=r.process(x,48000,depth=100,upward=200)
        np.testing.assert_array_equal(y,0)
        x[0]=np.sin(np.arange(4096)*2*np.pi*500/48000)*.1;x[1]=x[0]*.25
        y,_=r.process(x,48000,depth=100)
        np.testing.assert_allclose(y[1],y[0]*.25,atol=1e-12)
        self.assertTrue(np.isfinite(y).all())

    def test_depth_zero_is_the_measured_crossover_sum(self):
        x=np.random.default_rng(73).normal(0,.05,(2,4096))
        y,_=r.process(x,44100,depth=0)
        np.testing.assert_allclose(y,sum(r.split(x,44100)),atol=1e-12)
        # Classic OTT crossovers rotate phase; zero depth is not a dry/wet bypass.
        self.assertGreater(np.max(abs(y-x)),.01)

    def test_measured_stationary_landmarks(self):
        # Original summary numbers measured from the installed OTT 1.37;
        # reference captures and binaries are not test fixtures.
        expected={0:(-34.633,-23.757),1:(-39.765,-24.367),2:(-34.397,-24.991)}
        sr=48000
        for i,f in enumerate((30,500,10000)):
            tone=np.tile(np.sin(2*np.pi*f*np.arange(sr)/sr),(2,1))
            wave=r.split(tone,sr)[i]
            env=r.envelope(wave,sr,i)
            for db,target in zip((-60.,-18.),expected[i]):
                pre=1.52;u,d=r.gains(env+db+20*np.log10(pre),i)
                result=wave[0]*10**(db/20)*pre*10**(r.MAKEUP[i]/20)*10**((u-d)/20)
                level=20*np.log10(np.sqrt(np.mean(result[-sr//2:]**2))*np.sqrt(2))
                self.assertAlmostEqual(level,target,delta=.12)

    def test_sample_rates_and_extreme_time_are_finite(self):
        for sr in (44100,48000,96000):
            x=np.zeros((2,2048));x[:,0]=1
            for time in (1.,1000.):
                y,_=r.process(x,sr,depth=100,time=time,upward=200,downward=200)
                self.assertTrue(np.isfinite(y).all())

    def test_shader_transfer_executes_actual_gain_law(self):
        import skia
        source=(b.HERE/'panel.sksl').read_text()
        function=source[source.index('float transfer('):source.index('half4 main(')]
        effect=skia.RuntimeEffect.MakeForShader(function+'''
            uniform float4 curve;
            half4 main(float2 p) {
                float x=p.x-.5-100.;
                return half4((transfer(x,curve)+150.)/200.,0.,0.,1.);
            }
        ''')
        for depth in (0.,.2,1.):
            curve=(r.BELOW[1],r.ABOVE[1],.75*depth,.99*depth)
            uniforms=skia.Data.MakeWithCopy(struct.pack('4f',*curve))
            surface=skia.Surface.MakeRaster(skia.ImageInfo.Make(101,1,skia.ColorType.kRGBA_F32_ColorType,skia.AlphaType.kPremul_AlphaType))
            surface.getCanvas().drawPaint(skia.Paint(Shader=effect.makeShader(uniforms)))
            actual=surface.makeImageSnapshot().toarray(colorType=skia.ColorType.kRGBA_F32_ColorType)[0,:,0]*200-150
            x=np.arange(101)-100;u,d=r.gains(x,1,depth)
            np.testing.assert_allclose(actual,x+u-d,atol=.00003)

    def test_claes_portrait_and_custom_title_are_embedded_deterministically(self):
        asset=b.HERE/'claes.png'
        self.assertEqual(hashlib.sha256(asset.read_bytes()).hexdigest(),b.portrait.ASSET_SHA256)
        first=b.shader_source(); second=b.shader_source()
        self.assertEqual(first,second)
        self.assertIn('float4 claesPortrait(float2 point)',first)
        self.assertIn('float title(float2 p)',first)
        self.assertIn('titleGlyphAt',first)
        import skia
        effect=skia.RuntimeEffect.MakeForShader('uniform float3 iResolution;\n'+first)
        self.assertIsNotNone(effect)

    def test_profile_and_parameter_identity(self):
        project=json.loads((b.HERE/'bitwig-project.json').read_text())
        self.assertEqual(project['identity']['uuid'],b.UUID)
        self.assertEqual(project['preflight']['expectedNitroInputs'],20)
        self.assertEqual(len({s.identifier for s in b.SPECS}),19)
        self.assertEqual((b.WIDTH,b.HEIGHT),(180,53))

    def test_rendered_title_matches_readable_glyph_masks(self):
        # Independent visual fixtures catch wrong bit packing and phrase order;
        # successful SkSL compilation alone did not catch the original defect.
        glyphs = {
            'O': ['.###.', '#...#', '#...#', '#...#', '#...#', '#...#', '.###.'],
            'V': ['#...#', '#...#', '#...#', '#...#', '#...#', '.#.#.', '..#..'],
            'E': ['#####', '#....', '#....', '####.', '#....', '#....', '#####'],
            'R': ['####.', '#...#', '#...#', '####.', '#.#..', '#..#.', '#...#'],
            'T': ['#####', '..#..', '..#..', '..#..', '..#..', '..#..', '..#..'],
            'H': ['#...#', '#...#', '#...#', '#####', '#...#', '#...#', '#...#'],
            'P': ['####.', '#...#', '#...#', '####.', '#....', '#....', '#....'],
            ' ': ['.....'] * 7,
        }
        expected = np.array([[pixel == '#' for char in 'OVER THE TOP'
                              for pixel in glyphs[char][row] + '.'] for row in range(7)])
        source = (b.HERE/'panel.sksl').read_text()
        functions = source[source.index('float2 titleRows('):source.index('half4 main(')]
        import skia
        effect = skia.RuntimeEffect.MakeForShader(functions + '''
            half4 main(float2 p) {
                // Probe every glyph cell center, following the intended slant.
                float row = floor(p.y);
                float2 at = float2(41.+2.*floor(p.x)+(6.-row)*.18, 8.+2.*row);
                return half4(title(at),0.,0.,1.);
            }
        ''')
        surface = skia.Surface.MakeRasterN32Premul(72,7)
        surface.getCanvas().drawPaint(skia.Paint(Shader=effect.makeShader(skia.Data.MakeEmpty())))
        actual = surface.makeImageSnapshot().toarray(colorType=skia.ColorType.kRGBA_8888_ColorType)[:,:,0] > 127
        np.testing.assert_array_equal(actual, expected)


if __name__=='__main__': unittest.main()
