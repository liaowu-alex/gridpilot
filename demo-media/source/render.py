from pathlib import Path
import subprocess,sys,tempfile
import numpy as np
import cv2 as cv
src=Path(__file__).parent.resolve()
out=Path(sys.argv[1]) if len(sys.argv)>1 else src.parent
n=int(sys.argv[2]) if len(sys.argv)>2 else 120
with tempfile.TemporaryDirectory() as t:
    binary=Path(t)/'render'
    subprocess.run(['clang++','-std=c++17','-O3','-ffast-math',str(src/'valley.cpp'),'-o',str(binary)],check=True)
    p=subprocess.Popen([str(binary),str(n)],stdout=subprocess.PIPE)
    v=cv.VideoWriter(str(out/'result.mp4'),cv.VideoWriter_fourcc(*'avc1'),24,(1280,720))
    assert v.isOpened()
    for i in range(n):
        f=np.frombuffer(p.stdout.read(2560*1440*3),dtype=np.uint8).reshape(1440,2560,3)
        f=cv.resize(f,(1280,720),interpolation=cv.INTER_AREA)
        if not i: cv.imwrite(str(out/'original.png'),f)
        v.write(f)
    v.release()
    assert not p.wait()
