"""Deterministic test scenes with no account names, screenshots or device data."""
import numpy as np
from decisive_vision import resize, templates


def screens():
    rng=np.random.default_rng(104)
    map_image=np.full((360,640,3),[95,35,145],dtype=np.uint8)
    noise=rng.integers(-10,11,size=map_image.shape,dtype=np.int16)
    map_image=np.clip(map_image.astype(np.int16)+noise,0,255).astype(np.uint8)
    map_image[108:129,220:281]=[35,210,235]
    # Resource icons on an adjacent node must not classify the current node.
    map_image[15:31,375:391]=resize(templates()['resource_box'],16,16)
    sunk=np.full((360,640,3),[65,55,12],dtype=np.uint8)
    sunk[105:260,170:475]=[235,235,235]
    sunk[225:250,180:265]=[12,12,165]
    sunk[225:250,385:460]=[245,145,25]
    flag=resize(templates()['flag'],14,16)
    sunk[320:336,120:134]=flag  # Own flagship, intentionally always present.
    alive=sunk.copy();alive[323:339,495:509]=flag
    return {'map':map_image,'sunk':sunk,'alive':alive}


def resource_samples():
    result={}
    for kind in ('resource_box','resource_crate'):
        for size in (13,15,17):
            image=np.full((40,40,3),[95,35,145],dtype=np.uint8)
            image[8:8+size,12:12+size]=resize(templates()[kind],size,size)
            result[f'{kind}-{size}']=image
    return result
