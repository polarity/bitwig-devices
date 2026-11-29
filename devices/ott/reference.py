"""Independent numerical model for OTT's original Nitro implementation."""
import math
import numpy as np
from scipy.signal import butter, sosfilt

BANDS = ('low', 'mid', 'high')
BELOW = (-39.8623, -39.9839, -39.1215)
ABOVE = (-32.8543, -28.3839, -33.8215)
SLOPES = (.999, .99, .99)
ATTACK = (47.8, 22.4, 13.5)
RELEASE = (141., 141., 66.)
MAKEUP = (10.3, 5.7, 10.3)


def split(audio, sample_rate):
    def lr(signal, hz, mode):
        section = butter(2, hz, btype=mode, fs=sample_rate, output='sos')
        return sosfilt(np.tile(section, (2, 1)), signal, axis=-1)
    low = lr(audio, 88.3, 'lowpass')
    upper = lr(audio, 88.3, 'highpass')
    return low, lr(upper, 2500, 'lowpass'), lr(upper, 2500, 'highpass')


def gains(level, band, depth=1., upward=1., downward=1., threshold=100.):
    shift = (max(0., min(200., threshold)) - 100.) * .24
    up = np.minimum(36., np.maximum(0., BELOW[band]+shift-level)*.75*upward*depth)
    down = np.minimum(40., np.maximum(0., level-ABOVE[band]-shift)*SLOPES[band]*downward*depth)
    return up, down


def envelope(signal, sample_rate, band, time=100.):
    power = np.max(signal**2, axis=0)
    ak = 1-math.exp(-4605.170186/(ATTACK[band]*time*.01*sample_rate))
    rk = 1-math.exp(-4605.170186/(RELEASE[band]*time*.01*sample_rate))
    state = 0.
    result = np.empty(len(power))
    for i, p in enumerate(power):
        state += (ak if p>state else rk)*(p-state)
        result[i] = state
    return 10*np.log10(np.maximum(1e-12, 2*result))


def process(audio, sample_rate, depth=20., time=100., input_db=0., output_db=0.,
            upward=100., downward=100., band_gain=(0.,0.,0.), threshold=(100.,100.,100.),
            up_enabled=(True,True,True), down_enabled=(True,True,True)):
    depth = depth*.01
    audio=np.asarray(audio,dtype=float)
    bands=split(audio*10**(input_db/20)*(1+.52*depth),sample_rate)
    output=np.zeros_like(audio)
    telemetry=[]
    for i,b in enumerate(bands):
        level=envelope(b,sample_rate,i,time)
        up,down=gains(level,i,depth,upward*.01*up_enabled[i],downward*.01*down_enabled[i],threshold[i])
        makeup=1+(10**(MAKEUP[i]/20)-1)*depth
        output += b*10**((up-down+band_gain[i])/20)*makeup
        telemetry.append((level,up,down))
    return output*10**(output_db/20),telemetry
